-- Profile customisation (Dec 24): display name, @handle and a jersey-style avatar (number + team colour).
-- No photo uploads on purpose: nothing to moderate, and it matches the site's player avatars.
alter table public.profiles add column if not exists display_name text;
alter table public.profiles add column if not exists handle text;
alter table public.profiles add column if not exists avatar_num text;
alter table public.profiles add column if not exists avatar_team text;
alter table public.profiles drop constraint if exists profiles_display_name_check;
alter table public.profiles add constraint profiles_display_name_check
  check (display_name is null or char_length(btrim(display_name)) between 1 and 30);
alter table public.profiles drop constraint if exists profiles_handle_check;
alter table public.profiles add constraint profiles_handle_check
  check (handle is null or (handle ~ '^[a-z0-9_]{3,20}$' and handle !~ '(swishline|admin|support|official|moderator|staff|nba)'));
alter table public.profiles drop constraint if exists profiles_avatar_check;
alter table public.profiles add constraint profiles_avatar_check
  check ((avatar_num is null or avatar_num ~ '^[0-9]{1,2}$') and (avatar_team is null or avatar_team ~ '^[A-Z]{2,3}$'));
create unique index if not exists profiles_handle_key on public.profiles (handle) where handle is not null;
grant update (display_name, handle, avatar_num, avatar_team) on public.profiles to authenticated;
select column_name from information_schema.columns where table_schema = 'public' and table_name = 'profiles' order by ordinal_position;
