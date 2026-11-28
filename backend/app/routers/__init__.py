"""业务路由汇总：通用资源路由 + 跨模块会展引擎 + 物料台账。"""
from __future__ import annotations

from app.routers.resource import router as resource_router
from app.routers.exhibition_routes import exhibition_router
from app.routers.material_routes import ledger_router

# Match fixed exhibition / ledger paths before /api/{module}/{entry_id}.
ROUTERS = [exhibition_router, ledger_router, resource_router]
