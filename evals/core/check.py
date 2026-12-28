"""Run from a remote development workspace. Copy only the public reference surface."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ["agent_core", "reference_app", "runtime_adapters", "tests/core"]


def main():
    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder)
        runtime = scratch / "backend"
        for name in SOURCES:
            shutil.copytree(
                ROOT / "backend" / name,
                runtime / name,
                ignore=shutil.ignore_patterns("*.pyc", "__pycache__", ".pytest_cache"),
            )
        # Subprocesses (including restart tests) get no live deployment settings.
        import os

        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "TMPDIR",
                "HOME",
                "LANG",
                "USERPROFILE",
                "COMSPEC",
            }
        }
        env.update(
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONUTF8="1", PYTHONPATH=str(runtime)
        )
        (runtime / "sitecustomize.py").write_text(
            "import sys\ndef isolate(event, args):\n"
            "    if event == 'socket.connect' and isinstance(args[1],tuple) and args[1][0] in ('127.0.0.1','::1'):\n"
            "        return  # Windows asyncio creates a loopback socketpair.\n"
            "    if event in ('socket.connect','socket.getaddrinfo'):\n"
            "        raise PermissionError('network disabled in reference suite')\n"
            "sys.addaudithook(isolate)\n",
            encoding="utf-8",
        )

        def run(*args):
            subprocess.run(
                [sys.executable, "-B", *args], cwd=runtime, env=env, check=True
            )

        run(
            "-c",
            "import sitecustomize, importlib.util;assert not importlib.util.find_spec('daybites')",
        )
        run("-m", "reference_app.export")
        schema = "contracts/runtime-v1.json"
        assert json.loads((ROOT / schema).read_bytes()) == json.loads(
            (scratch / schema).read_bytes()
        )
        run("-m", "pytest", "-q", "tests/core", "--tb=short")
        print(
            "Isolated runtime, schema SHA256",
            hashlib.sha256((scratch / schema).read_bytes()).hexdigest(),
        )


if __name__ == "__main__":
    main()
