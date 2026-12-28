"""Node-keyed playback is independent of completion order."""

from agent_core.contracts import Fault


class Replay:
    def __init__(self, fixtures):
        self.fixtures = dict(fixtures)

    async def take(self, node, attempt, fixture):
        try:
            return self.fixtures.pop((node, attempt, fixture))
        except KeyError:
            raise Fault("unexpected_replay", 422) from None

    def verify(self):
        if self.fixtures:
            raise Fault("unconsumed_replay", 422)
