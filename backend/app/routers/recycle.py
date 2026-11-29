"""回收批次与补传专用接口：批量回收提交/回执查询、补传样点判定。

这些路径带固定后缀，必须先于通用资源路由注册，否则会被 /{module}/{entry_id}
抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.schemas import BackfillPayload, RecycleBatchPayload
from app.services import service_for
from app.services.location_record import LocationRecordService
from app.services.tracking_device import TrackingDeviceService

router = APIRouter(prefix="/api", tags=["回收批次与补传"])


def _tracking_service() -> TrackingDeviceService:
    service = service_for("tracking_device")
    if not isinstance(service, TrackingDeviceService):
        raise HTTPException(status_code=404, detail="追踪设备模块未启用批量回收")
    return service


def _location_service() -> LocationRecordService:
    service = service_for("location_record")
    if not isinstance(service, LocationRecordService):
        raise HTTPException(status_code=404, detail="位置记录模块未启用补传处理")
    return service


@router.post("/tracking_device/recycle_batches")
def submit_recycle_batch(payload: RecycleBatchPayload) -> dict[str, Any]:
    """提交同一外勤队的批量回收，返回批次回执（可部分结清）。"""
    return _tracking_service().submit_recycle_batch(
        team=payload.team, device_nos=payload.device_nos, remark=payload.remark,
    )


@router.get("/tracking_device/recycle_batches")
def list_recycle_batches() -> dict[str, Any]:
    """回收批次回执列表，最新批次在前。"""
    return {"items": _tracking_service().list_recycle_batches()}


@router.get("/tracking_device/recycle_batches/{batch_id}")
def get_recycle_batch(batch_id: str) -> dict[str, Any]:
    """按批次号查询回收批次回执。"""
    batch = _tracking_service().get_recycle_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"回收批次 {batch_id} 不存在")
    return batch


@router.post("/location_record/backfill")
def submit_backfill(payload: BackfillPayload) -> dict[str, Any]:
    """补传样点判定：以回收批次回执为依据，返回每条样点的判定与归属。"""
    return _location_service().submit_backfill(
        device_no=payload.device_no, samples=payload.samples,
    )
