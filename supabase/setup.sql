-- Swishline accounts: run once in Supabase > SQL Editor.
-- One row per member. Emails stay in Supabase's own auth table; this table only holds Swishline settings.
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  member_no bigint generated always as identity,
  created_at timestamptz not null default now(),
  age_confirmed boolean not null default false,
  marketing_opt_in boolean not null default false,
  marketing_opt_in_at timestamptz
);
alter table public.profiles enable row level security;

drop policy if exists "Members read their own profile" on public.profiles;
create policy "Members read their own profile" on public.profiles
  for select to authenticated using ((select auth.uid()) = id);
drop policy if exists "Members update their own profile" on public.profiles;
create policy "Members update their own profile" on public.profiles
  for update to authenticated using ((select auth.uid()) = id) with check ((select auth.uid()) = id);

-- Members may only change their own settings, never their member number or join date.
revoke all on public.profiles from anon, authenticated;
grant select on public.profiles to authenticated;
grant update (age_confirmed, marketing_opt_in, marketing_opt_in_at) on public.profiles to authenticated;

-- Create the profile when someone signs up (email-link sign-ups pass their choices along).
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  opt boolean := coalesce((new.raw_user_meta_data->>'marketing_opt_in')::boolean, false);
begin
  insert into public.profiles (id, age_confirmed, marketing_opt_in, marketing_opt_in_at)
  values (new.id, coalesce((new.raw_user_meta_data->>'age_ok')::boolean, false), opt, case when opt then now() end)
  on conflict (id) do nothing;
  return new;
end $$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- Members can delete their own account (and with it all their data).
create or replace function public.delete_my_account() returns void
language plpgsql security definer set search_path = '' as $$
begin
  delete from auth.users where id = auth.uid();
end $$;
revoke execute on function public.delete_my_account() from public, anon;
grant execute on function public.delete_my_account() to authenticated;

-- Number of members (no personal data). Also used by the site's updates to keep the free project awake.
create or replace function public.member_count() returns bigint
language sql security definer set search_path = '' as $$ select count(*) from public.profiles $$;
revoke execute on function public.member_count() from public;
grant execute on function public.member_count() to anon, authenticated;
