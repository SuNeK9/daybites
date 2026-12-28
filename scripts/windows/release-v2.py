"""Manual, single-writer deployment for the existing Windows host and tasks.

The caller prepares and tests a remote stage first. This command never creates
scheduled tasks, copies a production database into a build or restores stale data.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import httpx

ROOT = Path(r"C:\DayBites")
STAGE = ROOT / "v2-stage"
API = ROOT / "py-cut"
WEB = ROOT / "web-py6"
PACKAGES = ("agent_core", "runtime_adapters", "daybites")
FILES = ("package.json", "pnpm-lock.yaml", "tsconfig.json", "next.config.ts")
FLAGS = ROOT / "config/runtime-v2.json"


def ensure(ok, why):
    if not ok:
        raise RuntimeError(why)


def ps(command):
    return (
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$ErrorActionPreference='Stop'; " + command,
            ],
            capture_output=True,
            check=True,
        )
        .stdout.decode("utf-8", "replace")
        .strip()
    )


def build_id(web):
    return (web / ".next/BUILD_ID").read_text().strip()


def check_routes(web):
    data = json.loads((web / ".next/routes-manifest.json").read_text(encoding="utf8"))
    targets = [
        row["destination"]
        for row in data["rewrites"]["afterFiles"]
        if row["source"] == "/api/:path*"
    ]
    ensure(targets == ["http://127.0.0.1:8199/api/:path*"], "not a production build")
    ensure(
        (web / "node_modules").resolve(strict=True)
        == (ROOT / "release/node_modules").resolve(strict=True),
        "dependency link",
    )


def source_files(api, web, packages):
    for folder in [*(api / p for p in packages), web / "src", web / "public"]:
        for item in sorted(folder.rglob("*")):
            if (
                item.is_file()
                and "__pycache__" not in item.parts
                and item.name != ".DS_Store"
            ):
                if folder.parent == api and item.suffix not in (".py", ".json"):
                    continue
                ensure(
                    not item.is_symlink() and not item.name.endswith(" 2.py"),
                    "unexpected source file",
                )
                yield item.relative_to(folder.parent).as_posix(), item
    for name in FILES:
        yield name, web / name


def digest(api, web, packages=PACKAGES):
    h = hashlib.sha256()
    for name, file in source_files(api, web, packages):
        h.update(name.encode() + b"\0")
        h.update(hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).digest())
    return h.hexdigest()


def release_path(name):
    ensure(bool(re.fullmatch(r"[a-z][a-z0-9_-]{2,53}", name)), "invalid release id")
    folder = ROOT / "releases" / name
    ensure(folder.resolve() == folder, "unexpected deployment link")
    return folder


def baseline(base):
    if not base:
        ensure(
            not (API / "agent_core").exists()
            and not (API / "runtime_adapters").exists(),
            "V2 already installed",
        )
        return digest(ROOT / "v2-baseline/backend", ROOT / "v2-baseline", ("daybites",))
    previous = json.loads(
        (release_path(base) / "manifest.json").read_text(encoding="utf8")
    )
    ensure(build_id(WEB) == previous["build"], "base build mismatch")
    ensure(digest(API, WEB) == previous["source"], "base source drift")
    # An in-place application patch must leave the runtime and storage adapters alone.
    ensure(
        digest(API, WEB, PACKAGES[:-1])
        == digest(STAGE / "backend", WEB, PACKAGES[:-1]),
        "runtime change requires separate migration review",
    )
    return previous["source"]


def prepare(release, base=None):
    previous = baseline(base)
    web = release / "web"
    api = release / "api"
    release.mkdir(parents=True)
    web.mkdir()
    api.mkdir()
    for name, file in source_files(STAGE / "backend", STAGE, PACKAGES):
        target = (api if name.split("/")[0] in PACKAGES else web) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
    for name in ("operate.py", "probe.py", "requirements.txt"):
        ensure(
            (STAGE / "backend" / name).read_bytes().replace(b"\r\n", b"\n")
            == (API / name).read_bytes().replace(b"\r\n", b"\n"),
            "unexpected entry point or dependency change",
        )
    subprocess.run(
        [
            "cmd.exe",
            "/d",
            "/c",
            "mklink",
            "/J",
            "node_modules",
            str(ROOT / "release/node_modules"),
        ],
        cwd=web,
        check=True,
        capture_output=True,
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("DAYBITES_", "LAB_", "NEXT_PUBLIC_"))
    }
    env.update(NEXT_TELEMETRY_DISABLED="1", DAYBITES_API_PORT="8199", DAYBITES_CHAT="1")
    with (release / "build.log").open("w") as log:
        subprocess.run(
            ["node.exe", "node_modules/next/dist/bin/next", "build", "--webpack"],
            cwd=web,
            env=env,
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=300,
        )
    check_routes(web)
    # Users with an older page open may still request a lazy-loaded hashed chunk.
    old = WEB / ".next/static"
    for file in old.rglob("*"):
        if file.is_file():
            target = web / ".next/static" / file.relative_to(old)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
    candidate = digest(api, web)
    ensure(candidate == digest(STAGE / "backend", STAGE), "staging inputs changed")
    ensure(
        digest(API, WEB, PACKAGES if base else ("daybites",)) == previous,
        "baseline drift",
    )
    manifest = {
        "base": base,
        "build": build_id(web),
        "source": candidate,
        "previous": previous,
        "previousBuild": build_id(WEB),
    }
    (release / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    print(json.dumps(manifest), flush=True)


def service_up(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def wait_ports(up):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        if all(service_up(port) == up for port in (3179, 8199)):
            return
        time.sleep(0.3)
    raise TimeoutError("waiting for service ports")


def check():
    with httpx.Client(
        base_url="http://127.0.0.1:3179", timeout=15, trust_env=False
    ) as client:
        health = client.get("http://127.0.0.1:8199/health").raise_for_status().json()
        ensure(
            health.get("mode") == "local-python" and health.get("model"), "API startup"
        )
        ensure(client.get("/").status_code == 200, "web startup")
        ensure(client.get("/api/session").json() == {"account": None}, "session probe")
        ensure(client.get("/api/ledger").status_code == 401, "unauthenticated access")
        ensure(
            client.get(
                "/api/ledger", headers={"user-agent": "DayBitesAndroid/1.0.0-beta3"}
            ).status_code
            == 426,
            "old client gate",
        )
    subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "probe.py", "..", "live"],
        cwd=API,
        capture_output=True,
        timeout=100,
        check=True,
    )
    print(
        "Web, API, session, version and authenticated read-only checks passed",
        flush=True,
    )


def refuse_busy():
    # Observe only loopback requests for this service. A transient keepalive
    # may outlive a request. Wait for a quiet interval before stopping the app.
    cmd = """
