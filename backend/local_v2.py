"""Local V2 entry point using the sandbox database and explicit feature flags."""
from pathlib import Path

from daybites.web.app import create_app


def create_local_app():
    return create_app(runtime_config=Path(__file__).parent / "examples" / "local-v2.json")
