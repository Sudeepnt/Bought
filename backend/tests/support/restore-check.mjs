// Used by pipeline/tests/test_supabase_backup.py: proves the restore.sql the desk writes puts every row back into a database made by the real migrations.
//   node restore-check.mjs seed <out.json>               makes a database with a bit of everything and writes its rows the way the backup reads them
//   node restore-check.mjs restore <dump.json> <sql>     makes a FRESH database, adds the sign-in accounts, runs the SQL twice, compares every table
import { readFile, readdir, writeFile } from 'node:fs/promises';
import { PGlite } from '@electric-sql/pglite';

const TABLES = ['bought_ad_spots', 'bought_accounts', 'bought_ad_bonus', 'bought_ads', 'bought_ad_upload_usage', 'bought_issue_spots', 'bought_ad_bids', 'bought_ad_log', 'bought_wallet_tx', 'bought_topups', 'bought_withdrawals', 'bought_ad_webhook_events', 'bought_ad_results', 'bought_ad_notices', 'bought_ad_rewards'];

async function fresh() {
  const db = new PGlite();
  await db.exec(`
    create role anon; create role authenticated; create role service_role bypassrls;
    create schema auth; create table auth.users(id uuid primary key, email text);
    create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('test.user_id',true),'')::uuid $$;
    create schema storage; create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);
    grant usage on schema auth,public,storage to anon,authenticated,service_role;
  `);
  const dir = new URL('../../supabase/migrations/', import.meta.url);
  for (const name of (await readdir(dir)).filter((n) => n.endsWith('.sql')).sort()) await db.exec(await readFile(new URL(name, dir), 'utf8'));
  return db;
}

const rows = async (db, t) => (await db.query(`select to_jsonb(x) as j from public.${t} x order by 1`)).rows.map((r) => r.j);

const [mode, a, b] = process.argv.slice(2);
if (mode === 'seed') {
  const db = await fresh();
  const U1 = '11111111-1111-4111-8111-111111111111', U2 = '22222222-2222-4222-8222-222222222222';
  const AD = '33333333-3333-4333-8333-333333333333', BID = '44444444-4444-4444-8444-444444444444';
  await db.exec(`
    insert into auth.users values ('${U1}','ann@example.com'),('${U2}','o''brien@example.com');
    insert into public.bought_accounts(user_id,name,email,balance_minor,free_minor) values ('${U1}','Ann ''the'' Advertiser — ünï','ann@example.com',12300,10000),('${U2}','Bo','o''brien@example.com',0,0);
    insert into public.bought_ad_bonus(email,user_id) values ('ann@example.com','${U1}');
    insert into public.bought_ads(id,user_id,spot,kind,title,fields,state) values ('${AD}','${U1}','cls','classified','Selling "it" — 50% off; it''s great','{"line":"hello ''x'' \\"q\\"","n":[1,2,{"a":null}]}'::jsonb,'ready');
    insert into public.bought_ad_upload_usage values ('${U1}','2026-11-05',2);
    insert into public.bought_issue_spots(issue,spot,closes_at,high_minor,bid_count,leader_bid) values ('2026-11-06','cls','2026-11-06T05:45:00Z',200,1,'${BID}');
    insert into public.bought_ad_bids(id,issue,spot,user_id,ad_id,mode,amount_minor,max_minor,status) values ('${BID}','2026-11-06','cls','${U1}','${AD}','exact',200,200,'leading');
    insert into public.bought_ad_log(issue,spot,kind,user_id,amount_minor) values ('2026-11-06','cls','bid','${U1}',200),('2026-11-06','cls','bid','${U2}',100);
    insert into public.bought_wallet_tx(user_id,kind,amount_minor,label,balance_after) values ('${U1}','bonus',10000,'Welcome points',10000),('${U1}','topup',5000,'Top up',15000);
    insert into public.bought_topups(id,user_id,credit_minor,tax_minor,charge_minor,charge_currency,provider,method,payment_reference,state) values ('55555555-5555-4555-8555-555555555555','${U1}',5000,900,5900,'USD','stripe','card','ref_1','paid');
    insert into public.bought_withdrawals(user_id,amount_minor) values ('${U1}',1000);
    insert into public.bought_ad_webhook_events(provider,event_id) values ('stripe','evt_1');
    insert into public.bought_ad_results(issue,spot,user_id,bid_id,ad_id,final_minor,price_minor,total_minor,invoice,status) values ('2026-11-06','cls','${U1}','${BID}','${AD}',200,200,200,'INV-1','won');
    insert into public.bought_ad_notices(user_id,kind,msg) values ('${U1}','won','You won — it''s yours');
    insert into public.bought_ad_rewards(user_id,n) values ('${U1}',1);
  `);
  const tables = {};
  for (const t of TABLES) tables[t] = await rows(db, t);
  const users = (await db.query('select id, email from auth.users order by id')).rows;
  await writeFile(a, JSON.stringify({ tables, auth_users: users }));
} else if (mode === 'restore') {
  const dump = JSON.parse(await readFile(a, 'utf8'));
  const sql = await readFile(b, 'utf8');
  const db = await fresh();
  for (const u of dump.auth_users) await db.query('insert into auth.users values ($1,$2)', [u.id, u.email]);
  await db.exec(sql);
  await db.exec(sql);                                           // twice: the second run must change nothing
  const out = { same: {}, counts: {} };
  for (const t of TABLES) {
    const got = await rows(db, t);
    out.counts[t] = got.length;
    out.same[t] = JSON.stringify(got) === JSON.stringify(dump.tables[t]);
  }
  const next = await db.query(`insert into public.bought_ad_notices(user_id,kind,msg) values ('${dump.auth_users[0].id}','x','y') returning id`);
  out.nextNotice = Number(next.rows[0].id);
  out.maxNotice = Math.max(...dump.tables.bought_ad_notices.map((r) => Number(r.id)));
  console.log(JSON.stringify(out));
} else {
  process.exit(2);
}
