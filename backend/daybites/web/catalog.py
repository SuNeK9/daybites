"""A private, read-only calculator. Queries do not enter chat, quota or logs."""

from fastapi import Request

from ..domain.catalog import Portion
from ..infrastructure.catalog import catalog
from ..schema import Input, Name
from .journal import require
from .storage import identity


class Search(Input):
    query: Name


class Compute(Input):
    portion: Portion


def register(app, store, token):
    @app.post("/api/food-catalog")
    def lookup(req: Request, body: Search | Compute):
        with store.connection() as db:
            identity(db, token(req))
        library = catalog()
        if isinstance(body, Search):
            match = library.match(body.query)
            return {
                "items": [ref.public() for ref in library.search(body.query)],
                "match": match.code if match else None,
            }
        require(body.portion.code in library.items, "未找到参考条目", 422)
        try:
            food = body.portion.food(library.items)
        except ValueError:
            require(False, "请核对可食重量、配料和营养上限。成品不重复加调料。", 422)
        return {"food": food, "item": library.items[body.portion.code].public()}
