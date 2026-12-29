"""Bounded model ↔ tool exchange, independent of food estimation and persistence."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..context import encode
from ..model import Call, ModelError
from ..tools import TOOLS, Session, specs

if TYPE_CHECKING:
    from ..infrastructure.photo_lookup import PhotoLookup
    from ..infrastructure.tool_session import ToolSession


class StopTools(Exception):
    """End this exchange with a clarification. Never retry a failed write."""


def photo_call(message, index, turn):
    """Some providers request photo review in the structured response instead."""
    try:
        body = json.loads(message.content or "")
    except ValueError:
        return message
    if not isinstance(body, dict) or body.get("action") != "keep":
        return message
    group = body.get("reviewPhotoGroup")
    if group is None and re.match(
        r"^(?:好的[，,。 ]*)?我(?:来|先|帮你|再)?(?:复查|回看|重新看|再看|查看|调取).{0,24}(?:图|照)[。！! ]*$",
        str(body.get("reply", "")),
    ):
        if len(index) != 1:
            raise StopTools("请点对应照片下的「引用原图追问」。")
        group = 1
    if type(group) is not int:
        return message
    call = Call(
        id=f"review_{turn}",
        function={"name": "review_photo", "arguments": encode({"group": group})},
    )
    return message.model_copy(update={"content": None, "tool_calls": [call]})


@dataclass
class ToolLoop:
    session: Session
    linked: bool
    stats: dict | None
    lookup: PhotoLookup | None
    gateway: ToolSession | None
    span: Callable[[str], AbstractContextManager]

    def count(self, field):
        if self.stats is not None:
            self.stats[field] = self.stats.get(field, 0) + 1

    def visible(self, ctx, enabled):
        tools = []
        if enabled:
            tools = self.gateway.visible() if self.gateway else specs(self.session.edit)
        if self.lookup and tools:
            ctx["可复查照片"] = self.lookup.index
            tools.append(self.lookup.spec)
        if self.gateway:
            names = {t["function"]["name"] for t in tools}
            self.stats.update(
                toolCount=len(names),
                visibleReads=int("get_records" in names),
                visibleProposal=int("propose_changes" in names),
                visibleReview=int("review_photo" in names),
            )
        return tools

    def check(self, calls, available, remaining):
        if (
            not available
            or len(calls) > remaining
            or len({c.id for c in calls}) != len(calls)
        ):
            if self.linked and (self.session.edit or self.gateway):
                self.count("toolRejections")
                raise StopTools
            raise ModelError("invalid tool round")
        proposals = sum(c.function.name == "propose_changes" for c in calls)
        mixed = bool(proposals and len(calls) > 1 and self.session.edit)
        if proposals and (mixed or self.session.attempted):
            if not self.linked:
                raise ModelError("proposal requires a separate round")
            if self.session.preview or proposals > 1:
                self.count("toolRejections")
                raise StopTools
            if not mixed:
                self.count("toolRetries")
        return mixed

    async def invoke(self, call, *, mixed, model, ctx):
        name = call.function.name
        if name == "propose_changes" and mixed:
            # A read in this same response cannot authorize its paired proposal.
            self.session.attempted = True
            if self.gateway:
                self.count("toolAttempts")
                self.count(name)
                return self.gateway.error("mixed_proposal")
            return encode(
                {
                    "error": "本轮只查询，未生成预览。根据本轮查到的行号，下一轮单独调用 propose_changes。若有歧义，仅追问缺失项。"
                }
            )
        if name == "review_photo" and self.lookup:
            self.count("review_photo")
            with self.span("tool.review_photo"):
                reviewed = await self.lookup.review(model, call.function.arguments)
            self.lookup = None
            if not reviewed:
                raise StopTools("未能复查这组照片，请重新选择原图或上传。")
            ctx["本次单独查图结果"] = reviewed
            return encode(reviewed)
        if name not in TOOLS:
            if self.gateway:
                return self.gateway.error("tool_unavailable")
            raise ModelError("unknown tool")
        with self.span("tool." + name):
            return (
                await self.gateway.execute(call)
                if self.gateway
                else self.session.execute(call)
            )

    async def complete(self, generate, model, policy, history, tools, ctx):
        remaining = policy.calls
        for i in range(policy.rounds + 1):
            available = (
                tools
                if i < policy.rounds
                and remaining
                and not (self.gateway and self.gateway.exhausted)
                else []
            )
            message = await generate("meal", history, available)
            if not message.tool_calls and self.lookup and available:
                message = photo_call(message, self.lookup.index, i)
            calls = message.tool_calls
            if not calls:
                return message
            mixed = self.check(calls, available, remaining)
            if self.gateway:
                remaining -= len(calls)
            history.append({"role": "assistant", **message.model_dump()})
            for call in calls:
                content = await self.invoke(call, mixed=mixed, model=model, ctx=ctx)
                if content.startswith('{"error":'):
                    self.count("toolRejections")
                history.append(
                    {"role": "tool", "tool_call_id": call.id, "content": content}
                )
            if not self.lookup:
                tools = [t for t in tools if t["function"]["name"] != "review_photo"]
        raise ModelError("tool limit")
