-- にほんご Easy Reading（まるごと12課まで）: Supabase の準備
-- Supabase のプロジェクトで SQL Editor を開き、全部を貼って Run を1回押す。
-- 最後の行の「合言葉」と「クラス名」は、実行する前に書きかえる。
-- 何回実行しても壊れない（テーブルがあれば作り直さない）。

create extension if not exists pgcrypto;

-- クラスと参加者 -----------------------------------------------------------
create table if not exists minato_class(
  code text primary key,                 -- 合言葉
  name text not null,                    -- 広場に出るクラス名
  max_members int not null default 80,
  created_at timestamptz not null default now());

create table if not exists minato_member(
  uid uuid primary key,
  code text not null references minato_class(code) on delete cascade,
  nick text not null check (char_length(nick) between 1 and 12),
  rank boolean not null default false,   -- ランキングにニックネームを出すか
  level text,
  created_at timestamptz not null default now(),
  unique(code, nick));

-- 読書の記録（クラスに入った人だけ）
create table if not exists minato_read(
  uid uuid not null references minato_member(uid) on delete cascade,
  story text not null,
  chars int,
  fun smallint,                          -- 星（1〜5）
  diff smallint,                         -- 1 やさしい / 0 ちょうどいい / -1 むずかしい
  quit boolean not null default false,
  secs int,
  done boolean not null default false,
  done_at timestamptz,
  updated_at timestamptz not null default now(),
  primary key(uid, story));

create table if not exists minato_word(
  uid uuid not null references minato_member(uid) on delete cascade,
  word text not null,
  at timestamptz not null default now(),
  primary key(uid, word));

-- 星の評価（だれでも。ブラウザーごとに1話1票）
create table if not exists minato_rating(
  dev text not null,
  story text not null,
  stars smallint not null check (stars between 1 and 5),
  at timestamptz not null default now(),
  primary key(dev, story));

-- コメント（クラスに入った人だけ書ける）。先生は hidden を true にすると隠せる
create table if not exists minato_comment(
  id bigserial primary key,
  story text not null,
  uid uuid references minato_member(uid) on delete set null,
  dev text not null,
  nick text not null,
  body text not null check (char_length(body) between 1 and 300),
  hidden boolean not null default false,
  at timestamptz not null default now());
create index if not exists minato_comment_story on minato_comment(story, at);

create table if not exists minato_reaction(
  comment_id bigint not null references minato_comment(id) on delete cascade,
  dev text not null,
  emoji text not null check (emoji in ('like', 'funny', 'wow', 'heart')),
  at timestamptz not null default now(),
  primary key(comment_id, dev, emoji));

-- 表には直接さわらせない。下の関数だけを公開する
alter table minato_class enable row level security;
alter table minato_member enable row level security;
alter table minato_read enable row level security;
alter table minato_word enable row level security;
alter table minato_rating enable row level security;
alter table minato_comment enable row level security;
alter table minato_reaction enable row level security;

-- 週の始まり（日本時間の月曜 0時）
create or replace function minato_week_start() returns timestamptz language sql stable as $$
  select (date_trunc('week', now() at time zone 'Asia/Tokyo')) at time zone 'Asia/Tokyo' $$;

-- クラスに入る -------------------------------------------------------------
create or replace function minato_join(p_code text, p_uid uuid, p_nick text, p_rank boolean, p_level text)
returns text language plpgsql security definer set search_path = public as $$
declare c minato_class; m minato_member;
begin
  select * into c from minato_class where code = trim(p_code);
  if not found then return 'code'; end if;
  if coalesce(trim(p_nick), '') = '' then return 'nick'; end if;
  if exists(select 1 from minato_member where code = c.code and nick = trim(p_nick) and uid <> p_uid) then return 'taken'; end if;
  select * into m from minato_member where uid = p_uid;
  if not found and (select count(*) from minato_member where code = c.code) >= c.max_members then return 'full'; end if;
  insert into minato_member(uid, code, nick, rank, level) values (p_uid, c.code, left(trim(p_nick), 12), coalesce(p_rank, false), p_level)
  on conflict (uid) do update set code = excluded.code, nick = excluded.nick, rank = excluded.rank, level = excluded.level;
  update minato_comment set nick = left(trim(p_nick), 12) where uid = p_uid;
  return 'ok';
