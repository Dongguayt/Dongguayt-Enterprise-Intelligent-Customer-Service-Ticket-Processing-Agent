
from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime

class TicketMessageCreateRequest(BaseModel):
    """追加工单消息请求"""

    model_config = ConfigDict(
        str_strip_whitespace=True
    )

    body: str = Field(
        min_length=1,
        max_length=10000,
        description="消息正文",
    )

class TicketMessageResponse(BaseModel):
    """工单消息响应"""

    model_config = ConfigDict(
        from_attributes=True
    )

    id: int
    ticket_id: int
    sender_id: int | None
    sender_type: str
    message_type: str
    visibility: str
    body: str
    create_time: datetime

class TicketMessageListResponse(BaseModel):
    """工单消息列表响应"""

    items: list[TicketMessageResponse]
    next_after_id: int | None = None
    has_more: bool
