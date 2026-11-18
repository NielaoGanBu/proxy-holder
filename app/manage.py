"""Command-line helper: create or reset an admin account.

    python manage.py admin       # interactive: username + password
"""
import getpass
import sys
import time

import db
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


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "admin":
        admin()
    else:
        print(__doc__)
