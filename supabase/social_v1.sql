-- Dec 24: automatic usernames and anonymous counts.
-- 1) Every member gets a handle like user4821 (they can change it). Existing members are filled in once.
create or replace function public.new_handle() returns text language plpgsql volatile set search_path = '' as $$
declare h text; tries int := 0;
begin
  loop
    h := 'user' || lpad((floor(random() * 10000))::int::text, 4, '0');
    exit when not exists (select 1 from public.profiles where handle = h) or tries > 50;
    tries := tries + 1;
  end loop;
  if tries > 50 then h := 'user' || floor(random() * 1000000)::int::text; end if;
  return h;
end $$;
create or replace function public.profiles_default_handle() returns trigger language plpgsql set search_path = '' as $$
begin
  if new.handle is null then new.handle := public.new_handle(); end if;
  return new;
end $$;
drop trigger if exists profiles_default_handle on public.profiles;
create trigger profiles_default_handle before insert on public.profiles for each row execute function public.profiles_default_handle();
update public.profiles set handle = public.new_handle() where handle is null;

-- 2) Counts for a player page: how many members follow him, and how many saved each line for his next game.
--    Only totals, never who.
create or replace function public.player_social(p_slug text, p_date date) returns json
language sql stable security definer set search_path = '' as $$
  select json_build_object(
    'follows', (select count(*) from public.follows where player_slug = p_slug),
    'lines', coalesce((select json_agg(json_build_object('m', market, 'l', line, 's', side, 'n', n))
                       from (select market, line, side, count(*) as n from public.saved_props
                             where player_slug = p_slug and game_date = p_date group by 1, 2, 3) t), '[]'::json))
$$;
revoke all on function public.player_social(text, date) from public;
grant execute on function public.player_social(text, date) to anon, authenticated;

-- 3) Profile pictures: public bucket "avatars", 512 KB max, jpeg/png/webp, each member writes only to <their id>/.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('avatars', 'avatars', true, 524288, array['image/jpeg','image/png','image/webp'])
on conflict (id) do update set public = true, file_size_limit = 524288, allowed_mime_types = array['image/jpeg','image/png','image/webp'];
create policy "Members upload their own avatar" on storage.objects for insert to authenticated
  with check (bucket_id = 'avatars' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "Members replace their own avatar" on storage.objects for update to authenticated
  using (bucket_id = 'avatars' and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id = 'avatars' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "Members delete their own avatar" on storage.objects for delete to authenticated
  using (bucket_id = 'avatars' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "Members read their own avatar files" on storage.objects for select to authenticated
  using (bucket_id = 'avatars' and (storage.foldername(name))[1] = (select auth.uid())::text);
alter table public.profiles add column if not exists avatar_url text;
alter table public.profiles add constraint profiles_avatar_url_check
  check (avatar_url is null or avatar_url like 'https://rboqnixphtvodjlzqsng.supabase.co/storage/v1/object/public/avatars/%');
grant update (avatar_url) on public.profiles to authenticated;
