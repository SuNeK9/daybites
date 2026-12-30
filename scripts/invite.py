#!/usr/bin/env python3
"""管理食迹普通账号。在 Mac 通过 SSH 调用工位机，或在工位机直接运行。

python3 scripts/invite.py --dry-run 小明
python3 scripts/invite.py 小明
python3 scripts/invite.py --delete --dry-run 小明
python3 scripts/invite.py --delete 小明

邀请码是可重复使用的登录凭证。只私发给对应用户。不要与发布、重启或手工改配置同时执行。
删除会清除账号、登录凭证和关联数据。确认时须再次输入完整昵称。历史备份不变。
"""

import argparse
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

ROOT = Path(r"C:\DayBites")
INVITES = "DAYBITES_INVITES"
KEY = "DAYBITES_OWNER_SESSION_KEY"


class Refused(Exception):
    """Only non-sensitive messages may be shown to the operator."""


def validate_name(value):
    value = value.strip()
    if value == "本人" or not re.fullmatch(r"\w[\w. -]{0,99}", value):
        raise Refused("请输入普通用户昵称，首字用文字、数字或下划线，最长 100 字。")
    return value


def unique_mapping(items):
    result = dict(items)
    if len(result) != len(items):
        raise Refused("配置中存在重复账号，已停止。")
    return result


def settings(raw):
    from dotenv.parser import parse_stream

    fields = list(parse_stream(io.StringIO(raw.decode("utf-8"))))
    config = {}
    for field in fields:
        if field.error or (
            field.key
            in (
                INVITES,
                KEY,
                "DAYBITES_AI_DAILY_LIMIT",
                "DAYBITES_AI_UNLIMITED_ACCOUNT",
            )
            and field.key in config
        ):
            raise Refused("生产配置有语法错误或重复设置，已停止。")
        if field.key:
            config[field.key] = field.value
    if not config.get(KEY) or not config.get(INVITES):
        raise Refused("缺少生产登录配置，已停止。")
    return config, fields


def updated_config(config, fields, mapping):
    # Quote as a literal dotenv string. Preserve other settings and line endings.
    payload = json.dumps(mapping, ensure_ascii=False, separators=(",", ":"))
    quoted = "'" + payload.replace("\\", "\\\\").replace("'", "\\'") + "'"
    parts = []
    for field in fields:
        line = field.original.string
        if field.key == INVITES:
            prefix, _, old = line.partition("=")
            tail = re.search(
                r"""}(?:[ \t]*['"])?([ \t]*(?:#[^\r\n]*)?(?:\r?\n)?)\Z""", old
            )
            if not tail:
                raise Refused("无法安全保留邀请码配置格式，已停止。")
            line = prefix + "=" + quoted + tail[1]
        parts.append(line)
    data = "".join(parts).encode("utf-8")
    if settings(data)[0] != {**config, INVITES: payload}:
        raise Refused("配置回读校验失败，已停止。")
    return data


def replace_config(path, expected, content):
    # ReplaceFileW preserves the existing production file's access control list.
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        if tmp.read_bytes() != content or path.read_bytes() != expected:
            raise Refused("配置已变更或临时文件校验失败，已停止。")
        if os.name == "nt":
            import ctypes

            replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
            replace.argtypes = [ctypes.c_wchar_p] * 3 + [
                ctypes.c_uint,
                ctypes.c_void_p,
                ctypes.c_void_p,
            ]
            replace.restype = ctypes.c_int
            if not replace(str(path), str(tmp), None, 0, None, None):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


