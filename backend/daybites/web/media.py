import base64
import json
from io import BytesIO

from fastapi import Response
from PIL import Image, ImageOps

from ..context import encode
from ..infrastructure.contributions import (
    clean_words,
    safe_note,
    sensitive,
    stage,
    sync,
)
from ..lab import digest
from .journal import require


async def images(form, field="photo", maximum=3):
    files = form.getlist(field)
    require(len(files) <= maximum, "图片数量过多", 413)
    output = []
    for file in files:
        require(getattr(file, "content_type", None) == "image/jpeg")
        data = await file.read(1500001)
        require(len(data) <= 1500000, "图片过大", 413)
        try:
            with Image.open(BytesIO(data), formats=["JPEG"]) as source:
                require(
                    max(source.size) <= 4096
                    and source.width * source.height <= 12000000
                )
                im = ImageOps.exif_transpose(source).convert("RGB")
                im.thumbnail((1920, 1920))
                im.info.clear()
                buffer = BytesIO()
                im.save(buffer, "JPEG", quality=85)
                clean = buffer.getvalue()
                require(len(clean) <= 1500000, "请压缩图片", 413)
                output.append(
                    {
                        "width": im.width,
                        "height": im.height,
                        "data": base64.b64encode(clean).decode(),
                    }
                )
        except (OSError, Image.DecompressionBombError):
            require(False, "图片无法读取")
    return output


def jpeg(data):
    require(data, "图片不存在", 404)
    return Response(
        data,
        media_type="image/jpeg",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )


def collection(db, params):
    rows = []
    counts = dict.fromkeys(["pending", "approved", "flagged", "excluded"], 0)
    contributors = set()
    imagecount = foodcount = 0
    target = params.get("id")
    cache = {}
    for r in db.execute(
        """SELECT c.*,r.state,r.version FROM contributions c JOIN accounts a ON c.owner=a.owner AND c.epoch=a.epoch
    LEFT JOIN reviews r ON c.id=r.id WHERE (? IS NULL OR c.id=?) ORDER BY c.rowid DESC""",
        (target, target),
    ):
        owner = r["owner"]
        if owner not in cache:
            cache[owner] = {
                e["id"]: e
                for e in json.loads(
                    db.execute(
                        "SELECT data FROM profiles WHERE owner=?", (owner,)
                    ).fetchone()[0]
                )["entries"]
            }
        o = json.loads(r["payload"])
        items = [
            {
                k: cache[owner][i][k]
                for k in (
                    "name",
                    "amount",
                    "unit",
                    "meal",
                    "nutrition",
                    "source",
                    "note",
                    "explicitAmount",
                )
            }
            for i in o["ids"]
            if i in cache[owner]
        ]
        for item in items:
            item["note"] = safe_note(item, o["corrected"])
        if not items:
            continue
        version = digest(r["payload"] + encode(items))
        state = r["state"] if r["version"] == version else "pending"
        if target:
            require(params["version"] == version, "样本已变动", 409)
            if params.get("op") == "review":
                require(
                    params["previous"] == state and params["state"] in counts,
                    "复核状态已变化",
                    409,
                )
                db.execute(
                    "INSERT OR REPLACE INTO reviews VALUES(?,?,?)",
                    (target, version, params["state"]),
                )
                return {"ok": True}
            index = int(params["index"])
            require(0 <= index < len(o["images"]))
            image = db.execute(
                "SELECT jpeg FROM sample_images WHERE owner=? AND batch=? AND position=? AND expires IS NULL",
                (owner, target, index),
            ).fetchone()
            return jpeg(image[0] if image else None)
        contributors.add(owner)
        counts[state] += 1
        images = [{k: v for k, v in img.items() if k != "data"} for img in o["images"]]
        imagecount += len(images)
        foodcount += len(items)
        kind = "images" if images else "text"
        day = cache[owner][o["ids"][0]]["day"]
        row = {
            **{
                k: o[k]
                for k in ("original", "manual", "model", "corrected", "corrections")
            },
            "id": r["id"],
            "day": day,
            "items": items,
            "images": images,
            "state": state,
            "version": version,
            "schema": 2 if o["original"] else 1,
            "kind": kind,
            "final": "、".join(i["name"] for i in items),
        }
        kinds = {"all", kind}
        if o["corrected"]:
            kinds.add("corrected")
        if {"before", "after"} <= {img["role"] for img in images}:
            kinds.add("pair")
        if (
            params.get("day") in (None, "", day)
            and params.get("kind", "all") in kinds
            and params.get("state", "all") in ("all", state)
            and params.get("q", "").casefold() in encode(row).casefold()
        ):
            rows.append(row)
    require(not target, "样本已更新或撤回", 409)
    page = int(params.get("page", 1))
    require(page >= 1)
    return {
        "rows": rows[(page - 1) * 16 : page * 16],
        "total": sum(counts.values()),
        "imageCount": imagecount,
        "foodCount": foodcount,
        "counts": counts,
        "grants": db.execute(
            "SELECT count(*) FROM accounts WHERE epoch IS NOT NULL"
        ).fetchone()[0],
        "contributors": len(contributors),
        "matching": len(rows),
        "page": page,
        "pages": max(1, (len(rows) + 15) // 16),
    }


__all__ = [
    "clean_words",
    "collection",
    "images",
    "jpeg",
    "safe_note",
    "sensitive",
    "stage",
    "sync",
]