end $$;

create or replace function minato_read(p_uid uuid, p_story text, p_chars int, p_fun int, p_diff int,
  p_quit boolean, p_secs int, p_done boolean)
returns text language plpgsql security definer set search_path = public as $$
begin
  if not exists(select 1 from minato_member where uid = p_uid) then return 'nouser'; end if;
  insert into minato_read(uid, story, chars, fun, diff, quit, secs, done, done_at)
  values (p_uid, left(p_story, 60), p_chars, p_fun, p_diff, coalesce(p_quit, false), p_secs, coalesce(p_done, false),
          case when p_done then now() end)
  on conflict (uid, story) do update set chars = excluded.chars, fun = excluded.fun, diff = excluded.diff,
    quit = excluded.quit, secs = coalesce(excluded.secs, minato_read.secs),
    done = minato_read.done or excluded.done,
    done_at = coalesce(minato_read.done_at, excluded.done_at), updated_at = now();
  return 'ok';
end $$;

create or replace function minato_word(p_uid uuid, p_word text)
returns text language plpgsql security definer set search_path = public as $$
begin
  if not exists(select 1 from minato_member where uid = p_uid) then return 'nouser'; end if;
  insert into minato_word(uid, word) values (p_uid, left(p_word, 40)) on conflict do nothing;
  return 'ok';
end $$;

-- 広場のまとめ
create or replace function minato_class(p_uid uuid)
returns json language plpgsql security definer set search_path = public as $$
declare me minato_member; c minato_class; ws timestamptz := minato_week_start();
begin
  select * into me from minato_member where uid = p_uid;
  if not found then return null; end if;
  select * into c from minato_class where code = me.code;
  return json_build_object(
    'name', c.name,
    'members', (select count(*) from minato_member where code = c.code),
    'total', (select coalesce(sum(r.chars), 0) from minato_read r join minato_member m using(uid) where m.code = c.code and r.done),
    'week', (select coalesce(sum(r.chars), 0) from minato_read r join minato_member m using(uid) where m.code = c.code and r.done and r.done_at >= ws),
    'mine', (select coalesce(sum(chars), 0) from minato_read where uid = p_uid and done and done_at >= ws),
    'rank', coalesce((select json_agg(x) from (select m.nick, sum(r.chars) chars, count(*) n from minato_read r join minato_member m using(uid)
        where m.code = c.code and m.rank and r.done and r.done_at >= ws group by m.nick order by 2 desc limit 5) x), '[]'),
    'fun', coalesce((select json_agg(x) from (select r.story, count(*) n, round(avg(r.fun), 1) avg from minato_read r join minato_member m using(uid)
        where m.code = c.code and r.fun is not null group by r.story having count(*) >= 3 order by 3 desc, 2 desc limit 5) x), '[]'),
    'most', coalesce((select json_agg(x) from (select r.story, count(*) n from minato_read r join minato_member m using(uid)
        where m.code = c.code and r.done group by r.story having count(*) >= 3 order by 2 desc limit 5) x), '[]'),
    'words', coalesce((select json_agg(x) from (select w.word, count(*) n from minato_word w join minato_member m using(uid)
        where m.code = c.code group by w.word having count(*) >= 2 order by 2 desc limit 10) x), '[]'));
end $$;

