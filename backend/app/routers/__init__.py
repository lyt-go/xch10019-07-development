"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import recycle, resource

# recycle 含固定路径（/tracking_device/recycle_batches 等），必须先于
# resource 的 /{module}/{entry_id} 注册，否则固定路径会被动态段抢先匹配。
ROUTERS = [recycle, resource]
