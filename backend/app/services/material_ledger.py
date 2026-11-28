"""搭建物料台账：可领余量、暂借、报损、借用结清与开工领用门禁。

物料登记表（material）里的「配额数量」只是登记上限，不是现场还能领多少。
本模块把每一笔领用、暂借、归还和报损都记成流水，再按物料实时折算：

    可领余量 = 配额数量 - 已领用 - 暂借（借出未结清） - 报损

关键规则：
1. 每笔借用归还只在清点回执首次提交时入账一次，重复提交按同一回执号幂等忽略。
2. 报损构件永久退出可领余量，不能再被任何领用申请发放。
3. 跨展位借用必须同时登记移交人和接收人。
4. 施工节点只有在收到有效领用（已确认且数量覆盖节点用料）后才能推进。
"""
from __future__ import annotations

import copy
import time
from typing import Any

from app.store import store


BORROW_MODULE = "material_borrow"
RECEIPT_MODULE = "material_count_receipt"
REQUEST_MODULE = "material_request"
DAMAGE_MODULE = "material_damage"

BORROW_OPEN = "清点中"
BORROW_SETTLED = "已结清"
BORROW_WITHDRAWN = "已撤回"

REQUEST_PENDING = "待确认"
REQUEST_APPROVED = "已确认"
REQUEST_WITHDRAWN = "已撤回"


# ---------- 通用读取 ----------

def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (ValueError, AttributeError, TypeError):
        return default


def _rows(module: str) -> list[dict[str, Any]]:
    return store.rows(module)


def _request_material(request: dict[str, Any]) -> dict[str, Any] | None:
    material_id = _to_int(request.get("物料ID"))
    if material_id:
        found = store.find("material", material_id)
        if found is not None:
            return found
    name = str(request.get("物料名称", "")).strip()
    spec = str(request.get("规格型号", "")).strip()
    booth = str(request.get("供料展位", "")).strip()
    for material in _rows("material"):
        if str(material.get("物料名称", "")).strip() != name:
            continue
        if spec and str(material.get("规格型号", "")).strip() != spec:
            continue
        if booth and str(material.get("备注说明", "")).strip() != booth:
            continue
        return material
    return None


def _material_id(material: dict[str, Any] | None) -> int | None:
    if material is None:
        return None
    return _to_int(material.get("id")) or None


def _receipts_for(borrow_id: int) -> list[dict[str, Any]]:
    return [
        row for row in _rows(RECEIPT_MODULE)
        if _to_int(row.get("借用ID")) == borrow_id
    ]


# ---------- 借用与结清 ----------

def _borrow_outstanding(borrow: dict[str, Any]) -> int:
    receipts = _receipts_for(_to_int(borrow.get("id")))
    settled = sum(
        _to_int(r.get("归还数量")) + _to_int(r.get("报损数量")) for r in receipts
    )
    return max(_to_int(borrow.get("数量")) - settled, 0)


def borrow_settlement(borrow_id: int) -> dict[str, Any]:
    """原借用结清数：归还多少、报损多少、还剩多少未结清。"""
    borrow = store.find(BORROW_MODULE, borrow_id)
    if borrow is None:
        return {"ok": False, "reason": f"借用单 {borrow_id} 不存在"}

    receipts = _receipts_for(borrow_id)
    returned = sum(_to_int(r.get("归还数量")) for r in receipts)
    damaged = sum(_to_int(r.get("报损数量")) for r in receipts)
    quantity = _to_int(borrow.get("数量"))
    settled = returned + damaged
    outstanding = max(quantity - settled, 0)
    status = BORROW_SETTLED if outstanding == 0 else BORROW_OPEN

    return {
        "ok": True,
        "借用ID": borrow_id,
        "借用单号": borrow.get("借用单号", ""),
        "物料名称": borrow.get("物料名称", ""),
        "规格型号": borrow.get("规格型号", ""),
        "借出展位": borrow.get("借出展位", ""),
        "借入展位": borrow.get("借入展位", ""),
        "移交人": borrow.get("移交人", ""),
        "接收人": borrow.get("接收人", ""),
        "数量": quantity,
        "结清数量": settled,
        "归还数量": returned,
        "报损数量": damaged,
        "未结清数量": outstanding,
        "结清": outstanding == 0,
        "状态": status,
        "回执数量": len(receipts),
        "回执": receipts,
    }


