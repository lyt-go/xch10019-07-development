"""批量回收 + 补传判定场景验证脚本。

用法：cd backend && .venv/bin/python tests/test_recycle_flow.py

覆盖任务场景：选 D01、D03 及他队 D08 同批处理；D03 在批次中途送入两次相同
样点；核对可完成设备、隔离样点和重复办理后的回收清单。
"""
from __future__ import annotations

import os
import sys
import tempfile

# 必须在导入 app 之前指定独立数据库，避免污染运行数据。
_TMP = tempfile.mkdtemp(prefix="recycle-flow-")
os.environ["WORKBENCH_DB"] = os.path.join(_TMP, "test.sqlite3")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import service_for  # noqa: E402
from app.store import store  # noqa: E402

tracking = service_for("tracking_device")
location = service_for("location_record")

CHECKS = 0


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(f"验证失败：{label}")
    print(f"  ✓ {label}")


def device(no: str) -> dict:
    return next(row for row in store.rows("tracking_device") if row["设备编号"] == no)


def locations(no: str, moment: str) -> list[dict]:
    return [
        row for row in store.rows("location_record")
        if row["设备编号"] == no and row["记录时间"] == moment
    ]


print("一、同批处理 D01、D03 与他队 D08（外勤一队提交）")
first = tracking.submit_recycle_batch(team="外勤一队", device_nos=["D01", "D03", "D08"])
check(first["ok"], "批次提交成功")
batch1 = first["batch"]
items1 = {item["设备编号"]: item for item in batch1["items"]}
check(batch1["状态"] == "部分结清", "批次可部分结清（状态=部分结清）")
check(items1["D01"]["结果"] == "回收完成", "D01 回收完成")
check(items1["D03"]["结果"] == "回收完成", "D03 回收完成")
check(items1["D08"]["结果"] == "已拒绝" and "外勤二队" in items1["D08"]["说明"],
      "他队 D08 被本队拒绝回收")
check(device("D01")["status"] == "已回收" and device("D03")["status"] == "已回收",
      "D01、D03 台账状态为已回收")
check(device("D08")["status"] == "信号正常", "D08 状态不受影响")
check(device("D01")["回收方式"] == "批量回收" and device("D01")["回收批次"] == batch1["batch_id"],
      "D01 回收台账归属本批次")
d03_recycled_at = device("D03")["回收时间"]
check(bool(items1["D03"]["补传受理截止"]), "回执给出 D03 补传受理截止时间")

print("二、D03 批次中途补传：旧样点可登记，同样点第二次送入被隔离")
old_point = {"记录时间": "2026-11-01 08:00:00", "经纬度": "35.50,96.20", "海拔高度": "4600"}
verdict1 = location.submit_backfill(device_no="D03", samples=[old_point])["results"][0]
check(verdict1["判定"] == "已登记", "回收前的旧样点可登记")
check(verdict1["归属"]["回收批次"] == batch1["batch_id"], "判定返回归属回收批次")
check(len(locations("D03", "2026-11-01 08:00:00")) == 1, "旧样点入账一条")

verdict2 = location.submit_backfill(device_no="D03", samples=[dict(old_point)])["results"][0]
check(verdict2["判定"] == "重复隔离", "同样点第二次送入被隔离")
check(len(locations("D03", "2026-11-01 08:00:00")) == 1, "同一条补传样点只入账一次")

print("三、晚于回收时间的样点进入人工核对（隔离落库）")
late_point = {"记录时间": "2099-01-01 00:00:00", "经纬度": "35.60,96.30", "海拔高度": "4610"}
verdict3 = location.submit_backfill(device_no="D03", samples=[late_point])["results"][0]
check(verdict3["判定"] == "人工核对", "晚于回收时间的样点转入人工核对")
quarantined = store.find("location_record", verdict3["entry_id"])
check(quarantined["status"] == "异常数据" and quarantined["abnormal"] is True,
      "人工核对样点落库为异常数据隔离")
