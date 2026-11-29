"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class RecycleBatchPayload(BaseModel):
    """批量回收请求：同一外勤队的一批设备编号。"""

    team: str = ""
    device_nos: list[str] = Field(default_factory=list)
    remark: str | None = None


class BackfillPayload(BaseModel):
    """补传请求：一台设备的一批样点，样点字段沿用位置记录字段名。"""

    device_no: str = ""
    samples: list[dict[str, Any]] = Field(default_factory=list)
