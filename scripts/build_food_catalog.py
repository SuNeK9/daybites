"""Rebuild the bundled catalog from two official archives. No runtime download."""

import argparse
import csv
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path

from opencc import OpenCC

OUTPUT = (
    Path(__file__).resolve().parents[1] / "backend/daybites/infrastructure/foods.json"
)
# Download URLs and attribution are maintained in docs/NUTRITION.md.
FDC = "b80817294b8850530aaedf2e515c02593b1824f763a0ff356e5c2081643e6fd0"
TFDA = "9aeb0cdbefad3f82be9b4089f044c8d0bc087a6b7453ba96832d126ff6ea3aa1"
IDS = ["1008", "1005", "1003", "1004", "1093", "1079"]
LABELS = ["熱量", "總碳水化合物", "粗蛋白", "粗脂肪", "鈉", "膳食纖維"]
UNITS = ["kcal", "g", "g", "g", "mg", "g"]


def read_rows(archive, filename):
    [name] = [n for n in archive.namelist() if Path(n).name == filename]
    with archive.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, "utf-8-sig", newline=""))


def number(text):
    if not text.strip():
        return None
    value = float(text)
    if not math.isfinite(value) or not 0 <= value <= 100000:
        raise ValueError(f"Invalid amount: {text}")
    return int(value) if value.is_integer() else value


def values(data, keys):
    return [data.get(k) for k in keys]


def usda(archive):
    for row in read_rows(archive, "nutrient.csv"):
        if row["id"] in IDS and row["unit_name"].lower() != UNITS[IDS.index(row["id"])]:
            raise ValueError(row)
    nutrients = {}
    for row in read_rows(archive, "food_nutrient.csv"):
        if row["nutrient_id"] in IDS:
            entry = nutrients.setdefault(row["fdc_id"], {})
            entry[row["nutrient_id"]] = number(row["amount"])
    for row in read_rows(archive, "food.csv"):
        key = row["fdc_id"]
        data = values(nutrients.get(key, {}), IDS)
        if data[0] is not None:
            yield ["us:" + key, row["description"].strip(), "", "", None, *data]


def taiwan(archive):
    convert = OpenCC("t2s").convert
    foods, nutrients = {}, {}
    for row in read_rows(archive, "20_2.csv"):
        field = row["分析項"]
        if field not in LABELS:
            continue
        if row["含量單位"] != UNITS[LABELS.index(field)]:
            raise ValueError(row)
        key = row["整合編號"]
        if key not in foods:
            original = row["樣品名稱"].strip()
            name = convert(original.replace("甘藷", "甘薯"))
            other = " ".join([row["俗名"], row["樣品英文名稱"]]).strip()
            aliases = " ".join(dict.fromkeys([original, other, convert(other)])).strip()
            desc = row["內容物描述"]
            state = next((s for s in ("生", "熟") if "樣品狀態:" + s in desc), "")
            waste = number(row["廢棄率"])
            if waste is not None and waste > 100:
                raise ValueError(key)
            foods[key] = [f"tw:{key}", name, aliases, state, waste]
        nutrients.setdefault(key, {})[field] = number(row["每100克含量"])
    for key, record in foods.items():
        data = values(nutrients[key], LABELS)
        if data[0] is not None:
            yield [*record, *data]


def checked(path, digest):
    blob = path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError(
            f"Review version, units and attribution before updating {path.name}"
        )
    return zipfile.ZipFile(io.BytesIO(blob))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    with checked(args.directory / "fdc.zip", FDC) as fdc:
        english = list(usda(fdc))
    with checked(args.directory / "tfda.zip", TFDA) as tfda:
        chinese = list(taiwan(tfda))
    rows = sorted(chinese + english)
    if len({r[0] for r in rows}) != len(rows) or min(len(chinese), len(english)) < 1000:
        raise ValueError("Incomplete catalog")
    lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows]
    args.output.write_bytes(("[\n" + ",\n".join(lines) + "\n]\n").encode())
    print(f"TFDA {len(chinese)}, USDA {len(english)}, total {len(rows)}")
    print(hashlib.sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