verdict3b = location.submit_backfill(device_no="D03", samples=[dict(late_point)])["results"][0]
check(verdict3b["判定"] == "重复隔离", "核对中的样点重复上送不重复登记")
check(len(locations("D03", "2099-01-01 00:00:00")) == 1, "隔离样点也只保留一条")

print("四、重复提交同一批设备：各实物只记一次有效回收结果")
second = tracking.submit_recycle_batch(team="外勤一队", device_nos=["D01", "D03", "D08"])
batch2 = second["batch"]
items2 = {item["设备编号"]: item for item in batch2["items"]}
check(items2["D01"]["结果"] == "已回收" and items2["D03"]["结果"] == "已回收",
      "重复提交时 D01、D03 不重复结算")
check(items2["D08"]["结果"] == "已拒绝", "重复提交时 D08 仍被拒绝")
check(device("D03")["回收时间"] == d03_recycled_at, "D03 回收时间保持首次结算值")
check(device("D01")["回收批次"] == batch1["batch_id"], "历史关联不被后续批次重写")
check(device("D03")["回收批次"] == batch1["batch_id"], "D03 回收批次归属不重写")
recycled_list = [row for row in store.rows("tracking_device") if row["status"] == "已回收"]
check(sum(1 for row in recycled_list if row["设备编号"] == "D01") == 1
      and sum(1 for row in recycled_list if row["设备编号"] == "D03") == 1,
      "回收清单中每台设备只出现一次")
check(all(row["设备编号"] != "D08" for row in recycled_list), "D08 不在回收清单中")

print("五、逐台回收记录仍按原设备编号打开，历史不被批次重写")
trac1 = device("TRAC-0001")
entry, _ = tracking.run_action(trac1["id"], "回收设备")
check(entry["status"] == "已回收" and entry["回收方式"] == "逐台回收", "TRAC-0001 逐台回收")
solo_time = entry["回收时间"]
entry2, message2 = tracking.run_action(trac1["id"], "回收设备")
check("不重复结算" in message2 and entry2["回收时间"] == solo_time, "逐台回收也只结算一次")
third = tracking.submit_recycle_batch(team="外勤一队", device_nos=["TRAC-0001"])
check(third["batch"]["items"][0]["结果"] == "已回收", "批次遇到逐台已回收设备不重复结算")
check(device("TRAC-0001")["回收方式"] == "逐台回收" and device("TRAC-0001")["回收批次"] == "",
      "逐台回收历史关联不被批次重写")
check(device("TRAC-0001")["回收时间"] == solo_time, "逐台回收时间保持原值")

print("六、其他边界：未知设备、在役设备、空参数")
unknown = location.submit_backfill(
    device_no="D99", samples=[{"记录时间": "2026-11-01 08:00:00", "经纬度": "x", "海拔高度": "y"}],
)["results"][0]
check(unknown["判定"] == "人工核对" and unknown["归属"]["所属外勤队"] is None,
      "未知设备样点转入人工核对且归属为空")
active = location.submit_backfill(
    device_no="D08", samples=[{"记录时间": "2026-11-02 08:00:00", "经纬度": "34.1,97.2", "海拔高度": "4200"}],
)["results"][0]
check(active["判定"] == "已登记", "在役设备补传正常登记")
check(not tracking.submit_recycle_batch(team="", device_nos=["D01"])["ok"], "缺少外勤队被拒绝")
check(not tracking.submit_recycle_batch(team="外勤一队", device_nos=[])["ok"], "空批次被拒绝")
check(not location.submit_backfill(device_no="", samples=[{}])["ok"], "缺设备编号被拒绝")
missing = tracking.submit_recycle_batch(team="外勤一队", device_nos=["D99"])
check(missing["batch"]["items"][0]["可继续回收"] is True
      and missing["batch"]["待继续回收"] == ["D99"],
      "未知设备可核对编号后继续回收")

print("七、回收批次回执可查询")
check(tracking.get_recycle_batch(batch1["batch_id"])["状态"] == "部分结清", "按批次号查询回执")
check(len(tracking.list_recycle_batches()) == 4, "回执列表包含全部四个批次（含未知设备批次）")

print(f"\n全部 {CHECKS} 项验证通过。")
