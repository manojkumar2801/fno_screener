-- Run once in Supabase > SQL Editor, after adding two Vault secrets:
--   github_token  (fine-grained token, this repo only, Actions: read and write)
--   github_repo   (for example yourname/fno_screener)
create extension if not exists pg_cron;
create extension if not exists pg_net;
create schema if not exists private;

create or replace function private.start_screener() returns bigint
language sql security definer set search_path = '' as $$
  select net.http_post(
    url := 'https://api.github.com/repos/'
      || (select decrypted_secret from vault.decrypted_secrets where name = 'github_repo')
      || '/actions/workflows/screener.yml/dispatches',
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'github_token'),
      'Accept', 'application/vnd.github+json',
      'User-Agent', 'fno-screener'),
    body := jsonb_build_object('ref', 'main'),
    timeout_milliseconds := 10000);
$$;
revoke all on function private.start_screener() from public;

-- Times are UTC: 9:50 AM to 3:50 PM IST, every 15 minutes, Mon-Fri
select cron.schedule('screener-open',  '20,35,50 4 * * 1-5',       'select private.start_screener()');
select cron.schedule('screener-day',   '5,20,35,50 5-9 * * 1-5',   'select private.start_screener()');
select cron.schedule('screener-close', '5,20 10 * * 1-5',          'select private.start_screener()');
