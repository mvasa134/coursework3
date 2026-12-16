from typing import Generic, TypeVar, Optional, List
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(from_attributes=True)

    items: List[T]
    total: int
    page: int = Field(ge=1, default=1)
    page_size: int = Field(default=20, ge=1, le=500)
    total_pages: int

    @classmethod
    def create(cls, items: List[T], total: int, page: int, page_size: int) -> "PaginatedResponse[T]":
        total_pages = (total + page_size - 1) // page_size
        return cls(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )


class MessageResponse(BaseModel):
    message: str
    detail: Optional[str] = None


class HealthCheck(BaseModel):
    status: str
    timestamp: datetime
    version: str = "0.1.0"
    database: bool = False
    mqtt: bool = False