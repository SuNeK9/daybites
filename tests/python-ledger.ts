// Exercise UI-generated commands against the same mutation code as the API.
import { execFileSync } from "node:child_process";
import type { Ledger, Mutation } from "../src/lib/journal";

export function applyMutation(state: Ledger, command: Mutation): Ledger {
  const python = process.env.DAYBITES_TEST_PYTHON ||
    (process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
  const result = execFileSync(python, ["-X", "utf8", "-c", `
import json, sys
from fastapi import HTTPException
from daybites.web.journal import empty, mutate
state, command = json.load(sys.stdin)
state = {**empty(), **state}
try:
    mutate(state, command)
    print(json.dumps({"state":state}))
except HTTPException as exc:
    print(json.dumps({"error":exc.detail}))
`], { cwd: "backend", input: JSON.stringify([state,command]), encoding: "utf8" });
  const value = JSON.parse(result);
  if (value.error) throw new Error(value.error);
  return value.state;
}