$until = (Get-Date).AddSeconds(70)
$quiet = 0
while ((Get-Date) -lt $until) {
  $links = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpConnections()
  $busy = $links | Where-Object { $_.LocalEndPoint.Port -eq 8199 -and $_.State -eq 'Established' }
  if ($busy) { $quiet = 0 } else { $quiet++ }
  if ($quiet -ge 5) { Write-Output 'idle'; exit 0 }
  Start-Sleep -Milliseconds 700
}
Write-Output 'busy'
"""
    ensure(ps(cmd) == "idle", "in-flight requests")


def check_detached_runs(database):
    # An accepted 202 can outlive its HTTP connection. Reads and older installs
    # are safe, but removing V2 while its worker or outbox is live is not.
    uri = database.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_runs'"
        ).fetchone():
            return
        ensure(
            not db.execute(
                "SELECT 1 FROM agent_runs WHERE expires > unixepoch() "
                "AND json_extract(payload,'$.end') IS NULL LIMIT 1"
            ).fetchone(),
            "V2 has an unfinished run, check runtime counters",
        )
        ensure(
            not db.execute("SELECT 1 FROM agent_outbox LIMIT 1").fetchone(),
            "V2 has pending sample projections",
        )


def halt():
    ps(
        "Stop-ScheduledTask -TaskName 'DayBites-App';Stop-ScheduledTask -TaskName 'DayBites-API'"
    )
    wait_ports(False)


def resume():
    ps(
        "Start-ScheduledTask -TaskName 'DayBites-API';Start-ScheduledTask -TaskName 'DayBites-App'"
    )
    wait_ports(True)
    check()


def preconditions(release, rollback):
    manifest = json.loads((release / "manifest.json").read_text(encoding="utf8"))
    patch = bool(manifest.get("base"))
    new, old = release / "web", release / "previous"
    api = release / "api"
    current, candidate = (
        (manifest["build"], manifest["previousBuild"])
        if rollback
        else (manifest["previousBuild"], manifest["build"])
    )
    check_routes(WEB)
    check_routes(old / "web" if rollback else new)
    ensure(build_id(WEB) == current, "current build changed")
    ensure(
        build_id(old / "web" if rollback else new) == candidate, "target build changed"
    )
    ensure(
        digest(*((API, WEB) if rollback else (api, new))) == manifest["source"],
        "candidate drift",
    )
    before_api, before_web = (old / "api", old / "web") if rollback else (API, WEB)
    ensure(
        digest(before_api, before_web, PACKAGES if patch else ("daybites",))
        == manifest["previous"],
        "previous source drift",
    )
    if not rollback:
        ensure(
            digest(STAGE / "backend", STAGE) == manifest["source"],
            "stage changed after build",
        )
        ensure(
            not old.exists()
            and (patch or not any((API / p).exists() for p in PACKAGES[:-1])),
            "unexpected layout",
        )
    if patch:
        base = json.loads(
            (release_path(manifest["base"]) / "manifest.json").read_text(
                encoding="utf8"
            )
        )
        ensure(
            base["source"] == manifest["previous"]
            and base["build"] == manifest["previousBuild"],
            "base release mismatch",
        )
        ensure(FLAGS.is_file(), "missing V2 settings")
    elif FLAGS.exists():
        cfg = json.loads(FLAGS.read_text(encoding="utf-8-sig"))
        ensure(
            cfg.get("runtime_assignment") == "v1"
            and cfg.get("v2_commit_enabled") is False
            and cfg.get("v2_media_review") is False,
            "disable new assignments, commits and media review first",
        )
    p = ps("""$tasks = Get-ScheduledTask -TaskName 'DayBites-App','DayBites-API'
