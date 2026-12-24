-- Dec 24: community. Members choose to be public (off by default). Only public members ever appear.
-- The functions return handles and profile looks only: never user ids or emails.
alter table public.profiles add column if not exists is_public boolean not null default false;
alter table public.profiles add column if not exists public_at timestamptz;
grant update (is_public, public_at) on public.profiles to authenticated;

-- Lines saved by public members for games on or after p_from (newest first, at most 300).
create or replace function public.community_lines(p_from date) returns json
language sql stable security definer set search_path = '' as $$
  select coalesce(json_agg(x order by x.created_at desc), '[]'::json) from (
    select pr.handle as h, pr.display_name as dn, pr.avatar_url as au, pr.avatar_num as an, pr.avatar_team as tm,
           (pr.member_no <= 100) as fm, sp.player_slug as p, sp.market as m, sp.line as l, sp.side as s,
           sp.game_date as d, sp.created_at
    from public.saved_props sp join public.profiles pr on pr.id = sp.user_id
    where pr.is_public and pr.handle is not null and sp.game_date >= p_from
    order by sp.created_at desc limit 300) x
$$;
revoke all on function public.community_lines(date) from public;
grant execute on function public.community_lines(date) to anon, authenticated;

-- One public member's page: profile, followed players, and their last 200 saved lines.
create or replace function public.public_profile(p_handle text) returns json
language sql stable security definer set search_path = '' as $$
  select json_build_object(
    'h', pr.handle, 'dn', pr.display_name, 'au', pr.avatar_url, 'an', pr.avatar_num, 'at', pr.avatar_team,
    'fm', pr.member_no <= 100, 'since', pr.created_at::date,
    'follows', coalesce((select json_agg(f.player_slug order by f.created_at) from public.follows f where f.user_id = pr.id), '[]'::json),
    'lines', coalesce((select json_agg(json_build_object('p', sp.player_slug, 'm', sp.market, 'l', sp.line, 's', sp.side, 'd', sp.game_date) order by sp.game_date desc, sp.created_at desc)
                       from (select * from public.saved_props where user_id = pr.id order by game_date desc, created_at desc limit 200) sp), '[]'::json))
  from public.profiles pr
  where pr.is_public and pr.handle = lower(p_handle)
$$;
revoke all on function public.public_profile(text) from public;
grant execute on function public.public_profile(text) to anon, authenticated;