-- 星・コメント・リアクション -------------------------------------------------
-- 全部の話の 平均・票数・コメント数・読了数（並べかえと毎週の入れかえに使う）
create or replace function minato_stats()
returns json language sql security definer set search_path = public stable as $$
  select coalesce(json_agg(x), '[]') from (
    select s.story,
      (select round(avg(stars)::numeric, 2) from minato_rating where story = s.story) avg,
      (select count(*) from minato_rating where story = s.story) n,
      (select count(*) from minato_comment where story = s.story and not hidden) c,
      (select count(*) from minato_read where story = s.story and done) reads
    from (select story from minato_rating union select story from minato_comment union select story from minato_read) s) x $$;

create or replace function minato_rate(p_dev text, p_story text, p_stars int)
returns json language plpgsql security definer set search_path = public as $$
begin
  if p_stars is null then delete from minato_rating where dev = p_dev and story = p_story;
  else
    insert into minato_rating(dev, story, stars) values (left(p_dev, 64), left(p_story, 60), p_stars)
    on conflict (dev, story) do update set stars = excluded.stars, at = now();
  end if;
  return (select json_build_object('avg', round(avg(stars)::numeric, 2), 'n', count(*)) from minato_rating where story = p_story);
end $$;

create or replace function minato_comments(p_story text, p_dev text)
returns json language sql security definer set search_path = public stable as $$
  select coalesce(json_agg(x order by x.at), '[]') from (
    select c.id, c.nick, c.body, c.at, c.dev = p_dev mine,
      (select coalesce(json_object_agg(emoji, n), '{}') from (select emoji, count(*) n from minato_reaction where comment_id = c.id group by emoji) e) r,
      (select coalesce(json_agg(emoji), '[]') from minato_reaction where comment_id = c.id and dev = p_dev) my
    from minato_comment c where c.story = p_story and not c.hidden) x $$;

create or replace function minato_comment(p_story text, p_dev text, p_uid uuid, p_body text)
returns text language plpgsql security definer set search_path = public as $$
declare m minato_member;
begin
  select * into m from minato_member where uid = p_uid;
  if not found then return 'join'; end if;
  if char_length(trim(coalesce(p_body, ''))) = 0 then return 'empty'; end if;
  if char_length(trim(p_body)) > 300 then return 'long'; end if;
  if (select count(*) from minato_comment where uid = p_uid and at > now() - interval '10 minutes') >= 5 then return 'slow'; end if;
  insert into minato_comment(story, uid, dev, nick, body) values (left(p_story, 60), p_uid, left(p_dev, 64), m.nick, trim(p_body));
  return 'ok';
end $$;

create or replace function minato_uncomment(p_id bigint, p_dev text)
returns text language sql security definer set search_path = public as $$
  update minato_comment set hidden = true where id = p_id and dev = p_dev returning 'ok' $$;

create or replace function minato_react(p_comment bigint, p_dev text, p_emoji text)
returns text language plpgsql security definer set search_path = public as $$
begin
  if exists(select 1 from minato_reaction where comment_id = p_comment and dev = p_dev and emoji = p_emoji) then
    delete from minato_reaction where comment_id = p_comment and dev = p_dev and emoji = p_emoji; return 'off';
  end if;
  insert into minato_reaction(comment_id, dev, emoji) values (p_comment, left(p_dev, 64), p_emoji);
  return 'on';
end $$;

-- 公開する関数（それ以外は anon から見えない）
revoke all on all functions in schema public from anon;
grant execute on function minato_join(text, uuid, text, boolean, text), minato_read(uuid, text, int, int, int, boolean, int, boolean),
  minato_word(uuid, text), minato_class(uuid), minato_stats(), minato_rate(text, text, int), minato_comments(text, text),
  minato_comment(text, text, uuid, text), minato_uncomment(bigint, text), minato_react(bigint, text, text) to anon;

-- ここを書きかえる：('合言葉', 'クラス名')。クラスが2つ以上あれば、行を増やす
insert into minato_class(code, name) values ('ここに合言葉', '日本語1A') on conflict (code) do nothing;