foreach ($task in $tasks) { $p=$task.Actions[0]; Write-Output ($task.TaskName+'|'+$task.State+'|'+$p.WorkingDirectory) }""")
    ensure(
        set(p.splitlines())
        == {"DayBites-App|Running|" + str(WEB), "DayBites-API|Running|" + str(API)},
        "unexpected task or path",
    )
    revision = (
        hashlib.sha256(FLAGS.read_bytes()).hexdigest() if FLAGS.is_file() else None
    )
    return candidate, patch, revision


def moves(release, patch=False):
    old = release / "previous"
    return [
        (WEB, old / "web"),
        *((API / p, old / "api" / p) for p in (PACKAGES if patch else ("daybites",))),
        *((release / "api" / package, API / package) for package in PACKAGES),
        (release / "web", WEB),
    ]


def swap(release, *, rollback=False):
    candidate, patch, revision = preconditions(release, rollback)
    changes = moves(release, patch)
    if rollback:
        changes = [(dest, src) for src, dest in reversed(changes)]
    snapshot = (
        release.name
        + ("-back-" if rollback else "-cut-")
        + time.strftime("%Y%m%d-%H%M%S")
    )
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            str(Path(__file__).with_name("backup-v2.py")),
            snapshot,
        ],
        check=True,
    )
    if not rollback:
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                str(STAGE / "evals/daybites/rehearse.py"),
                str(ROOT / "maintenance" / snapshot),
                str(API if patch else ROOT / "v2-baseline/backend"),
                *(["--patch"] if patch else []),
            ],
            check=True,
        )
    refuse_busy()
    ensure(
        preconditions(release, rollback) == (candidate, patch, revision),
        "deployment inputs changed",
    )
    check_detached_runs(ROOT / "data/py-live/journal.sqlite3")
    if not rollback:
        (release / "previous/api").mkdir(parents=True)
    moved = []
    try:
        halt()
        check_detached_runs(ROOT / "data/py-live/journal.sqlite3")
        for src, dest in changes:
            ensure(not dest.exists(), "destination exists")
            src.rename(dest)
            moved.append((dest, src))
        ensure(build_id(WEB) == candidate, "build mismatch")
        resume()
    except BaseException:
        if moved:
            halt()
            for dest, src in reversed(moved):
                dest.rename(src)
        resume()
        raise
    print("active build", build_id(WEB), flush=True)


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "check", "activate", "rollback"])
    parser.add_argument("release")
    parser.add_argument(
        "--base", help="current V2 release for a compatible application patch"
    )
    args = parser.parse_args()
    ensure(
        os.name == "nt" and Path.cwd() == ROOT and ROOT.resolve() == ROOT,
        "run from the service root on Windows",
    )
    release = release_path(args.release)
    ensure(
        args.base is None or args.action == "prepare", "--base is only used to prepare"
    )
    if args.action == "prepare":
        prepare(release, args.base)
    elif args.action == "check":
        check()
    else:
        swap(release, rollback=args.action == "rollback")


if __name__ == "__main__":
    run()
