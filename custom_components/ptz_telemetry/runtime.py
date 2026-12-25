"""A single device's bounded observations and connection lifecycle."""
from __future__ import annotations

import asyncio
from collections import deque
from contextlib import suppress
from datetime import datetime, timezone
from homeassistant.core import ServiceCall
from .monitor import Confirmation, Position, confirm_destination
from .reader import ReolinkPositionReader


def not_ready(reason: str = "not_ready") -> dict:
    return {"confirmed": False, "reason": reason, "pan": None, "tilt": None,
            "measured_at": None, "samples": 0, "settled_since": None}


class PTZRuntime:
    def __init__(self, reader: ReolinkPositionReader, initial: Position):
        self.reader = reader
        self.position = initial
        self.status = "ready"
        self.sensor = None
        self.generation = 0
        self.stable_intervals = deque(maxlen=64)
        self.requested_destination = ""
        self.connected = True
        self.closed = False
        self._tasks: set[asyncio.Task] = set()

    def _write(self) -> None:
        if self.sensor is not None:
            self.sensor.async_write_ha_state()

    def update(self, position: Position) -> None:
        if not self.closed:
            self.position = position
            self._write()

    async def check_ready(self) -> dict:
        """One fresh position query, never a movement or an arrival claim."""
        if self.closed:
            return {"ready": False, "reason": "not_ready", "measured_at": None}
        task = asyncio.current_task()
        self._tasks.add(task)
        started = datetime.now(timezone.utc)
        try:
            position = await asyncio.wait_for(self.reader.async_read(), timeout=3)
            if self.closed or not started <= position.measured_at <= datetime.now(timezone.utc):
                if not self.closed:
                    self.connected = False
                    self.status = "stale"
                    self._write()
                return {"ready": False, "reason": "stale", "measured_at": None}
            recovering = not self.connected
            self.connected = True
            if recovering:
                self.status = "ready"
            self.update(position)
            return {"ready": True, "reason": "ready", "measured_at": position.measured_at.isoformat()}
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if not self.closed:
                self.connected = False
                self.status = "timeout" if isinstance(error, TimeoutError) else "unavailable"
                self._write()
            return {"ready": False, "reason": self.status, "measured_at": None}
        finally:
            self._tasks.discard(task)

    async def confirm(self, call: ServiceCall) -> dict:
        if self.closed:
            return not_ready()
        task = asyncio.current_task()
        self._tasks.add(task)
        self.generation += 1
        generation = self.generation
        self.status = "observing"
        self.requested_destination = call.data["destination"]
        self._write()
        try:
            result: Confirmation = await confirm_destination(
                self.reader.async_read,
                pan=call.data["pan"], tilt=call.data["tilt"],
                tolerance=call.data["tolerance"], interval=call.data["interval"],
                timeout=call.data["timeout"],
                current=lambda: not self.closed and self.generation == generation,
                on_read=self.update,
            )
        except asyncio.CancelledError:
            if self.generation == generation and not self.closed:
                self.status = "cancelled"
                self._write()
            raise
        finally:
            self._tasks.discard(task)
        if self.generation == generation and not self.closed:
            self.status = "confirmed" if result.confirmed else result.reason
            self.connected = (result.position is not None
                and result.reason not in ("unavailable", "stale")
                and 0 <= (datetime.now(timezone.utc) - result.position.measured_at).total_seconds() < 3)
            if (result.confirmed and call.data["destination"]
                    and (result.position.measured_at - result.settled_since).total_seconds() <= 3):
                self.stable_intervals.append({
                    "destination": call.data["destination"],
                    "start": result.settled_since.isoformat(),
                    "end": result.position.measured_at.isoformat(),
                    "pan": result.position.pan, "tilt": result.position.tilt,
                })
            self._write()
        return {"confirmed": result.confirmed and not self.closed,
            "reason": result.reason if not self.closed else "not_ready",
            "pan": result.position.pan if result.position else None,
            "tilt": result.position.tilt if result.position else None,
            "measured_at": result.position.measured_at.isoformat() if result.position else None,
            "samples": result.samples,
            "settled_since": result.settled_since.isoformat() if result.settled_since else None}

    async def async_close(self) -> None:
        self.closed = True
        self.connected = False
        self.generation += 1
        pending = [task for task in self._tasks if task is not asyncio.current_task()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        with suppress(Exception):
            await self.reader.async_close()
