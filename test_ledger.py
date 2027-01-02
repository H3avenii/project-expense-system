"""執行：python -m unittest -v"""
import base64
import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

import pipeline
import qr
import store

# 財政部規格書第 8～9 頁的範例
HEAD = b"AB112233441020523999900000144000001540000000001234567ydXZt4LAN1UHN/j1juVcRA=="
ITEMS = [("乾電池", "1", "105"), ("口罩", "1", "210"), ("牛奶", "1", "25")]


class OfficialExamples(unittest.TestCase):
    def check(self, left, right):
        r = qr.parse(left, right)
        self.assertEqual((r["invoice_no"], r["date"], r["total"]), ("AB11223344", "2013-05-23", 340))
        self.assertEqual([(i["name"], i["qty"], i["price"]) for i in r["items"]], ITEMS)

    def test_big5(self):
        self.check(HEAD + ":**********:3:3:0:乾電池:1:105:".encode("big5"),
                   "**口罩:1:210:牛奶:1:25".encode("big5"))

    def test_utf8(self):
        self.check(HEAD + ":**********:3:3:1:乾電池:1:105:".encode(),
                   "**口罩:1:210:牛奶:1:25".encode())

    def test_base64(self):
        self.check(HEAD + b":**********:3:3:2:5Lm+6Zu75rGg",
                   b"**OjE6MTA1OuWPo+e9qToxOjIxMDrniZvlpbY6MToyNQ==")

    def test_all_items_in_right_code_with_padding(self):
        """真實發票常見：左方只到編碼參數，品項全在右方，結尾補空白。"""
        self.check(HEAD + b":**********:3:3:1" + b" " * 20,
                   "**:乾電池:1:105:口罩:1:210:牛奶:1:25".encode() + b" " * 20)

    def test_invoice_without_items(self):
        r = qr.parse(HEAD + b":**********:0:0:1", b"**" + b" " * 20)
        self.assertEqual((r["total"], r["items"]), (340, []))

    def test_other_qr_is_ignored(self):
        self.assertIsNone(qr.parse(b"https://example.com"))


AI = {"invoice_no": "AB11223344", "date": "2013-05-23", "total": 340,
      "seller": "測試商店", "items": ["乾電池"], "category": "日用品"}
QR = {"invoice_no": "AB11223344", "date": "2013-05-23", "total": 340,
      "seller_id": "01234567", "items": [{"name": "乾電池"}]}


class Merge(unittest.TestCase):
    def test_qr_wins_when_ai_misreads(self):
        r = pipeline.merge(QR, AI | {"total": 840})
        self.assertEqual((r["total"], r["status"]), (340, "已核對"))
        self.assertIn("840", r["note"])

    def test_unknown_items_need_review(self):
        r = pipeline.merge(QR | {"items": []}, AI | {"items": [], "category": "其他"})
        self.assertEqual(r["status"], "待確認")
        self.assertIn("沒有品項", r["note"])

    def test_ai_only_needs_review(self):
        self.assertEqual(pipeline.merge(None, AI)["status"], "待確認")

    def test_date_outside_project_period_is_flagged(self):
        r = pipeline.check_period(pipeline.merge(QR, AI), "2026-11-01", "2026-12-31")
        self.assertEqual(r["status"], "待確認")
        self.assertIn("不在專案期間", r["note"])
        r = pipeline.check_period(pipeline.merge(QR, AI), "2013-05-01", "2013-05-31")
        self.assertEqual(r["status"], "已核對")

    def test_qr_only_still_works(self):
        r = pipeline.merge(QR, None)
        self.assertEqual((r["total"], r["category"], r["status"]), (340, "其他", "待確認"))


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.db = Path(self.dir.name) / "t.db"
        for name in ("畢業專題", "迎新活動"):
            store.add_project(name, "測試員", 1000, "2026-11-01", "2026-12-31", self.db)

    def test_same_project_name_is_rejected(self):
        self.assertFalse(store.add_project("畢業專題", "別人", 1, "2026-11-01", "2026-12-31", self.db))

    def test_edit_project(self):
        store.add(pipeline.merge(QR, AI), 1, self.db)
        self.assertTrue(store.update_project(1, " 專題 ", "新負責人", 2000, "2026-10-01", "2027-01-31", self.db))
        first, second = store.projects(self.db).to_dict("records")
        self.assertEqual([first[k] for k in ("name", "owner", "budget", "start", "end", "spent")],
                         ["專題", "新負責人", 2000, "2026-10-01", "2027-01-31", 340])
        self.assertEqual((second["name"], second["budget"]), ("迎新活動", 1000))

    def test_edit_project_cannot_take_existing_name(self):
        self.assertFalse(store.update_project(1, "迎新活動", "測試員", 9, "2026-11-01", "2026-12-31", self.db))
        self.assertEqual(store.projects(self.db).iloc[0]["budget"], 1000)

    def test_delete_project_removes_only_its_own_expenses(self):
        r = pipeline.merge(QR, AI)
        store.add(r, 1, self.db)
        store.add(r | {"invoice_no": "AB55667788"}, 2, self.db)
        store.delete_project(1, self.db)
        self.assertEqual(list(store.projects(self.db)["name"]), ["迎新活動"])
        self.assertEqual(list(store.load(db=self.db)["invoice_no"]), ["AB55667788"])
        self.assertTrue(store.add(r, 2, self.db))  # 刪除後，同一張發票可以重新報帳

    def test_invoice_cannot_be_claimed_by_two_projects(self):
        r = pipeline.merge(QR, AI)
        self.assertTrue(store.add(r, 1, self.db))
        self.assertFalse(store.add(r, 2, self.db))
        self.assertEqual(store.find_duplicate(r, self.db), "畢業專題")

    def test_receipt_without_number_is_also_checked(self):
        r = pipeline.merge(None, AI | {"invoice_no": None})
        self.assertTrue(store.add(r, 1, self.db))
        self.assertFalse(store.add(r, 2, self.db))
        self.assertTrue(store.add(r | {"total": 341}, 2, self.db))

    def test_budget_totals(self):
        store.add(pipeline.merge(QR, AI), 1, self.db)
        store.add(pipeline.merge(None, AI | {"invoice_no": None, "total": 60}), 1, self.db)
        first, second = store.projects(self.db).to_dict("records")
        self.assertEqual((first["spent"], first["count"], first["pending"]), (400, 2, 1))
        self.assertEqual((second["spent"], second["count"]), (0, 0))

    def test_human_can_confirm(self):
        store.add(pipeline.merge(None, AI), 1, self.db)
        store.update(1, {"status": "已核對", "total": 999, "id": 5}, self.db)
        row = store.load(1, self.db).iloc[0]
        self.assertEqual((row["id"], row["status"], row["total"]), (1, "已核對", 999))

    def test_edit_cannot_create_duplicate_invoice(self):
        store.add(pipeline.merge(QR, AI), 1, self.db)
        store.add(pipeline.merge(None, AI | {"invoice_no": None}), 2, self.db)
        self.assertFalse(store.update(2, {"invoice_no": "AB11223344"}, self.db))
        self.assertTrue(store.update(2, {"invoice_no": "AB55667788"}, self.db))

    def test_excel_does_not_run_receipt_text(self):
        store.add(pipeline.merge(QR, AI | {"seller": "=1+1"}), 1, self.db)
        wb = load_workbook(io.BytesIO(store.to_excel(self.db)))
        self.assertEqual(wb["支出明細"]["C2"].value, "'=1+1")


if __name__ == "__main__":
    unittest.main()
