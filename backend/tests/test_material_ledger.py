"""物料台账测试：可领余量、借用结清、报损不可再发、领用资格与施工节点门禁。

场景对齐现场：
- BOOT-A01 借出 8 根铝合金型材给 BOOT-A02，拉走后仍在清点；
- BOOT-A02 等着领 5 根；清点时补报 3 根变形；
- 另一支施工队（结构搭建组）也在申请同规格材料。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import construction, material_ledger
from app.services.exhibition import topological_advance
from app.store import store


MATERIAL_ID = 1  # BOOT-A01 铝合金型材 40x40mm


class LedgerTestCase(unittest.TestCase):
    """每个用例都重置物料台账相关表，避免互相影响。"""

    def setUp(self):
        store._tables["material_borrow"] = [{
            "id": 1, "status": "清点中", "pending": True, "abnormal": False,
            "借用单号": "BORR-0001", "物料ID": 1, "物料名称": "铝合金型材",
            "规格型号": "40x40mm", "借出展位": "BOOT-A01", "借入展位": "BOOT-A02",
            "数量": 8, "移交人": "刘施工", "接收人": "赵带班",
            "借出日期": "2026-09-13", "关联节点": "", "备注说明": "仍在清点",
            "结清数量": 0, "未结清数量": 8,
        }]
        store._tables["material_count_receipt"] = []
        store._tables["material_damage"] = []
        store._tables["material_request"] = [
            {"id": 1, "status": "待确认", "pending": True, "abnormal": False,
             "申请单号": "REQR-0001", "物料ID": 1, "物料名称": "铝合金型材",
             "规格型号": "40x40mm", "供料展位": "BOOT-A01", "领用展位": "BOOT-A02",
             "施工班组": "饰面安装组", "申请数量": 5, "关联节点": "",
             "备注说明": "A02 等着开工用料"},
            {"id": 2, "status": "待确认", "pending": True, "abnormal": False,
             "申请单号": "REQR-0002", "物料ID": 1, "物料名称": "铝合金型材",
             "规格型号": "40x40mm", "供料展位": "BOOT-A01", "领用展位": "BOOT-A01",
             "施工班组": "结构搭建组", "申请数量": 2, "关联节点": "饰面安装",
             "备注说明": "另一支施工队"},
        ]
        for module in ("material_borrow", "material_count_receipt",
                       "material_request", "material_damage"):
            store._id_counters[module] = max(
                [int(row.get("id", 0)) for row in store._tables[module]] or [0])

    def _receipt(self, **overrides):
        values = {"回执编号": "CNTR-TEST", "归还数量": 5, "报损数量": 3, "清点人": "赵带班"}
        values.update(overrides)
        return material_ledger.submit_count_receipt(1, values)

    # ---------- 三栏余量 ----------

    def test_three_column_balance_before_counting(self):
        """清点前：8 根全部在暂借栏，可领余量扣掉暂借。"""
        balance = material_ledger.material_balance(MATERIAL_ID)
        self.assertEqual(balance["配额数量"], 12)
        self.assertEqual(balance["暂借"], 8)
        self.assertEqual(balance["报损"], 0)
        self.assertEqual(balance["可领"], 4)

    def test_booth_ledger_has_three_columns(self):
        """展位台账固定给出可领、暂借、报损三栏。"""
        ledger = material_ledger.booth_ledger("BOOT-A01")
        self.assertEqual(ledger["columns"], ["可领", "暂借", "报损"])
        self.assertEqual(ledger["totals"]["暂借"], 8)
        self.assertEqual(ledger["totals"]["报损"], 0)

    # ---------- 借用结清 ----------

    def test_borrow_settlement_counts_returned_and_damaged(self):
        """清点回执同时登记归还和报损，原借用立即结清。"""
        result = self._receipt()
        self.assertTrue(result["posted"])
        settlement = result["settlement"]
        self.assertEqual(settlement["归还数量"], 5)
        self.assertEqual(settlement["报损数量"], 3)
        self.assertEqual(settlement["结清数量"], 8)
        self.assertEqual(settlement["未结清数量"], 0)
        self.assertTrue(settlement["结清"])
        self.assertEqual(store.find("material_borrow", 1)["status"], "已结清")

    def test_receipt_cannot_exceed_outstanding(self):
        """回执数量不能超过未结清数量。"""
        result = self._receipt(归还数量=8, 报损数量=3)
        self.assertFalse(result["ok"])
        self.assertIn("超出", result["reason"])

    # ---------- 重复回执 ----------

    def test_duplicate_receipt_posts_once(self):
        """同一回执重复提交只入账一次，库存台账不重复变动。"""
        first = self._receipt()
        before = material_ledger.material_balance(MATERIAL_ID)
        second = material_ledger.submit_count_receipt(1, {
            "回执编号": "CNTR-TEST", "归还数量": 5, "报损数量": 3, "清点人": "赵带班",
        })
        after = material_ledger.material_balance(MATERIAL_ID)
        self.assertTrue(first["posted"])
        self.assertTrue(second["duplicate"])
        self.assertFalse(second["posted"])
        self.assertEqual(before["可领"], after["可领"])
        self.assertEqual(before["报损"], after["报损"])
        self.assertEqual(len(store.rows("material_count_receipt")), 1)
        self.assertEqual(len(store.rows("material_damage")), 1)

    def test_duplicate_receipt_keeps_node_gate_consistent(self):
        """重复回执后同时核对库存台账与施工节点门禁，两者都不因重复提交漂移。"""
        self._receipt()
        material_ledger.submit_count_receipt(1, {
            "回执编号": "CNTR-TEST", "归还数量": 5, "报损数量": 3, "清点人": "赵带班",
        })
        check = material_ledger.verify_ledger_and_nodes("BOOT-A01", node_id=3)
        self.assertTrue(check["ok"])
        self.assertEqual(check["ledger"]["totals"]["暂借"], 0)
        self.assertEqual(check["ledger"]["totals"]["报损"], 3)
        self.assertFalse(check["node"]["可推进"])

    # ---------- 报损不可再发 ----------

    def test_damaged_pieces_leave_available_balance(self):
        """报损 3 根后不再回到可领余量，只增加报损栏。"""
        self._receipt()
        balance = material_ledger.material_balance(MATERIAL_ID)
        self.assertEqual(balance["暂借"], 0)
        self.assertEqual(balance["报损"], 3)
        self.assertEqual(balance["可领"], 9)

    def test_damaged_cannot_be_reissued(self):
        """报损后同规格可分配量不足时，领用申请拿不到资格。"""
        self._receipt(归还数量=8, 报损数量=0)
        material_ledger.report_damage({
            "物料ID": MATERIAL_ID, "物料名称": "铝合金型材",
            "规格型号": "40x40mm", "展位": "BOOT-A01",
            "数量": 10, "报损人": "赵带班",
        })
        balance = material_ledger.material_balance(MATERIAL_ID)
        self.assertEqual(balance["报损"], 10)
        eligibility = material_ledger.request_eligibility(1)
        self.assertFalse(eligibility["eligible"])
        self.assertIn("不足", eligibility["reason"])

    # ---------- 领用资格 ----------

    def test_a02_not_eligible_while_borrow_open(self):
        """8 根还在暂借、另一队又占了 2 根时，A02 申请 5 根不具备资格。"""
        eligibility = material_ledger.request_eligibility(1)
        self.assertFalse(eligibility["eligible"])
        self.assertEqual(eligibility["暂借数量"], 8)
        self.assertEqual(eligibility["其他待批占用"], 2)
        self.assertIn("暂借", eligibility["reason"])

    def test_a02_eligible_after_borrow_settled(self):
        """清点结清后暂借释放，A02 领用资格成立。"""
        self._receipt()
        eligibility = material_ledger.request_eligibility(1)
        self.assertTrue(eligibility["eligible"], eligibility["reason"])
        self.assertEqual(eligibility["可分配余量"], 7)

    def test_other_team_request_cannot_double_book(self):
        """两支施工队不能同时把同一批余量算作自己的。"""
        self._receipt()
        # 先给另一队发放 2 根
        entry, message = material_ledger.issue_request(2)
        self.assertIsNotNone(entry, message)
        # 再算 A02 的资格：可领余量已被实际领用扣减
        eligibility = material_ledger.request_eligibility(1)
        self.assertTrue(eligibility["eligible"], eligibility["reason"])
        self.assertEqual(eligibility["可领余量"], 7)

    def test_issue_request_twice_only_issues_once(self):
        """重复办理开工用料不重复扣减。"""
        self._receipt(归还数量=8, 报损数量=0)
        first, _ = material_ledger.issue_request(2)
        balance_once = material_ledger.material_balance(MATERIAL_ID)
        second, message = material_ledger.issue_request(2)
        balance_twice = material_ledger.material_balance(MATERIAL_ID)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertIn("不重复发放", message)
        self.assertEqual(balance_once["已领用数量"], 2)
        self.assertEqual(balance_twice["已领用数量"], 2)

    # ---------- 施工节点门禁 ----------

    def test_node_blocked_without_valid_issue(self):
        """饰面安装节点没收到有效领用前不能推进。"""
        allowed, reason = construction.ConstructionService().validate_action(3, "更新进度")
        self.assertFalse(allowed)
        self.assertIn("有效领用", reason)
        result = topological_advance(3)
        self.assertFalse(result["ok"])

    def test_node_allowed_after_valid_issue(self):
        """结构搭建组领到 2 根后，饰面安装节点具备推进条件。"""
        self._receipt(归还数量=8, 报损数量=0)
        entry, message = material_ledger.issue_request(2)
        self.assertIsNotNone(entry, message)
        gate = material_ledger.validate_node_material(3)
        self.assertTrue(gate["ok"], gate["reason"])
        allowed, reason = construction.ConstructionService().validate_action(3, "更新进度")
        self.assertTrue(allowed, reason)

    def test_a02_request_does_not_unlock_a01_node(self):
        """A02 的领用不能推进 A01 的施工节点。"""
        self._receipt()
        material_ledger.issue_request(1)  # A02 领 5 根
        gate = material_ledger.validate_node_material(3)
        self.assertFalse(gate["ok"])

    # ---------- 跨展位交接 ----------

    def test_borrow_requires_transferor_and_receiver(self):
        """跨展位借用缺少移交人或接收人都不允许登记。"""
        _, errors = material_ledger.create_borrow({
            "物料ID": 1, "借出展位": "BOOT-A01", "借入展位": "BOOT-A02",
            "数量": 2, "接收人": "赵带班",
        })
        self.assertTrue(any("移交人" in error for error in errors))
        _, errors = material_ledger.create_borrow({
            "物料ID": 1, "借出展位": "BOOT-A01", "借入展位": "BOOT-A02",
            "数量": 2, "移交人": "刘施工",
        })
        self.assertTrue(any("接收人" in error for error in errors))

    def test_borrow_records_both_people(self):
        """跨展位借用登记后同时关联移交人与接收人。"""
        entry, errors = material_ledger.create_borrow({
            "物料ID": 1, "借出展位": "BOOT-A01", "借入展位": "BOOT-A02",
            "数量": 1, "移交人": "刘施工", "接收人": "赵带班",
        })
        self.assertEqual(errors, [])
        self.assertEqual(entry["移交人"], "刘施工")
        self.assertEqual(entry["接收人"], "赵带班")


if __name__ == "__main__":
    unittest.main(verbosity=2)
