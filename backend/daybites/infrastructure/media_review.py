"""One scoped, expiring media tool shared by the UI and agent. Text exits the tool."""

import json

from pydantic import Field, StrictInt

from agent_core.contracts import Contract, Fault
from agent_core.execution import Tool, Tools

from ..agent.evidence import review_prompt
from ..infrastructure.photo_lookup import PhotoLookup, read_images, review_group


class Selection(Contract):
    group: StrictInt = Field(ge=1)


class Observation(Contract):
    notes: str = Field(min_length=1, max_length=2000)


class MediaReview(PhotoLookup):
    def __init__(self, execution, groups, question):
        self.execution = execution
        scope = execution.scope
        super().__init__(
            scope.store,
            scope.token,
            scope.actor.owner,
            execution.task.conversation,
            groups,
            question,
        )
        self.used = False

    def validate(self, db, key, required):
        scope = self.execution.scope
        if not self.execution.media_allowed():
            raise Fault("media_disabled", 403)
        scope.user(db)
        order = [
            r[0]
            for r in db.execute(
                "SELECT position FROM media WHERE owner=? AND day=? AND id=? AND expires>unixepoch() ORDER BY position",
                (self.owner, self.day, key),
            )
        ]
        live = db.execute(
            "SELECT 1 FROM chat WHERE owner=? AND day=? AND id=? AND expires>unixepoch()",
            (self.owner, self.day, key),
        ).fetchone()
        if not live or order != list(range(required)) or required not in (1, 2, 3):
            raise Fault("photo_expired", 404)

    async def run(self, model, arguments):
        ex = self.execution

        async def read(actor, selection):
            if selection.group > len(self.groups) or self.used:
                raise Fault("photo_expired", 404)
            self.used = True
            key, info = self.groups[selection.group - 1]
            with self.store.connection() as db:
                self.validate(db, key, info["张数"])
                photos = read_images(db, actor.owner, self.day, key)
            if len(photos) != info["张数"]:
                raise Fault("photo_expired", 404)
            ex.media_guard = lambda db: self.validate(db, key, len(photos))
            ex.context_stats.update(imageGroups=1, reviewImages=len(photos))
            try:
                reviewed = await review_group(
                    model, photos, {"原图说明": review_prompt(info)}, self.question
                )
            finally:
                ex.media_guard = None
            return Observation(notes=reviewed["观察"])

        registry = Tools(
            {
                "review_photo": Tool(
                    Selection, Observation, read, "photo", seconds=19, effect="metered"
                )
            },
            frozenset({"review_photo"}),
            readonly=True,
        )
        result = await registry.invoke(
            ex.scope.actor, "review_photo", arguments, ex.budget
        )
        return {**self.groups[arguments["group"] - 1][1], "观察": result["notes"]}

    async def review(self, model, arguments):
        try:
            return await self.run(model, json.loads(arguments))
        except ValueError:
            return None
        except Fault as e:
            if e.code in ("invalid_arguments", "photo_expired"):
                return None
            raise

    async def explicit(self, model, key):
        index = next(
            (i for i, (tid, _) in enumerate(self.groups, 1) if key == tid), None
        )
        if index is None:
            raise Fault("photo_expired", 404)
        return await self.run(model, {"group": index})
