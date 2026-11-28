"""物料台账路由：可领余量三栏视图、借用结清、领用资格与开工用料门禁核对。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.services import material_ledger

ledger_router = APIRouter(prefix="/api/material-ledger", tags=["物料台账"])


def _fail(reason: str, status_code: int = 400) -> None:
    raise HTTPException(status_code=status_code, detail=reason)


@ledger_router.get("/balances")
def balances(booth_no: str | None = Query(default=None, alias="booth_no")) -> dict:
    """全部物料或指定展位物料的可领 / 暂借 / 报损三栏余量。"""
    items = material_ledger.material_balances(booth_no)
    return {
        "items": items,
        "total": len(items),
        "columns": ["可领", "暂借", "报损"],
        "totals": {
            "可领": sum(int(item["可领"]) for item in items),
            "暂借": sum(int(item["暂借"]) for item in items),
            "报损": sum(int(item["报损"]) for item in items),
        },
    }


@ledger_router.get("/material/{material_id}")
def material_balance(material_id: int) -> dict:
    """单件物料三栏余量。"""
    result = material_ledger.material_balance(material_id)
    if not result.get("ok"):
        _fail(result.get("reason", "物料不存在"), 404)
    return result


@ledger_router.get("/booth/{booth_no}")
def booth_ledger(booth_no: str) -> dict:
    """展位三栏台账：可领、暂借、报损及借入借出明细。"""
    result = material_ledger.booth_ledger(booth_no)
    if not result.get("ok"):
        _fail(result.get("reason", "展位不存在"), 404)
    return result


@ledger_router.get("/borrows")
def borrows(page: int = Query(default=1, ge=1), size: int = Query(default=50, ge=1, le=200)) -> dict:
    """借用单列表，附带每笔的结清数量。"""
    return material_ledger.list_borrows(page=page, size=size)


@ledger_router.get("/borrows/{borrow_id}/settlement")
def borrow_settlement(borrow_id: int) -> dict:
    """原借用结清数：归还、报损、未结清及回执明细。"""
    result = material_ledger.borrow_settlement(borrow_id)
    if not result.get("ok"):
        _fail(result.get("reason", "借用单不存在"), 404)
    return result


@ledger_router.post("/borrows/{borrow_id}/receipts")
def submit_receipt(borrow_id: int, payload: dict) -> dict:
    """提交清点回执：归还与报损一次性入账，重复回执只入账一次。"""
    result = material_ledger.submit_count_receipt(borrow_id, payload)
    if not result.get("ok"):
        _fail(result.get("reason", "清点回执提交失败"))
    return result


@ledger_router.post("/borrows")
def create_borrow(payload: dict) -> dict:
    """登记跨展位借用（必须同时登记移交人与接收人）。"""
    entry, errors = material_ledger.create_borrow(payload)
    if errors:
        _fail("；".join(errors))
    return {"ok": True, "message": "借用单已登记", "entry": entry}


@ledger_router.get("/requests")
def requests(page: int = Query(default=1, ge=1), size: int = Query(default=50, ge=1, le=200)) -> dict:
    """领用申请列表，附带每笔的领用资格结论。"""
    return material_ledger.list_requests(page=page, size=size)


@ledger_router.get("/requests/{request_id}/eligibility")
def request_eligibility(request_id: int) -> dict:
    """领用资格：可领余量扣除同规格其他待批申请后是否足够。"""
    result = material_ledger.request_eligibility(request_id)
    if not result.get("ok"):
        _fail(result.get("reason", "领用申请不存在"), 404)
    return result


@ledger_router.post("/requests/{request_id}/issue")
def issue_request(request_id: int) -> dict:
    """给施工班组办理开工用料。"""
    entry, message = material_ledger.issue_request(request_id)
    if entry is None:
        _fail(message)
    return {"ok": True, "message": message, "entry": entry}


@ledger_router.get("/nodes")
def node_status(booth_no: str | None = Query(default=None, alias="booth_no")) -> dict:
    """搭建进度视角：每个施工节点的材料三栏与领用门禁状态。"""
    items = material_ledger.node_material_status(booth_no)
    return {"items": items, "total": len(items)}


@ledger_router.get("/nodes/{node_id}/gate")
def node_gate(node_id: int) -> dict:
    """单节点领用门禁：是否已收到覆盖节点用料的有效领用。"""
    return material_ledger.validate_node_material(node_id)


@ledger_router.get("/verify/{booth_no}")
def verify(booth_no: str, node_id: int | None = Query(default=None)) -> dict:
    """重复回执之后同时核对：库存台账与施工节点门禁。"""
    result = material_ledger.verify_ledger_and_nodes(booth_no, node_id)
    if not result.get("ok"):
        _fail(result.get("reason", "展位不存在"), 404)
    return result


@ledger_router.post("/damages")
def report_damage(payload: dict) -> dict:
    """登记独立报损；报损构件不可再次发放。"""
    entry, message = material_ledger.report_damage(payload)
    if entry is None:
        _fail(message)
    return {"ok": True, "message": message, "entry": entry}
