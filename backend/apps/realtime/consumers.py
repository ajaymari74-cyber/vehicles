"""Django Channels WebSocket consumer with groups, part subscriptions, and 25s heartbeat."""
import asyncio
from contextlib import suppress

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.utils import timezone


class UpdatesConsumer(AsyncJsonWebsocketConsumer):
    HEARTBEAT_SECONDS = 25

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.joined_groups: set[str] = set()
        self._heartbeat_task: asyncio.Task | None = None

    async def connect(self) -> None:
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4001)
            return

        await self.accept()

        base_groups = [f"user_{user.id}", "catalog"]
        if getattr(user, "role", None) in ("shopkeeper", "staff") or user.is_superuser:
            base_groups.append("shop_admin")

        for grp in base_groups:
            await self.channel_layer.group_add(grp, self.channel_name)
            self.joined_groups.add(grp)

        await self.send_json(
            {
                "type": "connection.ready",
                "data": {"user_id": user.id, "role": user.role},
                "ts": timezone.now().isoformat(),
            }
        )
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def disconnect(self, close_code: int) -> None:
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._heartbeat_task

        for grp in list(self.joined_groups):
            await self.channel_layer.group_discard(grp, self.channel_name)
        self.joined_groups.clear()

    async def receive_json(self, content: dict, **kwargs) -> None:
        action = content.get("action")
        if action == "subscribe_part" and content.get("part_id"):
            grp = f"part_{int(content['part_id'])}"
            if grp not in self.joined_groups:
                await self.channel_layer.group_add(grp, self.channel_name)
                self.joined_groups.add(grp)
        elif action == "unsubscribe_part" and content.get("part_id"):
            grp = f"part_{int(content['part_id'])}"
            if grp in self.joined_groups:
                await self.channel_layer.group_discard(grp, self.channel_name)
                self.joined_groups.discard(grp)
        elif action == "ping":
            await self.send_json(
                {"type": "heartbeat.pong", "data": {}, "ts": timezone.now().isoformat()}
            )

    async def _heartbeat_loop(self) -> None:
        while True:
            await asyncio.sleep(self.HEARTBEAT_SECONDS)
            await self.send_json(
                {"type": "heartbeat.ping", "data": {}, "ts": timezone.now().isoformat()}
            )

    async def broadcast_event(self, event: dict) -> None:
        await self.send_json(event["payload"])
