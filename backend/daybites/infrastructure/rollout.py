"""Read the last atomically published configuration. Invalid input fails closed."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError, field_validator

from agent_core.contracts import Fault

MODULES = ("continuity", "portions", "evidence", "nutrition", "routing")
KINDS = ("query", "meal", "save", "edit")


def switches(policy: str):
    if policy == "parity":
        return frozenset()
    features = policy.split(".")
    if (
        features[0] != "v2"
        or len(features) < 2
        or any(f not in MODULES for f in features[1:])
        or len(features) != len(set(features))
        or ("routing" in features and not {"continuity", "evidence"} <= set(features))
    ):
        raise Fault("unsupported_policy")
    return frozenset(features[1:])


class Rollout(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    runtime_assignment: Literal["v1", "allowlist", "v2"] = "v1"
    accounts: frozenset[str] = frozenset()
    v2_enabled_kinds: frozenset[Literal["query", "meal", "save", "edit"]] = frozenset()
    v2_policy_version: str = "parity"
    v2_commit_enabled: StrictBool = False
    v2_media_review: StrictBool = False

    @field_validator("v2_policy_version")
    @classmethod
    def supported(cls, value):
        try:
            switches(value)
        except Fault as e:
            raise ValueError("unsupported policy version") from e
        return value

    def assigned(self, name):
        return self.runtime_assignment == "v2" or (
            self.runtime_assignment == "allowlist" and name in self.accounts
        )

    def permits(self, name, kind):
        return self.assigned(name) and kind in self.v2_enabled_kinds

    def capabilities(self, name):
        return {
            "protocol": 2,
            "kinds": sorted(self.v2_enabled_kinds) if self.assigned(name) else [],
            "features": sorted(switches(self.v2_policy_version))
            if self.assigned(name)
            else [],
            "commit": self.v2_commit_enabled,
            "review": self.v2_media_review,
        }


class Settings:
    def __init__(self, source):
        self.source = source

    def read(self):
        try:
            if isinstance(self.source, (str, Path)):
                return Rollout.model_validate_json(Path(self.source).read_bytes())
            return Rollout.model_validate(self.source)
        except (ValidationError, OSError, ValueError):
            return Rollout()
