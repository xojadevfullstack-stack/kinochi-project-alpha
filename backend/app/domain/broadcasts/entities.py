from enum import Enum
from datetime import datetime
from pydantic import BaseModel, ConfigDict

class BroadcastStatus(str, Enum):
    DRAFT = "draft"
    SENDING = "sending"
    COMPLETED = "completed"
    FAILED = "failed"

class Broadcast(BaseModel):
    id: int | None = None
    message_text: str
    status: BroadcastStatus = BroadcastStatus.DRAFT
    media_type: str = "text"
    media_url: str | None = None
    button_text: str | None = None
    button_url: str | None = None
    buttons: list[dict] | None = None
    target_channel_id: str | None = None
    channel_message_id: int | None = None
    channel_post_status: str | None = None
    channel_post_error: str | None = None
    send_to_users: bool = True
    total_recipients: int = 0
    sent_count: int = 0
    failed_count: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
