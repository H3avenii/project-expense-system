"""資料庫：專案與支出存在 SQLite，可匯出成 Excel。"""
import io
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from ai import CATEGORIES

DB = Path(__file__).with_name("ledger.db")
COLUMNS = ["date", "seller", "category", "total", "items", "invoice_no", "source", "status", "note"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS project (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE,
    owner  TEXT NOT NULL,
    budget INTEGER NOT NULL CHECK (budget > 0),
    start  TEXT NOT NULL,
    end    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS expense (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES project(id),
    date TEXT, seller TEXT, category TEXT, total INTEGER, items TEXT,
    invoice_no TEXT UNIQUE,          -- 同一張發票不能報帳兩次，跨專案也不行
    source TEXT, status TEXT, note TEXT
);
"""


@contextmanager
def _db(db=None):
    con = sqlite3.connect(db or DB)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript(SCHEMA)
        with con:
            yield con
    finally:
        con.close()


def add_project(name, owner, budget, start, end, db=None) -> bool:
    """新增專案；名稱重複時回傳 False。"""
    try:
        with _db(db) as con:
            con.execute("INSERT INTO project (name, owner, budget, start, end) VALUES (?,?,?,?,?)",
                        (name.strip(), owner.strip(), int(budget), str(start), str(end)))
        return True
    except sqlite3.IntegrityError:
        return False


def update_project(project_id, name, owner, budget, start, end, db=None) -> bool:
    """修改專案；和其他專案同名時不儲存，回傳 False。"""
    try:
        with _db(db) as con:
            con.execute("UPDATE project SET name = ?, owner = ?, budget = ?, start = ?, end = ? WHERE id = ?",
                        (name.strip(), owner.strip(), int(budget), str(start), str(end), int(project_id)))
        return True
    except sqlite3.IntegrityError:
        return False


def delete_project(project_id, db=None) -> None:
    """刪除專案和它的所有支出；兩者在同一個交易內，不會只刪一半。"""
    with _db(db) as con:
        con.execute("DELETE FROM expense WHERE project_id = ?", [int(project_id)])
        con.execute("DELETE FROM project WHERE id = ?", [int(project_id)])


def projects(db=None) -> pd.DataFrame:
    """每個專案的預算、已用金額、筆數與待確認筆數。"""
    with _db(db) as con:
        return pd.read_sql("""
            SELECT p.*, COALESCE(SUM(e.total), 0) AS spent, COUNT(e.id) AS count,
                   COALESCE(SUM(e.status = '待確認'), 0) AS pending
            FROM project p LEFT JOIN expense e ON e.project_id = p.id
            GROUP BY p.id ORDER BY p.id""", con)


def find_duplicate(record, db=None) -> str | None:
    """這筆支出若已經報過帳，回傳當時的專案名稱。"""
    with _db(db) as con:
        if record["invoice_no"]:
            where, args = "e.invoice_no = ?", [record["invoice_no"]]
        else:  # 收據沒有號碼，改用日期＋店家＋金額判斷
            where = "e.invoice_no IS NULL AND e.date = ? AND e.seller = ? AND e.total = ?"
            args = [record["date"], record["seller"], record["total"]]
        row = con.execute(
            f"SELECT p.name FROM expense e JOIN project p ON p.id = e.project_id WHERE {where}", args
        ).fetchone()
    return row[0] if row else None


def add(record, project_id, db=None) -> bool:
    """新增一筆支出；重複報帳時回傳 False。"""
    if find_duplicate(record, db):
        return False
    with _db(db) as con:
        con.execute(
            f"INSERT INTO expense (project_id, {', '.join(COLUMNS)}) VALUES ({', '.join('?' * 10)})",
            [int(project_id), *(record[c] or None for c in COLUMNS)])
    return True


def load(project_id=None, db=None) -> pd.DataFrame:
    with _db(db) as con:
        return pd.read_sql("""
            SELECT e.*, p.name AS project FROM expense e JOIN project p ON p.id = e.project_id
            WHERE ? IS NULL OR p.id = ? ORDER BY e.date DESC, e.id DESC""",
            con, params=[project_id, project_id])


def update(expense_id, changes, db=None) -> bool:
    """修改一筆支出；改成重複的發票號碼時不儲存，回傳 False。"""
    allowed = {k: v or None for k, v in changes.items() if k in COLUMNS}
    if allowed:
        try:
            with _db(db) as con:
                con.execute(f"UPDATE expense SET {', '.join(k + ' = ?' for k in allowed)} WHERE id = ?",
                            [*allowed.values(), int(expense_id)])
        except sqlite3.IntegrityError:
            return False
    return True


def _text(value):
    """票面文字若以 = + - @ 開頭，Excel 會當成公式執行，所以前面補單引號。"""
    if isinstance(value, str) and value and value[0] in "=+-@":
        return "'" + value
    return None if pd.isna(value) else value


def to_excel(db=None) -> bytes:
    """三張工作表：支出明細、專案統計、分類統計（統計用公式，改明細會自動更新）。"""
    expenses, project_list = load(db=db), projects(db)
    wb = Workbook()

    detail = wb.active
    detail.title = "支出明細"
    detail.append(["專案", "日期", "店家", "分類", "金額", "品項", "發票號碼", "資料來源", "狀態", "備註"])
    for row in expenses[["project", *COLUMNS]].itertuples(index=False):
        detail.append([_text(v) for v in row])
    last = max(len(expenses) + 1, 2)

    by_project = wb.create_sheet("專案統計")
    by_project.append(["專案", "負責人", "預算", "已用", "剩餘", "使用率"])
    for i, p in enumerate(project_list.itertuples(), start=2):
        by_project.append([
            _text(p.name), _text(p.owner), p.budget,
            f"=SUMIF(支出明細!$A$2:$A${last},A{i},支出明細!$E$2:$E${last})", f"=C{i}-D{i}", f"=D{i}/C{i}"])

    by_category = wb.create_sheet("分類統計")
    by_category.append(["分類", "筆數", "金額"])
    for i, name in enumerate(CATEGORIES, start=2):
        by_category.append([
            name, f"=COUNTIF(支出明細!$D$2:$D${last},A{i})",
            f"=SUMIF(支出明細!$D$2:$D${last},A{i},支出明細!$E$2:$E${last})"])

    widths = {detail: [18, 12, 18, 10, 10, 34, 14, 14, 10, 40],
              by_project: [18, 12, 12, 12, 12, 10], by_category: [12, 10, 12]}
    for sheet, sizes in widths.items():
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F5C4A")
        for i, width in enumerate(sizes, start=1):
            sheet.column_dimensions[get_column_letter(i)].width = width
        sheet.freeze_panes = "A2"
    for cell in (*detail["E"][1:], *by_project["C"][1:], *by_project["D"][1:],
                 *by_project["E"][1:], *by_category["C"][1:]):
        cell.number_format = "#,##0"
    for cell in by_project["F"][1:]:
        cell.number_format = "0.0%"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
