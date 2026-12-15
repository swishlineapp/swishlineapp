-- swishline: members save lines (player + stat + number + over/under) to their board.
-- Run once in Supabase > SQL Editor (after setup.sql).
create table if not exists public.saved_props (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  player_slug text not null check (char_length(player_slug) between 1 and 80),
  market text not null check (market in ('pts', 'reb', 'ast', 'fg3m', 'pra')),
  line numeric(5,1) not null check (line > 0 and line < 200),
  side text not null default 'o' check (side in ('o', 'u')),
  game_date date not null,
  created_at timestamptz not null default now(),
  unique (user_id, player_slug, market, line, side, game_date)
);
alter table public.saved_props enable row level security;

create policy "Members read their own saved lines" on public.saved_props
  for select to authenticated using ((select auth.uid()) = user_id);
create policy "Members save their own lines" on public.saved_props
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "Members remove their own saved lines" on public.saved_props
  for delete to authenticated using ((select auth.uid()) = user_id);

revoke all on public.saved_props from anon, authenticated;
grant select, insert, delete on public.saved_props to authenticated;

-- At most 100 saved lines per member.
create or replace function public.saved_props_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.saved_props where user_id = new.user_id) >= 100 then
    raise exception 'You can save up to 100 lines';
  end if;
  return new;
end $$;
drop trigger if exists saved_props_limit on public.saved_props;
create trigger saved_props_limit before insert on public.saved_props
  for each row execute function public.saved_props_limit();
