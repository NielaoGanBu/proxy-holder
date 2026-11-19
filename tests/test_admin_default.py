import pytest

pytest.importorskip("fastapi")

import db  # noqa: E402
import main  # noqa: E402
import subgen  # noqa: E402

ADMIN_RULES = "prepend-rules:\n  - DOMAIN-SUFFIX,admin.example.com,DIRECT\n"
USER_RULES = "prepend-rules:\n  - DOMAIN-SUFFIX,user.example.com,DIRECT\n"


@pytest.fixture(autouse=True)
def clean_settings():
    for k in ("default_override", "admin_default_override"):
        db.x("delete from settings where key=?", (k,))
    yield


def user(is_admin, override=""):
    return {"is_admin": is_admin, "override": override}


def test_falls_back_to_builtin_default():
    assert main.effective_override(user(1)) == subgen.DEFAULT_OVERRIDE
    assert main.effective_override(user(0)) == subgen.DEFAULT_OVERRIDE


def test_admins_get_admin_default_users_do_not():
    db.set_setting("default_override", USER_RULES)
    db.set_setting("admin_default_override", ADMIN_RULES)
    assert main.effective_override(user(1)) == ADMIN_RULES
    assert main.effective_override(user(0)) == USER_RULES


def test_empty_admin_default_means_same_as_users():
    db.set_setting("default_override", USER_RULES)
    db.set_setting("admin_default_override", "")
    assert main.effective_override(user(1)) == USER_RULES


def test_own_rules_win():
    db.set_setting("admin_default_override", ADMIN_RULES)
    assert main.effective_override(user(1, "rules: []\n")) == "rules: []\n"
