"""Command-line helper: create or reset an admin account.

    python manage.py admin       # interactive: username + password
    python manage.py gateway HOST PORT --pilot USER
    python manage.py gateway HOST PORT --all
"""
import argparse
import getpass
import json
import sys
import time

import db
import node_access
from main import USERNAME_RE, hash_pw


def admin():
    db.init()
    name = input("管理员用户名: ").strip()
    if not USERNAME_RE.match(name):
        sys.exit("用户名 2-32 位，只能包含字母、数字、中文、_ . -")
    pw = getpass.getpass("密码（至少 8 位，输入时不显示）: ")
    if len(pw) < 8:
        sys.exit("密码至少 8 位")
    if getpass.getpass("再输入一次: ") != pw:
        sys.exit("两次输入不一致")
    u = db.one("select id from users where username=?", (name,))
    if u:
        db.x("update users set pw_hash=?, is_admin=1, enabled=1 where id=?", (hash_pw(pw), u["id"]))
        print(f"已重置 {name} 的密码，并设为管理员。")
    else:
        db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at) values(?,?,1,1,?,?)",
             (name, hash_pw(pw), db.new_token(), int(time.time())))
        print(f"已创建管理员 {name}。")


def gateway():
    parser = argparse.ArgumentParser()
    parser.add_argument("host")
    parser.add_argument("port", type=int)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--pilot")
    scope.add_argument("--all", action="store_true")
    args = parser.parse_args(sys.argv[2:])
    pilot = None
    if args.pilot is not None:
        u = db.one("select id from users where username=? and is_admin=0 and enabled=1", (args.pilot,))
        if not u:
            parser.error("试用账号必须是已启用的普通账号")
        pilot = u["id"]
    cfg = node_access.endpoint(args.host, args.port, pilot)
    old = node_access.settings()
    if old and old["pilot"] != pilot and pilot is not None:
        parser.error("不能将已接入网关的账号退回直连")
    if db.one("""select 1 from node_grants g join sources s on s.id=g.source_id
                 join users u on g.user_id=u.id where s.chain=1 and s.admin_only=0 and u.is_admin=0
                 and (? is null or u.id=?) limit 1""", (pilot, pilot)):
        parser.error("请先移除目标账号的手动前置中转授权")
    db.set_setting("node_gateway", json.dumps(cfg))
    print("已配置账号范围。请验证网关连通性，旧直连配置仍需在上游停用。")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "admin":
        admin()
    elif len(sys.argv) > 1 and sys.argv[1] == "gateway":
        gateway()
    else:
        print(__doc__)
