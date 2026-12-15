"""SQLite storage for SubHub."""
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

DB_PATH = os.environ.get("SUBHUB_DB", "/opt/subhub/data/subhub.db")

_lock = threading.RLock()
_conn = None

SCHEMA = """
create table if not exists users(
  id integer primary key autoincrement,
  username text unique not null,
  pw_hash text not null,
  is_admin integer not null default 0,
  enabled integer not null default 1,
  token text unique not null,
  override text not null default '',
  last_sub_at integer not null default 0,
  created_at integer not null
);
create table if not exists sources(
  id integer primary key autoincrement,
  name text not null,
  kind text not null,
  url text not null default '',
  content text not null default '',
  exclude text not null default '',
  enabled integer not null default 1,
  proxies text not null default '[]',
  last_fetch integer not null default 0,
  last_error text not null default '',
  created_at integer not null
);
create table if not exists node_status(
  key text primary key,
  source_id integer,
  name text,
  type text,
  server text,
  status text not null default 'unknown',
  latency integer,
  fail_count integer not null default 0,
  last_check integer not null default 0,
  last_change integer not null default 0,
  history text not null default '[]',
  latencies text not null default '{}'
);
create table if not exists node_grants(
  user_id integer not null,
  source_id integer not null,
  node_key text not null default '',
  primary key(user_id, source_id, node_key)
);
create table if not exists node_access(
  user_id integer not null,
  source_id integer not null,
  node_key text not null,
  password text not null,
  fingerprint text unique not null,
  primary key(user_id, node_key)
);
create index if not exists node_access_source on node_access(source_id);
create trigger if not exists access_user_deleted after delete on users begin
  delete from node_access where user_id=old.id;
end;
create trigger if not exists access_user_changed after update of enabled,is_admin,token on users
when new.enabled<>old.enabled or new.is_admin<>old.is_admin or new.token<>old.token begin
  delete from node_access where user_id=old.id;
end;
create trigger if not exists access_source_deleted after delete on sources begin
  delete from node_access where source_id=old.id;
end;
create trigger if not exists access_source_disabled after update of enabled,admin_only,owner_id,chain on sources
when new.enabled=0 or new.admin_only<>0 or new.owner_id<>0 or new.chain<>0 begin
  delete from node_access where source_id=old.id;
end;
create table if not exists settings(key text primary key, value text not null);
create table if not exists node_names(key text primary key, name text not null);
create table if not exists node_order(key text primary key, pos integer not null);
create table if not exists events(
  id integer primary key autoincrement,
  ts integer not null,
  level text not null,
  message text not null
);
create table if not exists client_devices(
  id integer primary key autoincrement,
  user_id integer not null,
  token_hash text unique not null,
  pwv text not null,
  name text not null default '',
  platform text not null default '',
  created_at integer not null,
  last_seen_at integer not null default 0
);
create index if not exists client_devices_user on client_devices(user_id);
create table if not exists invites(
  id integer primary key autoincrement,
  code text unique not null,
  created_by integer not null,
  note text not null default '',
  max_uses integer not null default 1,
  uses integer not null default 0,
  expires_at integer not null default 0,
  created_at integer not null
);
create table if not exists email_codes(
  id integer primary key autoincrement,
  email text not null,
  invite_id integer not null,
  code_hash text not null,
  ip text not null default '',
  attempts integer not null default 0,
  used integer not null default 0,
  expires_at integer not null,
  created_at integer not null
);
create index if not exists email_codes_email on email_codes(email);
"""

DEFAULT_SETTINGS = {
    "check_interval": "300",
    "fail_threshold": "3",
    "test_timeout": "5000",
    "source_refresh": "21600",
    "notify_recovery": "1",
    "hide_offline": "0",
    "smtp_host": "",
    "smtp_port": "465",
    "smtp_security": "ssl",
    "smtp_user": "",
    "smtp_pass": "",
    "smtp_from": "",
    "alert_to": "",
    "client_notice": "",
}


def conn():
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("pragma journal_mode=wal")
        _conn.executescript(SCHEMA)
        _conn.commit()
        try:
            os.chmod(DB_PATH, 0o600)
        except OSError:
            pass
    return _conn


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def x(sql, args=()):
    with _lock:
        c = conn()
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


def xc(sql, args=()):
    """Like x() but returns the number of changed rows (for compare-and-set updates)."""
    with _lock:
        c = conn()
        cur = c.execute(sql, args)
        c.commit()
        return cur.rowcount


@contextmanager
def transaction():
    with _lock, conn() as c:
        yield c


def batch(*statements):
    """Run (SQL, rows) batches in one short transaction; roll back the whole batch on failure."""
    with transaction() as c:
        for sql, rows in statements:
            c.executemany(sql, rows)


def init():
    conn()
    cols = {r["name"] for r in q("pragma table_info(sources)")}
    if "chain" not in cols:
        x("alter table sources add column chain integer not null default 0")
    if "exclusive" not in cols:
        x("alter table sources add column exclusive integer not null default 0")
    if "owner_id" not in cols:  # 0: the shared pool admins maintain; otherwise the user who added it
        x("alter table sources add column owner_id integer not null default 0")
    if "admin_only" not in cols:
        x("alter table sources add column admin_only integer not null default 0")
        # chained sources are the residential-IP ones: never hand them to ordinary users
        x("update sources set admin_only=1 where chain=1")
    if "via" not in cols:  # chained sources: node keys to try as the first hop, in order ('[]' = follow TRANSIT_GROUP)
        x("alter table sources add column via text not null default '[]'")
    if "latencies" not in {r["name"] for r in q("pragma table_info(node_status)")}:
        x("alter table node_status add column latencies text not null default '{}'")
    ucols = {r["name"] for r in q("pragma table_info(users)")}
    if "email" not in ucols:
        x("alter table users add column email text not null default ''")
    if "invited_by" not in ucols:
        x("alter table users add column invited_by integer not null default 0")
    if "invite_id" not in ucols:
        x("alter table users add column invite_id integer not null default 0")
    x("create unique index if not exists users_email on users(email) where email<>''")
    if not one("select value from settings where key='grants_migrated'"):
        # before grants existed every account got every source: keep that for the accounts that already
        # exist (minus admin-only sources); accounts created from now on start with no nodes
        for u in q("select id from users where is_admin=0"):
            for s in q("select id from sources where owner_id=0 and admin_only=0"):
                x("insert or ignore into node_grants(user_id,source_id,node_key) values(?,?,'')", (u["id"], s["id"]))
        x("insert into settings(key,value) values('grants_migrated','1')")
    for k, v in DEFAULT_SETTINGS.items():
        x("insert or ignore into settings(key,value) values(?,?)", (k, v))
    x("insert or ignore into settings(key,value) values('secret_key',?)", (secrets.token_urlsafe(48),))
    x("insert or ignore into settings(key,value) values('mihomo_secret',?)", (secrets.token_urlsafe(24),))


def get_setting(key, default=None):
    r = one("select value from settings where key=?", (key,))
    if r is None:
        return DEFAULT_SETTINGS.get(key, default)
    return r["value"]


def get_int(key, default=0):
    try:
        return int(get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def set_setting(key, value):
    x("insert into settings(key,value) values(?,?) on conflict(key) do update set value=excluded.value",
      (key, str(value)))


def log_event(level, message):
    x("insert into events(ts,level,message) values(?,?,?)", (int(time.time()), level, message))
    x("delete from events where id <= (select max(id) from events) - 500")


def new_token():
    return secrets.token_urlsafe(24)


def loads(s, default):
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default
