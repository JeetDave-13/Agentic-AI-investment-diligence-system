import asyncio
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field

from app.graph.events import ProgressEvent

_MAX_ANALYSES = 256
_MAX_EVENTS_PER_ANALYSIS = 100
_MAX_SUBSCRIBER_QUEUE = 100
_EVENT_TTL_SECONDS = 3600


@dataclass
class _Channel:
    history: deque[ProgressEvent] = field(
        default_factory=lambda: deque(maxlen=_MAX_EVENTS_PER_ANALYSIS)
    )
    subscribers: set[asyncio.Queue[ProgressEvent | None]] = field(default_factory=set)
    updated_at: float = field(default_factory=time.monotonic)
    terminal: bool = False


@dataclass
class EventSubscription:
    history: list[ProgressEvent]
    queue: asyncio.Queue[ProgressEvent | None]
    terminal: bool


class EventBroker:
    """Bounded, process-local event replay and fan-out for active analyses."""

    def __init__(self) -> None:
        self._channels: OrderedDict[str, _Channel] = OrderedDict()
        self._lock = asyncio.Lock()

    def _prune(self, now: float) -> None:
        expired = [
            analysis_id
            for analysis_id, channel in self._channels.items()
            if not channel.subscribers
            and now - channel.updated_at > _EVENT_TTL_SECONDS
        ]
        for analysis_id in expired:
            del self._channels[analysis_id]

    def _new_channel(self) -> _Channel:
        while len(self._channels) >= _MAX_ANALYSES:
            oldest_id, oldest = next(iter(self._channels.items()))
            self._channels.pop(oldest_id)
            for queue in oldest.subscribers:
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
        return _Channel()

    async def publish(self, event: ProgressEvent) -> None:
        async with self._lock:
            now = time.monotonic()
            self._prune(now)
            channel = self._channels.get(event.analysis_id)
            if channel is None:
                channel = self._new_channel()
                self._channels[event.analysis_id] = channel
            self._channels.move_to_end(event.analysis_id)
            channel.updated_at = now
            channel.history.append(event)
            if event.event in {"done", "analysis_failed"}:
                channel.terminal = True

            for queue in tuple(channel.subscribers):
                if queue.full():
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait(None)
                    channel.subscribers.discard(queue)
                else:
                    queue.put_nowait(event)

    async def subscribe(
        self,
        analysis_id: str,
        after_sequence: int = 0,
    ) -> EventSubscription:
        async with self._lock:
            self._prune(time.monotonic())
            channel = self._channels.get(analysis_id)
            if channel is None:
                channel = self._new_channel()
                self._channels[analysis_id] = channel
            self._channels.move_to_end(analysis_id)
            channel.updated_at = time.monotonic()
            history = [
                event for event in channel.history if event.sequence > after_sequence
            ]
            queue: asyncio.Queue[ProgressEvent | None] = asyncio.Queue(
                maxsize=_MAX_SUBSCRIBER_QUEUE
            )
            terminal = channel.terminal
            if not terminal:
                channel.subscribers.add(queue)
            return EventSubscription(history, queue, terminal)

    async def unsubscribe(
        self,
        analysis_id: str,
        subscription: EventSubscription,
    ) -> None:
        async with self._lock:
            channel = self._channels.get(analysis_id)
            if channel is not None:
                channel.subscribers.discard(subscription.queue)
                channel.updated_at = time.monotonic()

    async def has_history(self, analysis_id: str) -> bool:
        async with self._lock:
            channel = self._channels.get(analysis_id)
            return channel is not None and bool(channel.history)

    async def clear(self, analysis_id: str) -> None:
        async with self._lock:
            channel = self._channels.pop(analysis_id, None)
            if channel is None:
                return
            for queue in channel.subscribers:
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)


event_broker = EventBroker()
