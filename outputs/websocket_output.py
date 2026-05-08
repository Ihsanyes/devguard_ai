from __future__ import annotations

from asyncio import Queue

from core.issues import Issue


class WebSocketOutput:
    """Future dashboard adapter. It already exposes a queue-shaped contract."""

    def __init__(self) -> None:
        self.queue: Queue[list[Issue]] = Queue()

    async def publish(self, issues: list[Issue]) -> None:
        await self.queue.put(issues)

