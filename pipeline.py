"""一張照片的完整流程：QR Code → ChatGPT → 互相核對 → 一筆帳。"""
from PIL import Image

import ai
import qr

CHECKED = {"invoice_no": "發票號碼", "date": "日期", "total": "金額"}


def merge(qr_fields: dict | None, ai_fields: dict | None) -> dict:
    """QR Code 的號碼、日期、金額優先；店名和分類由 AI 提供。"""
    a = ai_fields or {}
    q = qr_fields or {}
    notes = []
    if q:
        for key, label in CHECKED.items():
            if a.get(key) is not None and a[key] != q[key]:
                notes.append(f"{label}：AI 讀成 {a[key]}，已改用 QR Code")
        items = [i["name"] for i in q["items"]] or a.get("items", [])
    else:
        items = a.get("items", [])
        notes.append("沒有讀到 QR Code，請核對 AI 的結果")
    if not a:
        notes.append("AI 沒有回應，分類請自行選擇")
    unknown = not items and a.get("category") == "其他"
    if unknown:
        notes.append("發票上沒有品項，請自行選擇分類")

    record = {
        key: q.get(key) if q else a.get(key) for key in CHECKED
    } | {
        "seller": a.get("seller") or (f"統編 {q['seller_id']}" if q else ""),
        "category": a.get("category", "其他"),
        "items": "、".join(items),
        "source": "QR Code＋AI" if q and a else "QR Code" if q else "AI",
    }
    complete = record["date"] and record["total"]
    record["status"] = "已核對" if q and a and complete and not unknown else "待確認"
    record["note"] = "；".join(notes)
    return record


def check_period(record: dict, start: str, end: str) -> dict:
    """日期不在專案期間內時，改成待確認並說明原因（常見於 AI 看錯年份）。"""
    if record["date"] and not start <= record["date"] <= end:
        record["status"] = "待確認"
        record["note"] = "；".join(filter(None, [
            f"日期 {record['date']} 不在專案期間（{start}～{end}）", record["note"]]))
    return record


def process(image: Image.Image) -> dict:
    """回傳 {record, qr, ai, error}；AI 失敗時仍保留 QR Code 的結果。"""
    qr_fields = qr.read(image)
    ai_result, error = None, None
    try:
        ai_result = ai.read(image)
    except ai.AIError as e:
        error = str(e)
        if not qr_fields:
            return {"record": None, "qr": None, "ai": None, "error": error}
    record = merge(qr_fields, ai_result["fields"] if ai_result else None)
    return {"record": record, "qr": qr_fields, "ai": ai_result, "error": error}
