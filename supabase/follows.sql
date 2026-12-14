-- swishline: members can follow players. Run once in Supabase > SQL Editor (after setup.sql).
create table if not exists public.follows (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  player_slug text not null check (char_length(player_slug) between 1 and 80),
  created_at timestamptz not null default now(),
  primary key (user_id, player_slug)
);
alter table public.follows enable row level security;

create policy "Members read their own follows" on public.follows
  for select to authenticated using ((select auth.uid()) = user_id);
create policy "Members add their own follows" on public.follows
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "Members remove their own follows" on public.follows
  for delete to authenticated using ((select auth.uid()) = user_id);

revoke all on public.follows from anon, authenticated;
grant select, insert, delete on public.follows to authenticated;

-- At most 50 followed players per member.
create or replace function public.follows_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.follows where user_id = new.user_id) >= 50 then
    raise exception 'You can follow up to 50 players';
  end if;
  return new;
end $$;
create trigger follows_limit before insert on public.follows
  for each row execute function public.follows_limit();
