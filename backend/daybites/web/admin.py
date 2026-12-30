"""Local CLI for DayBites single-admin initialization, transfer, and legacy migration.

Usage (from backend/):
  python -m daybites.web.admin status [--dir PATH] [--production]
  python -m daybites.web.admin init <name> [--limit N | --unlimited] [--dir PATH]
  python -m daybites.web.admin set-admin <target> [--by-owner] [--dir PATH] [--production]
  python -m daybites.web.admin migrate-legacy [--name 本人] [--dir PATH] [--production]
"""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from ..database import LAB_DIR, Sandbox
from ..domain.journal import LedgerError
from ..infrastructure.accounts import (
    admin_status,
    migrate_legacy_admin,
    provision,
    set_admin,
)


def open_store(args) -> Sandbox:
    directory, production = args.dir, args.production
    if production and not directory:
        raise ValueError("使用 --production 时必须显式指定 --dir 数据目录")
    folder = Path(directory).absolute() if directory else LAB_DIR
    create = args.command == "init"
    if create and (
        production
        or os.getenv("DAYBITES_INVITES")
        or (folder / "journal.sqlite3").exists()
        or any(
            (p / "config" / "production.env").is_file()
            for p in (folder, *folder.parents)
        )
    ):
        raise ValueError("生产同步库禁止 init，请核对已有账号后迁移或绑定管理员")
    return Sandbox(
        folder, production=production, create=create, readonly=args.command == "status"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m daybites.web.admin",
        description="管理 DayBites 单管理员绑定（不触碰线上配置，仅操作目标 SQLite 数据库）。",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--dir",
        default=None,
        help="数据库所在目录（默认 backend/.lab）",
    )
    common.add_argument(
        "--production",
        action="store_true",
        help="打开目录中的 journal.sqlite3 而非本地测试库文件名",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", parents=[common], help="查看当前管理员状态与待审申请数")

    p_init = sub.add_parser(
        "init", parents=[common], help="创建新账号并将其初始化为唯一管理员"
    )
    p_init.add_argument("name", help="管理员账号原始名称")
    quota_group = p_init.add_mutually_exclusive_group()
    quota_group.add_argument(
        "--limit",
        type=int,
        default=20,
        help="每日智能识别额度（1–100，默认 20；管理员不自动附送无限额度）",
    )
    quota_group.add_argument(
        "--unlimited",
        action="store_true",
        help="显式授予不限次每日额度",
    )

    p_set = sub.add_parser(
        "set-admin",
        parents=[common],
        help="将现有有效账号设为（或转交为）唯一管理员",
    )
    p_set.add_argument(
        "target", help="目标账号原始名称，配合 --by-owner 时为 owner 标识"
    )
    p_set.add_argument(
        "--by-owner",
        action="store_true",
        help="按稳定的 owner ID 匹配而非原始名称",
    )

    p_mig = sub.add_parser(
        "migrate-legacy",
        parents=[common],
        help="显式、幂等地将旧库管理员绑定到 site_meta.admin_owner",
    )
    p_mig.add_argument(
        "--name",
        default="本人",
        help="旧库管理员的原始名称（默认：本人）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        store = open_store(args)
        if args.command == "status":
            print(json.dumps(admin_status(store), ensure_ascii=False))
            return 0
        if args.command == "init":
            limit = None if args.unlimited else args.limit
            code = provision(store, args.name, limit=limit, admin=True)
            print(code)
            return 0
        if args.command == "set-admin":
            result = set_admin(store, args.target, by_owner=args.by_owner)
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.command == "migrate-legacy":
            result = migrate_legacy_admin(store, legacy_name=args.name)
            print(json.dumps(result, ensure_ascii=False))
            return 0
    except LedgerError as exc:
        print(exc.detail, file=sys.stderr)
        return 1
    except sqlite3.Error:
        print("数据库结构不符或无法访问，请检查路径、版本与权限", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
