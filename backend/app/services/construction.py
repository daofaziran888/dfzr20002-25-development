"""搭建进度领域服务：DAG拓扑管理、前置依赖推进、环检测、开工用料门禁。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import exhibition
from app.services import material_ledger
from app.store import store


class ConstructionService(BaseModuleService):
    MODULE = "construction"
    ENTITY = "进度节点"
    OPERATION_TERM = "更新进度"
    LIST_FIELDS = ["节点名称", "计划日期", "完成日期", "前置节点", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["节点名称", "计划日期", "前置节点"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"更新进度": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
    RELATED_MODULES = ["change_order", "material"]

    def validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        node_name = str(values.get("节点名称", "")).strip()
        if not node_name:
            errors.append("节点名称不能为空")
        # 创建后检测环
        return errors

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """登记节点时同时保留用料要求（不占用列表展示字段）。"""
        entry, errors = super().create_entry(values)
        if entry is None:
            return None, errors
        for field in ("用料名称", "用料规格", "用料数量"):
            if values.get(field) not in (None, ""):
                entry[field] = values.get(field)
        return entry, errors

    def validate_action(self, entry_id: int, action: str) -> tuple[bool, str]:
        if action == "更新进度":
            node = store.find(self.MODULE, entry_id)
            if node is None:
                return False, "进度节点不存在"
            result = exhibition.validate_dag_advance(entry_id)
            if not result["ok"]:
                return False, result["reason"]
            # 只有收到有效领用（已确认且覆盖节点用料）才能推进施工节点
            material_gate = material_ledger.validate_node_material(entry_id)
            if not material_gate["ok"]:
                return False, material_gate["reason"]
        return True, ""

    def domain_snapshot(self) -> dict[str, Any]:
        base = super().domain_snapshot()
        rows = store.rows(self.MODULE)
        cycle = exhibition.detect_cycle(rows)
        order = exhibition.build_dag_order(rows) if cycle is None else []
        base["dag_cycle"] = cycle
        base["dag_order"] = order
        base["dag_valid"] = cycle is None
        return base
