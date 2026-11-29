"""追踪设备领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

批量回收：设备管理员按同一外勤队提交一批设备编号，系统逐台结算并生成回收批次
回执（持久化在 store 的 recycle_batches 表）。批次只结清本队设备；他队设备、
未知设备不进台账。每台设备只结算一次——已确认回收的设备（无论逐台还是批次）
保留原回收时间、回收方式与批次归属，重复提交不重写历史关联。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

RECYCLED_STATUS = "已回收"
RECYCLE_ACTION = "回收设备"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class TrackingDeviceService(BaseModuleService):
    MODULE = "tracking_device"
    ENTITY = "设备档案"
    OPERATION_TERM = "确认部署"
    ACTION_HOLD = None
    LIST_FIELDS = ["设备编号", "设备类型", "佩戴对象", "所属外勤队", "信号频率", "电池续航", "部署日期", "负责人", "备注说明"]
    REQUIRED_FIELDS = ["设备编号", "设备类型", "佩戴对象", "所属外勤队"]
    STATUS_ORDER = ["待部署", "已部署", "信号正常", "已回收"]
    ACTION_RULES = {"确认部署": "已部署", "标记正常": "信号正常", "回收设备": "已回收"}
    NEGATIVE_ACTIONS = []

    # ---- 逐台回收：补记回收台账；已回收设备只结算一次，不重复登记 ----
    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == RECYCLE_ACTION and entry.get("status") == RECYCLED_STATUS:
            return entry, f"设备{entry.get('设备编号')}此前已确认回收，不重复结算"
        updated, message = super()._run_action(entry_id, action)
        if updated is not None and action == RECYCLE_ACTION:
            self._stamp_recycle(updated, method="逐台回收", batch_id="")
        return updated, message

    @staticmethod
    def _stamp_recycle(entry: dict[str, Any], *, method: str, batch_id: str) -> None:
        entry["回收时间"] = _now()
        entry["回收方式"] = method
        entry["回收批次"] = batch_id

    # ---- 批量回收：同一外勤队一批设备，逐台结算并出具批次回执 ----
    def submit_recycle_batch(
        self,
        *,
        team: str,
        device_nos: list[str],
        remark: str | None = None,
    ) -> dict[str, Any]:
        team = (team or "").strip()
        if not team:
            return {"ok": False, "message": "缺少所属外勤队，无法提交批量回收", "batch": None}
        ordered: list[str] = []
        seen: set[str] = set()
        for no in device_nos:
            key = str(no or "").strip()
            if key and key not in seen:
                seen.add(key)
                ordered.append(key)
        if not ordered:
            return {"ok": False, "message": "批量回收至少选择一台设备", "batch": None}
        with store.edit(self.MODULE):
            batch_id = store.next_batch_id()
            receipt = self._settle_batch(
                batch_id=batch_id, team=team, device_nos=ordered, remark=remark,
            )
            store.write_batch(receipt)
        return {"ok": True, "message": receipt["message"], "batch": receipt}

    def _settle_batch(
        self,
        *,
        batch_id: str,
        team: str,
        device_nos: list[str],
        remark: str | None,
    ) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_no: dict[str, dict[str, Any]] = {}
        for row in rows:
            no = str(row.get("设备编号") or "").strip()
            if no and no not in by_no:
                by_no[no] = row
        items: list[dict[str, Any]] = []
        recycled_now = 0
        recycled_before = 0
        for no in device_nos:
            device = by_no.get(no)
            if device is None:
                items.append({
                    "设备编号": no,
                    "结果": "无法回收",
                    "说明": "设备编号不存在，核对编号后可重新提交批次继续回收",
                    "可继续回收": True,
                })
                continue
            owner = str(device.get("所属外勤队") or "").strip()
            if owner != team:
                items.append({
                    "设备编号": no,
                    "结果": "已拒绝",
                    "说明": f"设备归属{owner or '未登记外勤队'}，本队（{team}）不能回收，需交由所属外勤队办理",
                    "可继续回收": False,
                })
                continue
            if device.get("status") == RECYCLED_STATUS:
                # 已确认回收的设备只结算一次：保留原回收时间/方式/批次，历史关联不重写
                recycled_before += 1
                items.append({
                    "设备编号": no,
                    "结果": "已回收",
                    "说明": f"此前已通过{device.get('回收方式') or '其他途径'}确认回收，本次不重复结算",
                    "回收时间": device.get("回收时间"),
                    "回收批次": device.get("回收批次") or "",
                    "可继续回收": False,
                })
                continue
            device["status"] = RECYCLED_STATUS
            device["pending"] = False
            self._stamp_recycle(device, method="批量回收", batch_id=batch_id)
            recycled_now += 1
            items.append({
                "设备编号": no,
                "结果": "回收完成",
                "说明": f"本批次确认回收；{device['回收时间']}前的补传样点仍可登记",
                "回收时间": device["回收时间"],
                "回收批次": batch_id,
                "补传受理截止": device["回收时间"],
                "可继续回收": False,
            })
        total = len(items)
        settled = recycled_now + recycled_before
        if settled == total:
            status = "全部结清"
        elif settled:
            status = "部分结清"
        else:
            status = "未结清"
        message = (
            f"批次{batch_id}{status}：本次回收{recycled_now}台，"
            f"此前已回收{recycled_before}台，未结清{total - settled}台"
        )
        return {
            "batch_id": batch_id,
            "外勤队": team,
            "提交时间": _now(),
            "状态": status,
            "设备总数": total,
            "本次回收": recycled_now,
            "此前已回收": recycled_before,
            "未结清": total - settled,
            "待继续回收": [item["设备编号"] for item in items if item["可继续回收"]],
            "items": items,
            "备注": remark or "",
            "message": message,
        }

    def get_recycle_batch(self, batch_id: str) -> dict[str, Any] | None:
        return store.get_batch(batch_id)

    def list_recycle_batches(self) -> list[dict[str, Any]]:
        return store.list_batches()