@contextmanager
def login_environment():
    """Do not leave a proposed mapping in the process environment after preview."""
    previous = {key: os.environ.get(key) for key in (KEY, INVITES)}
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@contextmanager
def account_change(root, username, dry_run):
    """Share the write lock and config checks between registration and deletion."""
    from daybites.database import APP_ID
    from daybites.web.compat import invites, login_hash

    folder = root / "data/py-live"
    database = folder / "journal.sqlite3"
    env = root / "config/production.env"
    if not (folder / "verified").is_file() or any(
        not p.is_file() or p.is_symlink() for p in (database, env)
    ):
        raise Refused("未找到已完成迁移的食迹数据库或生产配置。")

    mode = "ro" if dry_run else "rw"
    uri = database.as_uri() + "?mode=" + mode
    with login_environment(), closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        if not dry_run:
            db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN" if dry_run else "BEGIN IMMEDIATE")
        if (
            db.execute("PRAGMA application_id").fetchone()[0] != APP_ID
            or db.execute("PRAGMA user_version").fetchone()[0] != 1
        ):
            raise Refused("数据库版本不匹配，已停止。")
        before = env.read_bytes()
        config, fields = settings(before)
        if "invite:" + username == config.get("DAYBITES_AI_UNLIMITED_ACCOUNT"):
            raise Refused("不能操作特权账号。")
        os.environ[KEY] = config[KEY]
        os.environ[INVITES] = config[INVITES]
        codes = json.loads(config[INVITES], object_pairs_hook=unique_mapping)
        if not isinstance(codes, dict) or invites() != codes:
            raise Refused("邀请码配置无效。")
        existing = dict(
            db.execute(
                "SELECT name,login_hash FROM profiles JOIN accounts USING(owner)"
            )
        )
        if any(existing.get(user) != login_hash(code) for user, code in codes.items()):
            raise Refused("账号与生产登录配置不一致，请先核对，未作更改。")

        yield db, config, codes

        after = updated_config(config, fields, codes)
        os.environ[INVITES] = settings(after)[0][INVITES]
        if invites() != codes:
            raise Refused("变更未通过服务端校验。")
        if dry_run:
            return
        replace_config(env, before, after)
        try:
            if env.read_bytes() != after:
                raise Refused("配置写入后又被更改，请核对账号状态。")
            db.commit()
        except BaseException:
            if db.in_transaction:
                replace_config(env, after, before)
            raise


def issue(root, username, dry_run=False):
    from daybites.context import encode
    from daybites.domain.journal import empty, name, uid
    from daybites.web.compat import login_hash

    username = name(validate_name(username))
    with account_change(root, username, dry_run) as (db, config, codes):
        if (
            username in codes
            or db.execute("SELECT 1 FROM profiles WHERE name=?", (username,)).fetchone()
        ):
            raise Refused("该昵称已被使用。原登录码没有变更，请换一个昵称。")
        daily = int(config.get("DAYBITES_AI_DAILY_LIMIT") or "20")
        if daily <= 0:
            raise Refused("请先核对生产每日额度。")
        code = secrets.token_urlsafe(32)
        codes[username] = code
        if dry_run:
            return None

        # Same rows as accounts.provision. Keep both inserts in the existing
        # transaction; production.profiles would resync every account and session.
        owner = uid()
        db.execute(
            "INSERT INTO accounts(owner,login_hash) VALUES(?,?)",
            (owner, login_hash(code)),
        )
        db.execute(
            "INSERT INTO profiles(owner,name,data,daily) VALUES(?,?,?,?)",
            (owner, username, encode(empty()), daily),
        )
        return code