def list_borrows(page: int = 1, size: int = 50) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for row in _rows(BORROW_MODULE):
        settlement = borrow_settlement(_to_int(row.get("id")))
        if not settlement.get("ok"):
            continue
        item = dict(row)
        for key in ("结清数量", "归还数量", "报损数量", "未结清数量", "结清", "状态"):
            item[key] = settlement[key]
        items.append(item)
    total = len(items)
    start = max(page - 1, 0) * size
    return {"items": items[start:start + size], "total": total, "page": page, "size": size}


def submit_count_receipt(borrow_id: int, values: dict[str, Any]) -> dict[str, Any]:
    """提交清点回执：归还与报损一次性入账，重复回执只入账一次。"""
    borrow = store.find(BORROW_MODULE, borrow_id)
    if borrow is None:
        return {"ok": False, "reason": f"借用单 {borrow_id} 不存在"}

    returned = _to_int(values.get("归还数量"))
    damaged = _to_int(values.get("报损数量"))
    if returned < 0 or damaged < 0:
        return {"ok": False, "reason": "归还数量和报损数量不能为负数"}
    if returned + damaged <= 0:
        return {"ok": False, "reason": "清点回执至少需要登记归还或报损数量"}

    receipt_no = str(
        values.get("回执编号") or values.get("idempotency_key") or ""
    ).strip()
    inspector = str(values.get("清点人") or borrow.get("接收人") or "").strip()
    if not receipt_no:
        # 没有回执号时用业务指纹兜底，保证同一张回执重复提交不会二次入账。
        receipt_no = f"AUTO-{borrow_id}-{returned}-{damaged}-{inspector}"

    for existing in _rows(RECEIPT_MODULE):
        same_no = str(existing.get("回执编号", "")) == receipt_no
        same_borrow = _to_int(existing.get("借用ID")) == borrow_id
        if same_no and same_borrow:
            settlement = borrow_settlement(borrow_id)
            return {
                "ok": True,
                "duplicate": True,
                "posted": False,
                "message": f"回执 {receipt_no} 已入账，本次重复提交不再变动库存台账",
                "receipt": existing,
                "settlement": settlement,
            }

    outstanding = _borrow_outstanding(borrow)
    if returned + damaged > outstanding:
        return {
            "ok": False,
            "reason": (
                f"借用单只剩 {outstanding} 根未结清，"
                f"本次归还 {returned} + 报损 {damaged} 超出可结清数量"
            ),
        }

    receipt = {
        "id": store.next_id(RECEIPT_MODULE),
        "status": "已确认",
        "pending": False,
        "abnormal": damaged > 0,
        "回执编号": receipt_no,
        "借用ID": borrow_id,
        "借用单号": borrow.get("借用单号", ""),
        "物料ID": _to_int(borrow.get("物料ID")) or None,
        "物料名称": borrow.get("物料名称", ""),
        "规格型号": borrow.get("规格型号", ""),
        "归还数量": returned,
        "报损数量": damaged,
        "清点人": inspector,
        "移交人": borrow.get("移交人", ""),
        "接收人": borrow.get("接收人", ""),
        "备注说明": str(values.get("备注说明", "")),
        "提交时刻": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _rows(RECEIPT_MODULE).append(receipt)

    # 报损单独落一条报损流水，供“报损构件不得再次发放”核对。
    if damaged > 0:
        _rows(DAMAGE_MODULE).append({
            "id": store.next_id(DAMAGE_MODULE),
            "status": "已确认",
            "pending": False,
            "abnormal": True,
            "物料ID": receipt["物料ID"],
            "物料名称": borrow.get("物料名称", ""),
            "规格型号": borrow.get("规格型号", ""),
            "展位": borrow.get("借出展位", ""),
            "数量": damaged,
            "报损人": inspector,
            "来源": "清点回执",
            "回执编号": receipt_no,
            "借用ID": borrow_id,
            "备注说明": str(values.get("备注说明", "")) or "清点时补报变形",
        })

    settlement = borrow_settlement(borrow_id)
    borrow["status"] = settlement["状态"]
    borrow["pending"] = not settlement["结清"]
    borrow["abnormal"] = damaged > 0 or borrow.get("abnormal", False)
    borrow["结清数量"] = settlement["结清数量"]
    borrow["未结清数量"] = settlement["未结清数量"]

    store.event_log.record(
        module=BORROW_MODULE,
        entry_id=borrow_id,
        action="提交清点回执",
        before=None,
        after=copy.deepcopy(receipt),
        extra={
            "booth_no": borrow.get("借出展位", ""),
            "to_booth": borrow.get("借入展位", ""),
            "returned": returned,
            "damaged": damaged,
            "settlement": settlement["结清数量"],
        },
    )
    return {
        "ok": True,
        "duplicate": False,
        "posted": True,
        "message": f"清点回执已入账：归还 {returned} 根、报损 {damaged} 根",
        "receipt": receipt,
        "settlement": settlement,
    }


def create_borrow(values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """登记跨展位借用，强制关联移交人和接收人。"""
    errors: list[str] = []
    from_booth = str(values.get("借出展位", "")).strip()
    to_booth = str(values.get("借入展位", "")).strip()
    transferor = str(values.get("移交人", "")).strip()
    receiver = str(values.get("接收人", "")).strip()
    quantity = _to_int(values.get("数量"))

    if not from_booth or store.find_booth(from_booth) is None:
        errors.append(f"借出展位 {from_booth or '（空）'} 不存在")
    if not to_booth or store.find_booth(to_booth) is None:
        errors.append(f"借入展位 {to_booth or '（空）'} 不存在")
    if from_booth and to_booth and from_booth == to_booth:
        errors.append("借出展位与借入展位不能相同")
    if not transferor:
        errors.append("跨展位交接必须登记移交人")
    if not receiver:
        errors.append("跨展位交接必须登记接收人")
    if quantity <= 0:
        errors.append("借用数量必须大于0")

    material = _request_material({
        "物料ID": values.get("物料ID"),
        "物料名称": values.get("物料名称", ""),
        "规格型号": values.get("规格型号", ""),
        "供料展位": from_booth,
    })
    if material is None:
        errors.append("找不到借出展位上的同规格物料")
    elif quantity > material_capacity(material):
        errors.append(f"借用数量超过物料可借上限（配额 {material.get('配额数量')}）")
    if errors:
        return None, errors

    borrow = {
        "id": store.next_id(BORROW_MODULE),
        "status": BORROW_OPEN,
        "pending": True,
        "abnormal": False,
        "借用单号": str(values.get("借用单号") or f"BORR-{store.next_id('_borrow_no'):04d}"),
        "物料ID": _material_id(material),
        "物料名称": material.get("物料名称", ""),
        "规格型号": material.get("规格型号", ""),
        "借出展位": from_booth,
        "借入展位": to_booth,
        "数量": quantity,
        "移交人": transferor,
        "接收人": receiver,
        "借出日期": str(values.get("借出日期", "")),
        "关联节点": str(values.get("关联节点", "")),
        "备注说明": str(values.get("备注说明", "")),
        "结清数量": 0,
        "未结清数量": quantity,
    }
    _rows(BORROW_MODULE).append(borrow)
    store.event_log.record(
        module=BORROW_MODULE, entry_id=borrow["id"], action="登记借用", after=copy.deepcopy(borrow),
        extra={"booth_no": from_booth, "to_booth": to_booth,
               "移交人": transferor, "接收人": receiver},
    )
    return borrow, []


# ---------- 物料余量 ----------

def material_capacity(material: dict[str, Any]) -> int:
    return _to_int(material.get("配额数量"))


def material_issued(material_id: int) -> int:
    total = 0
    for request in _rows(REQUEST_MODULE):
        if _to_int(request.get("物料ID")) != material_id:
            continue
        if str(request.get("status")) != REQUEST_APPROVED:
            continue
        total += _to_int(request.get("发放数量")) or _to_int(request.get("申请数量"))
    return total


def material_damaged(material_id: int) -> int:
    """报损总数：清点回执里的报损 + 独立报损单，均按物料累计。"""
    total = 0
    for damage in _rows(DAMAGE_MODULE):
        if _to_int(damage.get("物料ID")) == material_id:
            total += _to_int(damage.get("数量"))
    return total


def material_borrowed_out(material_id: int) -> int:
    total = 0
    for borrow in _rows(BORROW_MODULE):
        if str(borrow.get("status")) == BORROW_WITHDRAWN:
            continue
        if _to_int(borrow.get("物料ID")) != material_id:
            continue
        total += _borrow_outstanding(borrow)
    return total


def material_balance(material_id: int) -> dict[str, Any]:
    """单件物料的三栏余量：可领 / 暂借 / 报损。"""
    material = store.find("material", material_id)
    if material is None:
        return {"ok": False, "reason": f"物料 {material_id} 不存在"}

    quota = material_capacity(material)
    issued = material_issued(material_id)
    borrowed = material_borrowed_out(material_id)
    damaged = material_damaged(material_id)
    available = quota - issued - borrowed - damaged

    return {
        "ok": True,
        "物料ID": material_id,
        "物料名称": material.get("物料名称", ""),
        "规格型号": material.get("规格型号", ""),
        "所属展位": material.get("备注说明", ""),
        "配额数量": quota,
        "已领用数量": issued,
        "暂借数量": borrowed,
        "报损数量": damaged,
        "可领余量": available,
        # 搭建进度看板使用的三栏别名
        "可领": available,
        "暂借": borrowed,
        "报损": damaged,
    }


def material_balances(booth_no: str | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for material in _rows("material"):
        material_booth = str(material.get("备注说明", "")).strip()
        if booth_no and material_booth != booth_no:
            continue
        balance = material_balance(_to_int(material.get("id")))
        if balance.get("ok"):
            items.append(balance)
    return items


def booth_ledger(booth_no: str) -> dict[str, Any]:
    """展位三栏台账：可领、暂借、报损，并附带借入/借出明细。"""
    booth = store.find_booth(booth_no)
    if booth is None:
        return {"ok": False, "reason": f"展位 {booth_no} 不存在"}

    balances = material_balances(booth_no)
    borrowed_in = [
        borrow for borrow in _rows(BORROW_MODULE)
        if str(borrow.get("借入展位", "")).strip() == booth_no
        and str(borrow.get("status")) != BORROW_WITHDRAWN
    ]
    borrowed_out = [
        borrow for borrow in _rows(BORROW_MODULE)
        if str(borrow.get("借出展位", "")).strip() == booth_no
        and str(borrow.get("status")) != BORROW_WITHDRAWN
    ]
    totals = {
        "可领": sum(int(item["可领"]) for item in balances),
        "暂借": sum(int(item["暂借"]) for item in balances),
        "报损": sum(int(item["报损"]) for item in balances),
        "配额": sum(int(item["配额数量"]) for item in balances),
    }
    return {
        "ok": True,
        "展位编号": booth_no,
        "columns": ["可领", "暂借", "报损"],
        "totals": totals,
        "items": balances,
        "借入": borrowed_in,
        "借出": borrowed_out,
    }


def poach_from_other_request(material_id: int, exclude_request_id: int | None = None) -> int:
    """同规格物料上其他待批申请占用的数量（用于领用资格判断）。"""
    total = 0
    for request in _rows(REQUEST_MODULE):
        if _to_int(request.get("物料ID")) != material_id:
            continue
        if exclude_request_id is not None and _to_int(request.get("id")) == exclude_request_id:
            continue
        if str(request.get("status")) != REQUEST_PENDING:
            continue
        total += _to_int(request.get("申请数量"))
    return total


def request_eligibility(request_id: int) -> dict[str, Any]:
    """领用资格：可领余量扣除同规格其他待批申请后的可分配量是否够本次。"""
    request = store.find(REQUEST_MODULE, request_id)
    if request is None:
        return {"ok": False, "eligible": False, "reason": f"领用申请 {request_id} 不存在"}

    material = _request_material(request)
    if material is None:
        return {
            "ok": True, "eligible": False, "申请ID": request_id,
            "reason": "领用申请没有匹配到已登记的物料",
        }
    material_id = _material_id(material)
    balance = material_balance(material_id) if material_id else {"ok": False}
    if not balance.get("ok"):
        return {"ok": False, "eligible": False, "reason": "物料台账不可用"}

    quantity = _to_int(request.get("申请数量"))
    reserved = poach_from_other_request(material_id, exclude_request_id=request_id)
    allocatable = int(balance["可领余量"]) - reserved
    eligible = allocatable >= quantity
    if str(request.get("status")) == REQUEST_APPROVED:
        eligible = False
        reason = "该申请已办理开工用料，无需重复发放"
    elif eligible:
        reason = "可领余量充足，具备领用资格"
        if reserved:
            reason += f"（已扣除其他待批申请占用 {reserved} 根）"
    else:
        reason = (
            f"可领余量 {balance['可领余量']} 根，扣除同规格其他待批申请占用 "
            f"{reserved} 根后仅剩 {max(allocatable, 0)} 根，不足本次申请 {quantity} 根"
        )
        if int(balance["报损数量"]) > 0:
            reason += f"；其中已报损 {balance['报损数量']} 根不可再次发放"
        if int(balance["暂借数量"]) > 0:
            reason += f"；另有 {balance['暂借数量']} 根暂借未结清"

    return {
        "ok": True,
        "eligible": eligible,
        "申请ID": request_id,
        "申请单号": request.get("申请单号", ""),
        "物料ID": material_id,
        "物料名称": material.get("物料名称", ""),
        "规格型号": material.get("规格型号", ""),
        "供料展位": request.get("供料展位", ""),
        "领用展位": request.get("领用展位", ""),
        "施工班组": request.get("施工班组", ""),
        "申请数量": quantity,
        "配额数量": balance["配额数量"],
        "可领余量": balance["可领余量"],
        "其他待批占用": reserved,
        "可分配余量": allocatable,
        "暂借数量": balance["暂借数量"],
        "报损数量": balance["报损数量"],
        "已领用数量": balance["已领用数量"],
        "reason": reason,
    }


def issue_request(request_id: int) -> tuple[dict[str, Any] | None, str]:
    """给施工班组办理开工用料：一次性发放申请数量，重复办理不重复扣减。"""
    request = store.find(REQUEST_MODULE, request_id)
    if request is None:
        return None, f"领用申请 {request_id} 不存在"
    if str(request.get("status")) == REQUEST_APPROVED:
        return request, "该领用申请已办理，本次不重复发放"

    eligibility = request_eligibility(request_id)
    if not eligibility.get("eligible"):
        return None, eligibility.get("reason", "不具备领用资格")

    material = _request_material(request)
    quantity = _to_int(request.get("申请数量"))
    before = copy.deepcopy(request)
    request["status"] = REQUEST_APPROVED
    request["pending"] = False
    request["发放数量"] = quantity
    request["发放时刻"] = time.strftime("%Y-%m-%d %H:%M:%S")

    store.event_log.record(
        module=REQUEST_MODULE,
        entry_id=request_id,
        action="办理开工用料",
        before=before,
        after=copy.deepcopy(request),
        extra={
            "booth_no": request.get("领用展位", ""),
            "供料展位": request.get("供料展位", ""),
            "material_id": _material_id(material),
            "quantity": quantity,
            "node_name": request.get("关联节点", ""),
        },
    )
    return request, f"已办理开工用料：{request.get('物料名称', '')} {quantity} 根"


def list_requests(page: int = 1, size: int = 50) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for request in _rows(REQUEST_MODULE):
        item = dict(request)
        eligibility = request_eligibility(_to_int(request.get("id")))
        item["领用资格"] = "具备" if eligibility.get("eligible") else "不具备"
        item["资格说明"] = eligibility.get("reason", "")
        items.append(item)
    total = len(items)
    start = max(page - 1, 0) * size
    return {"items": items[start:start + size], "total": total, "page": page, "size": size}


# ---------- 施工节点门禁 ----------

def node_material_requirement(node: dict[str, Any]) -> dict[str, Any]:
    name = str(node.get("用料名称") or "").strip()
    spec = str(node.get("用料规格") or "").strip()
    return {
        "物料名称": name,
        "规格型号": spec,
        "数量": _to_int(node.get("用料数量")),
    }


def validate_node_material(node_id: int) -> dict[str, Any]:
    """施工节点推进前校验：必须收到覆盖节点用料的有效领用。"""
    node = store.find("construction", node_id)
    if node is None:
        return {"ok": False, "reason": f"进度节点 {node_id} 不存在"}

    requirement = node_material_requirement(node)
    if not requirement["物料名称"] or requirement["数量"] <= 0:
        return {"ok": True, "reason": "节点未登记用料要求", "required": requirement}

    booth_no = str(node.get("备注说明", "")).strip()
    matched: list[dict[str, Any]] = []
    for request in _rows(REQUEST_MODULE):
        if str(request.get("status")) != REQUEST_APPROVED:
            continue
        if str(request.get("关联节点", "")).strip() != str(node.get("节点名称", "")).strip():
            continue
        if booth_no and str(request.get("领用展位", "")).strip() not in ("", booth_no):
            continue
        if requirement["物料名称"] and str(request.get("物料名称", "")).strip() != requirement["物料名称"]:
            continue
        if requirement["规格型号"] and str(request.get("规格型号", "")).strip() != requirement["规格型号"]:
            continue
        matched.append(request)

    issued_quantity = sum(
        _to_int(r.get("发放数量")) or _to_int(r.get("申请数量")) for r in matched
    )
    if issued_quantity < requirement["数量"]:
        return {
            "ok": False,
            "reason": (
                f"进度节点「{node.get('节点名称', '')}」尚未收到有效领用："
                f"需要 {requirement['物料名称']} {requirement['数量']} 根，"
                f"当前有效领用 {issued_quantity} 根"
            ),
            "required": requirement,
            "issued_quantity": issued_quantity,
            "requests": matched,
        }

    return {
        "ok": True,
        "reason": "已收到有效领用，可以推进施工节点",
        "required": requirement,
        "issued_quantity": issued_quantity,
        "requests": matched,
    }


def node_material_status(booth_no: str | None = None) -> list[dict[str, Any]]:
    """搭建进度视角：每个节点的材料三栏与领用门禁状态。"""
    result: list[dict[str, Any]] = []
    for node in _rows("construction"):
        node_booth = str(node.get("备注说明", "")).strip()
        if booth_no and node_booth != booth_no:
            continue
        requirement = node_material_requirement(node)
        gate = validate_node_material(_to_int(node.get("id")))
        material = None
        if requirement["物料名称"]:
            for candidate in _rows("material"):
                if str(candidate.get("物料名称", "")).strip() != requirement["物料名称"]:
                    continue
                if requirement["规格型号"] and str(candidate.get("规格型号", "")).strip() != requirement["规格型号"]:
                    continue
                material = candidate
                break
        balance = material_balance(_to_int(material.get("id"))) if material else None
        result.append({
            "节点ID": _to_int(node.get("id")),
            "节点名称": node.get("节点名称", ""),
            "状态": node.get("status", ""),
            "展位编号": node_booth,
            "用料名称": requirement["物料名称"],
            "用料规格": requirement["规格型号"],
            "用料数量": requirement["数量"],
            "可领": balance["可领"] if balance else None,
            "暂借": balance["暂借"] if balance else None,
            "报损": balance["报损"] if balance else None,
            "可推进": gate["ok"],
            "门禁说明": gate["reason"],
        })
    return result


def verify_ledger_and_nodes(booth_no: str, node_id: int | None = None) -> dict[str, Any]:
    """重复回执之后同时核对：库存台账 + 施工节点门禁。"""
    ledger = booth_ledger(booth_no)
    if node_id is not None:
        gate = validate_node_material(node_id)
        node = store.find("construction", node_id)
        node_row = {
            "节点ID": node_id,
            "节点名称": node.get("节点名称", "") if node else "",
            "可推进": gate["ok"],
            "门禁说明": gate["reason"],
        }
    else:
        nodes = node_material_status(booth_no)
        node_row = {"items": nodes, "可推进数量": sum(1 for item in nodes if item["可推进"])}
    return {"ok": ledger.get("ok", False), "ledger": ledger, "node": node_row}


# ---------- 报损 ----------

def report_damage(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """独立报损：报损构件计入报损栏，永久退出可领余量。"""
    material = _request_material({
        "物料ID": values.get("物料ID"),
        "物料名称": values.get("物料名称", ""),
        "规格型号": values.get("规格型号", ""),
        "供料展位": values.get("展位", ""),
    })
    if material is None:
        return None, "找不到对应物料"
    quantity = _to_int(values.get("数量"))
    if quantity <= 0:
        return None, "报损数量必须大于0"
    material_id = _material_id(material)
    balance = material_balance(material_id) if material_id else None
    if not balance or quantity > int(balance["可领余量"]) + int(balance["暂借数量"]):
        return None, "报损数量超过该物料现有可核对数量"

    damage = {
        "id": store.next_id(DAMAGE_MODULE),
        "status": "已确认",
        "pending": False,
        "abnormal": True,
        "物料ID": material_id,
        "物料名称": material.get("物料名称", ""),
        "规格型号": material.get("规格型号", ""),
        "展位": values.get("展位") or material.get("备注说明", ""),
        "数量": quantity,
        "报损人": str(values.get("报损人", "")),
        "来源": "报损单",
        "回执编号": "",
        "借用ID": None,
        "备注说明": str(values.get("备注说明", "")),
    }
    _rows(DAMAGE_MODULE).append(damage)
    store.event_log.record(
        module=DAMAGE_MODULE, entry_id=damage["id"], action="登记报损",
        after=copy.deepcopy(damage),
        extra={"booth_no": damage["展位"], "quantity": quantity},
    )
    return damage, f"已登记报损 {quantity} 根，报损构件不可再次发放"
