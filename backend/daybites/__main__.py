"""Run a standalone fixture on stdin. Network access requires an explicit flag."""

import argparse
import asyncio
import os
import sys

from pydantic import SecretStr, ValidationError

from .api import Case, Run
from .context import encode
from .harness import Harness
from .model import ModelError, Paratera, Replay


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send input to Paratera (billable). Reads only DAYBITES_PY_MODEL and DAYBITES_PY_KEY.",
    )
    args = parser.parse_args()
    data = sys.stdin.buffer.read()
    if args.live:
        case = Case.model_validate_json(data)
        if not os.getenv("DAYBITES_PY_MODEL") or not os.getenv("DAYBITES_PY_KEY"):
            parser.error("missing isolated model settings")
        model = Paratera(
            os.environ["DAYBITES_PY_MODEL"], SecretStr(os.environ["DAYBITES_PY_KEY"])
        )
    else:
        case = Run.model_validate_json(data)
        model = Replay(case.responses)
    result = await Harness(model).run(case.request, case.snapshot)
    if isinstance(model, Replay):
        model.check()
    print(encode(result))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except ValidationError:
        sys.exit("invalid input")
    except (ModelError, TimeoutError) as error:
        sys.exit(str(error) or "request timed out")
