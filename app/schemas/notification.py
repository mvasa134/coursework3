from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class NotificationChannelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    channel_id: int
    channel_name: str
    is_enabled: bool


class UserChannelBase(BaseModel):
    channel_id: int
    address: str = Field(min_length=1, max_length=1000, description="Telegram chat_id | email | підписка Web Push (JSON)")


class UserChannelCreate(UserChannelBase):
    pass


class UserChannelRead(UserChannelBase):
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    channel_name: Optional[str] = None


class WebPushSubscription(BaseModel):
    endpoint: str = Field(min_length=10, max_length=600)
    keys: dict[str, str]
    expirationTime: Optional[float] = None


class EmailChannelSet(BaseModel):
    address: Optional[str] = Field(default=None, max_length=255, description="Порожньо — email профілю")


class TestNotification(BaseModel):
    channel_id: int


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    notification_id: int
    incident_id: Optional[int] = None
    user_id: int
    channel_id: int
    event_type: Optional[str] = None
    title: Optional[str] = None
    message: str
    link: Optional[str] = None
    error: Optional[str] = None
    channel_name: Optional[str] = None
    user_name: Optional[str] = None
    status: str
    created_at: datetime
    sent_at: Optional[datetime] = None