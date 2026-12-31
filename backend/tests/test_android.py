"""Self-hosted builds use the same site for the native client and the web helper."""

import runpy
from pathlib import Path

import pytest

configure = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "android/configure.py")
)["configure"]


@pytest.mark.parametrize(
    "host", ["food.example.org", "food.example.org:8443", "10.0.0.2"]
)
def test_build_pins_both_origins(tmp_path, host):
    (tmp_path / "gen").mkdir()
    configure(f"https://{host}/", tmp_path)
    native = (tmp_path / "gen/Site.java").read_text(encoding="utf8")
    script = (tmp_path / "assets/companion.js").read_text(encoding="utf8")
    assert f'AUTHORITY = "{host}"' in native
    assert f'location.origin !== "https://{host}"' in script


@pytest.mark.parametrize(
    "value",
    [
        "",
        "http://food.example.org",
        "https://user@food.example.org",
        "https://food.example.org/path",
        "https://food.example.org:99999",
        "https://food.example.org?key=foo",
        "https://food.example.org#fragment",
        "https://food.example.org\n",
        "https://example..org",
        'https://example.org" + "oops',
    ],
)
def test_invalid_origin_fails_before_writing(tmp_path, value):
    with pytest.raises(ValueError):
        configure(value, tmp_path)
    assert not list(tmp_path.iterdir())
