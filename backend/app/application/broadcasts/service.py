from typing import Sequence
from fastapi import BackgroundTasks
from app.domain.broadcasts.entities import Broadcast, BroadcastStatus
from app.domain.broadcasts.repository import IBroadcastRepository
from app.domain.users.repository import IUserRepository
from app.application.broadcasts.sender import process_broadcast


class BroadcastService:
    def __init__(self, broadcast_repo: IBroadcastRepository, user_repo: IUserRepository):
        self.broadcast_repo = broadcast_repo
        self.user_repo = user_repo

    async def create_broadcast(
        self,
        message_text: str,
        media_type: str = "text",
        media_url: str | None = None,
        button_text: str | None = None,
        button_url: str | None = None,
        buttons: list[dict] | None = None,
        target_channel_id: str | None = None,
        send_to_users: bool = True,
    ) -> Broadcast:
        total_recipients = 0
        if send_to_users:
            _, total_recipients = await self.user_repo.list_users(limit=1, is_banned=False)

        broadcast = Broadcast(
            message_text=message_text,
            media_type=media_type,
            media_url=media_url,
            button_text=button_text,
            button_url=button_url,
            buttons=buttons,
            target_channel_id=(target_channel_id.strip() if target_channel_id else None) or None,
            send_to_users=send_to_users,
            status=BroadcastStatus.DRAFT,
            total_recipients=total_recipients,
        )
        return await self.broadcast_repo.create(broadcast)

    async def get_broadcast(self, id: int) -> Broadcast | None:
        return await self.broadcast_repo.get_by_id(id)

    async def update_broadcast(self, id: int, **updates) -> Broadcast | None:
        broadcast = await self.broadcast_repo.get_by_id(id)
        if not broadcast or broadcast.status != BroadcastStatus.DRAFT:
            return None
        return await self.broadcast_repo.update(id, **updates)

    async def delete_broadcast(self, id: int) -> bool:
        return await self.broadcast_repo.delete(id)

    async def list_broadcasts(self, skip: int = 0, limit: int = 20) -> tuple[Sequence[Broadcast], int]:
        return await self.broadcast_repo.list_broadcasts(skip, limit)

    async def start_broadcast(self, id: int, background_tasks: BackgroundTasks) -> Broadcast | None:
        broadcast = await self.broadcast_repo.get_by_id(id)
        if not broadcast or broadcast.status != BroadcastStatus.DRAFT:
            return None

        background_tasks.add_task(
            process_broadcast,
            broadcast_id=id,
            message_text=broadcast.message_text,
            media_type=broadcast.media_type,
            media_url=broadcast.media_url,
            button_text=broadcast.button_text,
            button_url=broadcast.button_url,
            buttons=broadcast.buttons,
            target_channel_id=broadcast.target_channel_id,
            send_to_users=broadcast.send_to_users,
        )

        return await self.broadcast_repo.update_status(id, BroadcastStatus.SENDING)
