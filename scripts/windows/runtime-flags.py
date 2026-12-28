"""Manual, atomic V2 rollout on the Windows host. Never print identities or secrets."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"C:\DayBites")
FLAGS = ROOT / "config/runtime-v2.json"
sys.path.insert(0, str(ROOT / "py-cut"))


def revision(data):
    return hashlib.sha256(data).hexdigest() if data is not None else "missing"


def read(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def payload(config):
    # Keep set order stable across processes so equivalent settings have a
    # reproducible file revision. Compare the previous bytes, not a re-encoding.
    fields = config.model_dump(mode="json")
    for name in ("accounts", "v2_enabled_kinds"):
        fields[name] = sorted(fields[name])
    return fields


def replace(path, expected, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        with tmp.open("wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if tmp.read_bytes() != data or revision(read(path)) != expected:
            raise SystemExit("Flag file changed. Check status first.")
        os.replace(tmp, path)
        if read(path) != data:
            raise SystemExit("Flag file raced. Check status.")
    finally:
        tmp.unlink(missing_ok=True)


def validate(config, known):
    kinds = config.v2_enabled_kinds
    if config.runtime_assignment == "allowlist":
        if not config.accounts or not config.accounts <= set(known):
            raise SystemExit("Expected only known accounts in allowlist")
    elif config.accounts:
        raise SystemExit("Accounts are for allowlist mode only")
    if config.runtime_assignment == "v1" and kinds:
        raise SystemExit("Disable new kinds for v1")
    if "meal" in kinds and (
        not {"save", "edit"} <= kinds or not config.v2_commit_enabled
    ):
        raise SystemExit("Meal assignment needs save, edit and commit")
    if config.runtime_assignment != "v1" and not kinds:
        raise SystemExit("No kinds enabled")


def main():
    from daybites.infrastructure.rollout import Rollout, Settings

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("status", "validate", "apply", "stop"))
    cli.add_argument("--expect", help="status revision for apply or stop")
    args = cli.parse_args()
    before = read(FLAGS)
    if args.action in ("apply", "stop") and args.expect != revision(before):
        raise SystemExit("Run status first and supply its revision with --expect")
    if args.action == "status":
        config = Settings(FLAGS).read()
        if before is not None:
            try:
                Rollout.model_validate_json(before)
            except ValueError:
                raise SystemExit(
                    f"Invalid file, defaults active. Revision {revision(before)}"
                ) from None
    elif args.action == "stop":
        config = Rollout()
    else:
        from daybites.web.compat import invites
        from daybites.web.production import configure

        configure(ROOT)
        try:
            config = Rollout.model_validate_json(sys.stdin.buffer.read(65537))
        except ValueError:
            raise SystemExit("Invalid JSON or policy. No changes.") from None
        validate(config, invites())
    if args.action in ("apply", "stop"):
        data = json.dumps(
            payload(config), ensure_ascii=False, separators=(",", ":")
        ).encode()
        replace(FLAGS, args.expect, data)
        if Settings(FLAGS).read() != config:
            raise SystemExit("Readback differs. Check flags immediately.")
    result = payload(config)
    result.update(
        accountCount=len(result.pop("accounts")), revision=revision(read(FLAGS))
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
