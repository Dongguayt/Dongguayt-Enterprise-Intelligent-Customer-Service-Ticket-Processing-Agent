
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from typing import Literal

class TicketCreateRequest(BaseModel):
    """创建工单请求参数"""

    model_config = ConfigDict(
        str_strip_whitespace=True
    )

    subject: str = Field(
        min_length=1,
        max_length=200,
        description="工单标题"
    )

    body: str = Field(
        min_length=1,
        max_length=10000,
        description="工单问题正文"
    )

class TicketCreateResponse(BaseModel):
    """创建工单响应数据"""

    model_config = ConfigDict(
        from_attributes=True
    )

    id: int
    ticket_no: str
    thread_id: str
    subject: str
    status: str
    priority: str | None
    category: str | None
    create_time: datetime

class TicketListItem(BaseModel):
    """工单列表中的单条记录"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_no: str
    subject: str
    category: str | None
    priority: str | None
    status: str
    last_activity_at: datetime

class TicketListResponse(BaseModel):
    """工单分页列表响应"""

    items: list[TicketListItem]

    total: int = Field(
        description="符合查询条件的工单总数"
    )

    page: int = Field(
        description="当前页码"
    )

    page_size: int = Field(
        description="每页记录数量"
    )

    total_pages: int = Field(
        description="总页数"
    )

class TicketTriageRequest(BaseModel):
    """坐席确认工单分类和优先级"""

    model_config = ConfigDict(
        str_strip_whitespace=True
    )

    category: str = Field(
        min_length=1,
        max_length=32,
        description="工单分类",
    )

    priority: Literal["P1", "P2", "P3", "P4"] = Field(
        description="工单优先级",
    )
