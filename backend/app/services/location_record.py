"""位置记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

补传处理以回收批次回执为依据：设备确认回收后，采样时间不晚于回收时间的旧样点
仍可登记入账；晚于回收时间、或设备归属不明的样点进入人工核对（落库为异常数据
隔离）。同一条补传样点（同设备、同采样时刻）只入账一次，重复上送直接隔离。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

REVIEW_STATUS = "异常数据"
RECEIVED_STATUS = "已接收"
BACKFILL_SOURCE = "补传"


def _parse_moment(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for candidate in (text, text.replace(" ", "T", 1)):
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            continue
    return None


class LocationRecordService(BaseModuleService):
    MODULE = "location_record"
    ENTITY = "位置数据"
    OPERATION_TERM = "清洗数据"
    ACTION_HOLD = None
    LIST_FIELDS = ["设备编号", "经纬度", "海拔高度", "移动速度", "温度读数", "记录时间", "数据来源", "备注说明"]
    REQUIRED_FIELDS = ["设备编号", "经纬度", "海拔高度"]
    STATUS_ORDER = ["已接收", "已清洗", "已标注", "异常数据"]
    ACTION_RULES = {"清洗数据": "已清洗", "标注异常": "已标注", "重采样数据": "异常数据"}
    NEGATIVE_ACTIONS = []

    # ---- 补传登记：按设备与采样时间判定可登记还是人工核对，并返回归属 ----
    def submit_backfill(
        self,
        *,
        device_no: str,
        samples: list[dict[str, Any]],
    ) -> dict[str, Any]:
        device_no = str(device_no or "").strip()
        if not device_no:
            return {"ok": False, "message": "缺少设备编号，无法补传", "results": []}
        if not samples:
            return {"ok": False, "message": "补传至少上送一条样点", "results": []}
        with store.edit(self.MODULE):
            results = [self._settle_sample(device_no, sample) for sample in samples]
        accepted = sum(1 for item in results if item["判定"] == "已登记")
        review = sum(1 for item in results if item["判定"] == "人工核对")
        duplicated = sum(1 for item in results if item["判定"] == "重复隔离")
        return {
            "ok": True,
            "message": f"补传处理完成：登记{accepted}条，人工核对{review}条，重复隔离{duplicated}条",
            "results": results,
        }

    def _settle_sample(self, device_no: str, sample: dict[str, Any]) -> dict[str, Any]:
        sample = sample or {}
        sample_time = str(sample.get("记录时间") or sample.get("采样时间") or "").strip()
        moment = _parse_moment(sample_time)
        device = self._find_device(device_no)
        verdict: dict[str, Any] = {
            "设备编号": device_no,
            "记录时间": sample_time,
            "归属": self._attribution(device_no, device),
        }
        if moment is None:
            verdict.update(判定="人工核对", 说明="采样时间缺失或无法解析，转入人工核对")
            verdict["entry_id"] = self._quarantine(device_no, sample, sample_time, verdict["说明"])
            return verdict
        posted = self._find_posted(device_no, moment)
        if posted is not None:
            note = (
                f"该样点此前已在人工核对中（记录{posted['id']}），不重复登记"
                if posted.get("abnormal")
                else f"该样点已入账（记录{posted['id']}），同一条补传样点只入账一次"
            )
            verdict.update(判定="重复隔离", 说明=note, 关联记录=posted["id"])
            return verdict
        if device is None:
            verdict.update(判定="人工核对", 说明="设备编号无法归属任何设备档案，转入人工核对")
            verdict["entry_id"] = self._quarantine(device_no, sample, sample_time, verdict["说明"])
            return verdict
        if device.get("status") == "已回收":
            recycled_at = _parse_moment(device.get("回收时间"))
            if recycled_at is None:
                verdict.update(判定="人工核对", 说明="设备已回收但缺少回收时间，转入人工核对")
                verdict["entry_id"] = self._quarantine(device_no, sample, sample_time, verdict["说明"])
                return verdict
            if moment > recycled_at:
                verdict.update(
                    判定="人工核对",
                    说明=f"采样时间晚于回收时间{device.get('回收时间')}，转入人工核对",
                )
                verdict["entry_id"] = self._quarantine(device_no, sample, sample_time, verdict["说明"])
                return verdict
            basis = self._receipt_basis(device)
            entry = self._post_sample(device_no, sample, sample_time, note=f"补传登记（{basis}）")
            verdict.update(
                判定="已登记",
                说明=f"采样时间不晚于回收时间{device.get('回收时间')}，依据{basis}予以登记",
                entry_id=entry["id"],
            )
            return verdict
        entry = self._post_sample(device_no, sample, sample_time, note="补传登记（设备在役）")
        verdict.update(判定="已登记", 说明="设备在役，补传样点正常登记", entry_id=entry["id"])
        return verdict

    @staticmethod
    def _find_device(device_no: str) -> dict[str, Any] | None:
        for row in store.rows("tracking_device"):
            if str(row.get("设备编号") or "").strip() == device_no:
                return row
        return None

    @staticmethod
    def _attribution(device_no: str, device: dict[str, Any] | None) -> dict[str, Any]:
        if device is None:
            return {"设备编号": device_no, "所属外勤队": None, "回收方式": None, "回收批次": None, "回收时间": None}
        return {
            "设备编号": device_no,
            "所属外勤队": device.get("所属外勤队"),
            "回收方式": device.get("回收方式") or None,
            "回收批次": device.get("回收批次") or None,
            "回收时间": device.get("回收时间") or None,
        }

    @staticmethod
    def _receipt_basis(device: dict[str, Any]) -> str:
        batch_id = device.get("回收批次") or ""
        if batch_id:
            return f"回收批次{batch_id}回执"
        return "逐台回收记录"

    def _find_posted(self, device_no: str, moment: datetime) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if str(row.get("设备编号") or "").strip() != device_no:
                continue
            if _parse_moment(row.get("记录时间")) == moment:
                return row
        return None

    def _post_sample(
        self,
        device_no: str,
        sample: dict[str, Any],
        sample_time: str,
        *,
        note: str,
    ) -> dict[str, Any]:
        return self._append_row(
            device_no, sample, sample_time,
            status=RECEIVED_STATUS, abnormal=False, note=note,
        )

    def _quarantine(
        self,
        device_no: str,
        sample: dict[str, Any],
        sample_time: str,
        reason: str,
    ) -> int:
        entry = self._append_row(
            device_no, sample, sample_time,
            status=REVIEW_STATUS, abnormal=True, note=f"补传人工核对：{reason}",
        )
        return entry["id"]

    def _append_row(
        self,
        device_no: str,
        sample: dict[str, Any],
        sample_time: str,
        *,
        status: str,
        abnormal: bool,
        note: str,
    ) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({
            "设备编号": device_no,
            "经纬度": sample.get("经纬度"),
            "海拔高度": sample.get("海拔高度"),
            "移动速度": sample.get("移动速度"),
            "温度读数": sample.get("温度读数"),
            "记录时间": sample_time,
            "数据来源": BACKFILL_SOURCE,
            "备注说明": note,
        })
        entry["status"] = status
        entry["pending"] = True
        entry["abnormal"] = abnormal
        rows.append(entry)
        return entry
