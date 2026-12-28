"""Export a reviewable, deterministic JSON contract from the actual model definitions."""

import json
from pathlib import Path

from agent_core.contracts import Cancel, Confirm, Display, Input, View

if __name__ == "__main__":
    target = Path(__file__).resolve().parents[2] / "contracts" / "runtime-v1.json"
    target.parent.mkdir(exist_ok=True)
    payload = {
        m.__name__: m.model_json_schema(by_alias=True)
        for m in (Input, View, Display, Confirm, Cancel)
    }
    target.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
