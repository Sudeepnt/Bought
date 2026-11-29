-- Every 100 points an advertiser uses brings 100 more, free. Points count as used once the ad they paid for is live:
-- until then they can still come back (bought_ad_mark_live refunds a winner whose ad was not ready), so a win that is
-- returned earns nothing. The new points are free ones: spent first, never withdrawn.

create table public.bought_ad_rewards (
 user_id uuid not null references auth.users(id),
 n integer not null check (n > 0),                       -- the n-th hundred this account has used; each pays once
 granted_at timestamptz not null default clock_timestamp(),
 primary key (user_id, n)
);
alter table public.bought_ad_rewards enable row level security;
revoke all on public.bought_ad_rewards from public, anon, authenticated;
grant all on public.bought_ad_rewards to service_role;

create function public.bought_ad_reward(p_user uuid) returns integer
language plpgsql set search_path = '' as $$
declare
 every constant bigint := 10000;                          -- 100 points, in hundredths: both the step and the gift
 acct public.bought_accounts;
 due integer;
 given integer;
begin
 select * into acct from public.bought_accounts where user_id = p_user for update;
 if not found then return 0; end if;
 -- sum() of bigints is numeric: floor it, or 60 points would round up to a whole hundred
 select floor(coalesce(sum(total_minor), 0) / every) into due from public.bought_ad_results where user_id = p_user and status = 'live';
 select count(*) into given from public.bought_ad_rewards where user_id = p_user;
 for i in given + 1 .. due loop
  insert into public.bought_ad_rewards(user_id, n) values (p_user, i);
  update public.bought_accounts set balance_minor = balance_minor + every, free_minor = free_minor + every
   where user_id = p_user returning * into acct;
  insert into public.bought_wallet_tx(user_id, kind, amount_minor, label, balance_after)
  values (p_user, 'bonus', every, '100 more points · you used 100', acct.balance_minor);
  -- one notice for each hundred: the page counts them to say how many arrived
  perform public.bought_ad_notify(p_user, 'reward', 'Hooray, you got it! You used 100 points, so 100 more are in your wallet.', null, null);
 end loop;
 return greatest(due - given, 0);
end $$;

create function public.bought_ad_reward_on_live() returns trigger
language plpgsql set search_path = '' as $$
begin
 perform public.bought_ad_reward(new.user_id);
 return null;
end $$;

create trigger bought_ad_results_reward after update of status on public.bought_ad_results
 for each row when (new.status = 'live' and old.status is distinct from 'live')
 execute function public.bought_ad_reward_on_live();

revoke all on function public.bought_ad_reward(uuid), public.bought_ad_reward_on_live() from public, anon, authenticated;
grant execute on function public.bought_ad_reward(uuid), public.bought_ad_reward_on_live() to service_role;