def deletion_plan(db, config, codes, username):
    from runtime_adapters.storage import TABLES, table_name

    row = db.execute(
        "SELECT owner,login_hash,daily,data FROM profiles JOIN accounts USING(owner) "
        "WHERE name=? COLLATE BINARY",
        (username,),
    ).fetchone()
    if not row or username not in codes:
        raise Refused("未找到精确匹配且已启用的普通账号，未删除。")
    owner, login, daily, data = row

    tables = {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    admin = (
        db.execute("SELECT value FROM site_meta WHERE key='admin_owner'").fetchone()
        if "site_meta" in tables
        else None
    )
    if not owner or (admin and owner == admin[0]) or daily is None or len(codes) <= 1:
        raise Refused("不能删除特权账号、管理员账号或最后一个登录账号。")
    if (
        "agent_tasks" in tables
        and db.execute(
            "SELECT 1 FROM agent_tasks WHERE owner=? AND json_extract(payload,'$.state') "
            "IN ('received','planning','executing','verifying') LIMIT 1",
            (owner,),
        ).fetchone()
    ):
        raise Refused("该账号仍在处理请求，等请求结束后再试。")

    # Resolve optional migration tables and both runtime versions. Only known
    # owner-scoped tables can be removed. Children precede their parent rows.
    order = (
        "sessions",
        "usage",
        "samples",
        "turns",
        "usage_baseline",
        "mutations",
        "reservations",
        "letters",
        "chat",
        "media",
        "feedback",
        "feedback_images",
        "staging",
        "sample_images",
        "contributions",
        "bonus",
        "legacy_undo",
        "legacy_feedback",
        *(table_name(t) for t in TABLES),
        "membership",
        "profiles",
        "accounts",
    )
    owned = {
        r[0]
        for r in db.execute(
            "SELECT m.name FROM sqlite_master m JOIN pragma_table_info(m.name) p "
            "WHERE m.type='table' AND p.name='owner'"
        )
    }
    if owned.difference(order):
        raise Refused("数据库中有未识别的账号数据表，请先核对脚本版本。")
    counts = {
        table: db.execute(
            f"SELECT count(*) FROM {table} WHERE owner=?", (owner,)
        ).fetchone()[0]
        for table in order
        if table in owned
    }
    if counts.get("accounts") != 1 or counts.get("profiles") != 1:
        raise Refused("账号数据不完整，已停止。")
    export = None
    if counts.get("contributions"):
        path = Path(config.get("DAYBITES_DATASET_DIR") or "")
        export = path / "python-py-live"
        if not path.is_absolute() or not path.is_dir() or export.is_symlink():
            raise Refused("无法确认样本导出目录，未删除。")

    # Re-check the same owner, login, ledger and row counts after confirmation.
    # Only a keyed digest and aggregate counts leave the server.
    proof = json.dumps([username, owner, login, data, counts], ensure_ascii=False)
    result = {
        "entries": len(json.loads(data)["entries"]),
        "sessions": counts.get("sessions", 0),
        "chats": counts.get("chat", 0),
        "samples": counts.get("contributions", 0),
        "token": hmac.digest(
            config[KEY].encode(), b"delete:" + proof.encode(), "sha256"
        ).hex(),
    }
    del codes[username]
    return result, owner, counts, "legacy_sample_refs" in tables, export


def preview_delete(root, username):
    username = validate_name(username)
    with account_change(root, username, True) as args:
        return deletion_plan(*args, username)[0]


def delete_account(root, username, token):
    username = validate_name(username)
    with account_change(root, username, False) as (db, config, codes):
        info, owner, counts, legacy, export = deletion_plan(db, config, codes, username)
        if (
            not isinstance(token, str)
            or not token.isascii()
            or not hmac.compare_digest(info["token"], token)
        ):
            raise Refused("预览后账号或数据已发生变化，请重新核对。未删除。")
        if legacy:
            db.execute(
                "DELETE FROM legacy_sample_refs WHERE id IN "
                "(SELECT id FROM contributions WHERE owner=?)",
                (owner,),
            )
        # reviews cascade from contributions. SQLite's foreign keys stay on.
        for table, n in counts.items():
            if (
                n
                and db.execute(f"DELETE FROM {table} WHERE owner=?", (owner,)).rowcount
                != n
            ):
                raise Refused("关联记录数量不一致，删除已回滚。")
    if export:
        try:
            from daybites.database import Sandbox
            from daybites.infrastructure.exports import publish

            store = Sandbox(root / "data/py-live", production=True)
            store.export = export
            publish(store)
        except Exception:  # noqa: BLE001 - database commit already succeeded
            raise Refused(
                "账号已删除，但样本导出同步失败。请检查导出目录并重新同步。"
            ) from None


def remote(username, dry_run, *, delete=False, token=None):
    # No nickname, credential or environment values in the remote shell command.
    args = [
        "invite.py",
        *(["--delete"] if delete else []),
        *(["--dry-run"] if dry_run else []),
        "--",
        username,
    ]
    preview = delete and dry_run
    source = (
        "import sys\nsys.argv = "
        + ascii(args)
        + "\n__name__ = 'invite_worker'\n"
        + Path(__file__).read_text("utf-8")
        + f"\nsys.exit(main(worker=True, token={token!a}))\n"
    )
    result = subprocess.run(
        [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ConnectTimeout=10",
            "daybites-host",
            r"C:\DayBites\py-cut\runtime\python.exe -B -X utf8 -",
        ],
        input=source.encode("utf-8"),
        check=False,
        **({"stdout": subprocess.PIPE} if preview else {}),
    )
    if result.returncode == 255:
        if dry_run:
            raise Refused(
                "只读检查未完成。请确认已连接 Tailscale 且可通过 SSH 访问 daybites-host。"
            )
        raise Refused(
            "请检查 Tailscale 和 SSH。若中途断开，请先核对账号状态，勿重复操作。"
        )
    if preview:
        if result.returncode:
            raise Refused("未能完成删除预览，未作更改。")
        return json.loads(result.stdout)
    return result.returncode


def confirm_delete(username, dry_run):
    if os.name == "nt":
        info = preview_delete(ROOT, username)
    else:
        info = remote(username, True, delete=True)
    print(f"待删除的食迹账号「{username}」")
    print(
        f"账本 {info['entries']} 条，登录会话 {info['sessions']} 个，聊天记录 {info['chats']} 条，共享样本 {info['samples']} 条。"
    )
    print(
        "删除将撤销邀请码并清除该账号及其关联数据，包括照片、反馈和历史记录。历史备份不变。"
    )
    if dry_run:
        print("仅预览，未删除。")
        return 0
    if input("此操作无法撤销。请再次输入完整昵称确认，直接回车取消：") != username:
        print("已取消，未删除。")
        return 0
    if os.name == "nt":
        delete_account(ROOT, username, info["token"])
    else:
        status = remote(username, False, delete=True, token=info["token"])
        if status:
            return status
    print(f"已删除账号「{username}」，原邀请码和会话已失效。")
    print(
        "如需将该昵称给另一人使用，请先重启 DayBites-API，避免旧版登录信息关联新账号。"
    )
    return 0


def main(*, worker=False, token=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("name", nargs="?", help="账号昵称，省略则交互输入")
    parser.add_argument(
        "--delete", action="store_true", help="预览并确认删除指定普通账号"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只检查或预览，不创建或删除账号，也不显示邀请码",
    )
    args = parser.parse_args()
    try:
        prompt = "请输入待删除的昵称：" if args.delete else "请输入新用户昵称："
        username = validate_name(args.name if args.name is not None else input(prompt))
        if worker or os.name == "nt":
            sys.path.insert(0, str(ROOT / "py-cut"))
        if args.delete:
            if not worker:
                return confirm_delete(username, args.dry_run)
            if args.dry_run:
                print(json.dumps(preview_delete(ROOT, username)))
            else:
                delete_account(ROOT, username, token)
            return 0
        if not worker and os.name != "nt":
            return remote(username, args.dry_run)
        code = issue(ROOT, username, args.dry_run)
        if args.dry_run:
            print(f"检查通过，昵称「{username}」可用。未创建账号。")
        else:
            print(
                f"已创建食迹账号「{username}」。以下登录码可重复使用，请仅私发给本人。"
            )
            print(code)
        return 0
    except (EOFError, KeyboardInterrupt):
        print("\n已中止。如在提交时中断，请核对账号状态。", file=sys.stderr)
    except Refused as exc:
        print(exc, file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - never expose production exception details
        # Avoid emitting config data, SQL parameters or a traceback containing secrets.
        print(
            f"操作异常（{type(exc).__name__}），请先核对配置和账号状态。",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
