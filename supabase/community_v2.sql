-- Dec 24 (2): every member has a visitable profile (username, name, picture, badge, member since).
-- is_public now means "show my saved lines, record and followed players". On by default for members who join
-- from now on (they're told on the sign-up form); members who joined before keep their lines hidden until they choose.
alter table public.profiles alter column is_public set default true;
create or replace function public.public_profile(p_handle text) returns json
language sql stable security definer set search_path = '' as $$
  select json_build_object(
    'h', pr.handle, 'dn', pr.display_name, 'au', pr.avatar_url, 'an', pr.avatar_num, 'at', pr.avatar_team,
    'fm', pr.member_no <= 100, 'since', pr.created_at::date, 'priv', not pr.is_public,
    'follows', case when pr.is_public then coalesce((select json_agg(f.player_slug order by f.created_at) from public.follows f where f.user_id = pr.id), '[]'::json) else '[]'::json end,
    'lines', case when pr.is_public then coalesce((select json_agg(json_build_object('p', sp.player_slug, 'm', sp.market, 'l', sp.line, 's', sp.side, 'd', sp.game_date) order by sp.game_date desc, sp.created_at desc)
                       from (select * from public.saved_props where user_id = pr.id order by game_date desc, created_at desc limit 200) sp), '[]'::json) else '[]'::json end)
  from public.profiles pr
  where pr.handle = lower(p_handle)
$$;
