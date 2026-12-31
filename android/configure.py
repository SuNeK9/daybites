"""Bind the Android client and its WebView companion to one HTTPS origin."""

import os
import re
import sys
from ipaddress import IPv4Address
from pathlib import Path

LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def authority(origin: str) -> str:
    match = re.fullmatch(
        r"https://([a-z0-9.-]{1,253})(?::([1-9][0-9]{0,4}))?/?", origin
    )
    if not match:
        raise ValueError("Expected https://host with an optional port and no path")
    hostname, port = match.groups()
    if not all(LABEL.fullmatch(part) for part in hostname.split(".")):
        raise ValueError("Invalid hostname")
    if hostname.rsplit(".", 1)[-1].isdigit():
        IPv4Address(hostname)
    if port and int(port) > 65535:
        raise ValueError("Invalid HTTPS port")
    return hostname if not port or port == "443" else f"{hostname}:{port}"


def configure(origin: str, target: Path) -> None:
    host = authority(origin)
    script = (Path(__file__).parent / "assets/companion.js").read_text(encoding="utf8")
    marker = "__DAYBITES_ORIGIN__"
    if script.count(marker) != 1:
        raise ValueError("Missing companion origin guard")
    (target / "assets").mkdir()
    (target / "assets/companion.js").write_text(
        script.replace(marker, "https://" + host), encoding="utf8"
    )
    (target / "gen/Site.java").write_text(
        "package org.dpdns.rzhou.daybites;\n"
        f'final class Site {{ static final String AUTHORITY = "{host}"; }}\n',
        encoding="utf8",
    )


if __name__ == "__main__":
    try:
        configure(os.environ["DAYBITES_PUBLIC_ORIGIN"], Path(sys.argv[1]))
    except (KeyError, ValueError):
        raise SystemExit(
            "Set DAYBITES_PUBLIC_ORIGIN to a valid HTTPS origin, e.g. https://food.example.org"
        ) from None
