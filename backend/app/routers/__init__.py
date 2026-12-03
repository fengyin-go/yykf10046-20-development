"""业务路由汇总：预测采样凭单专用路由优先注册，通用资源路由按模块 key 分派。"""
from __future__ import annotations

from app.routers import resource, voucher
from app.routers.voucher import prediction_router

# 专用路由放在前面：/api/voucher/members 等具体路径先于通用 /api/{module}/{entry_id} 匹配。
ROUTERS = [voucher.router, prediction_router, resource.router]
