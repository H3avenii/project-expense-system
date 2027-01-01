"""讀取電子發票證明聯上的 QR Code。

欄位依據財政部《電子發票證明聯一維及二維條碼規格說明》1.9 版（111 年 5 月）。
"""
import base64
import re

import numpy as np
import zxingcpp
from PIL import Image, ImageOps

# 左方 QR Code 的固定 77 碼：
# 發票字軌號碼10 + 日期7 + 隨機碼4 + 銷售額8(16進位) + 總計額8(16進位)
# + 買方統編8 + 賣方統編8 + 加密驗證資訊24
HEAD = re.compile(
    rb"^([A-Z]{2}\d{8})(\d{3})(\d{2})(\d{2})(.{4})"
    rb"([0-9A-Fa-f]{8})([0-9A-Fa-f]{8})(\d{8})(\d{8})(.{24})",
    re.S,
)


def parse(left: bytes, right: bytes = b"**") -> dict | None:
    """把左右兩個 QR Code 的內容轉成發票欄位；不是電子發票就回傳 None。"""
    m = HEAD.match(left)
    if not m:
        return None
    no, yy, mm, dd, _rand, _sales, total, _buyer, seller_id, _enc = m.groups()
    amount = int(total, 16)
    if amount == 0:  # 境外電商的總計額固定記 0，交給 AI 讀票面
        return None
    return {
        "invoice_no": no.decode(),
        "date": f"{int(yy) + 1911}-{mm.decode()}-{dd.decode()}",
        "total": amount,
        "seller_id": seller_id.decode(),
        "items": _items(left[77:], right),
    }


def _items(tail: bytes, right: bytes) -> list[dict]:
    # 有些店家的品項全放在右方，而且會在結尾補空白，所以先接起來再切開
    joined = tail.rstrip(b" ") + (right[2:] if right.startswith(b"**") else b"").rstrip(b" ")
    parts = joined.split(b":", 5)  # ['', 自行使用區, 記載筆數, 總筆數, 編碼參數, 品項…]
    if len(parts) < 6:
        return []
    body = parts[5]
    try:
        if parts[4] == b"2":
            text = base64.b64decode(body).decode("utf-8")
        else:
            text = body.decode("big5" if parts[4] == b"0" else "utf-8")
    except ValueError:
        return []  # 右方 QR Code 沒讀到時，中文可能斷在一半
    cells = text.split(":")
    return [
        {"name": cells[i].strip(), "qty": cells[i + 1], "price": cells[i + 2]}
        for i in range(0, len(cells) - 2, 3)
    ]


def read(image: Image.Image) -> dict | None:
    """從照片找出電子發票的 QR Code 並解析。"""
    gray = ImageOps.exif_transpose(image).convert("L")
    left = right = None
    for scale in (1, 0.5, 1.5):  # 印刷較粗糙時，換個大小常常就讀得到
        resized = gray if scale == 1 else gray.resize((int(gray.width * scale), int(gray.height * scale)))
        for c in zxingcpp.read_barcodes(np.array(resized), formats=zxingcpp.BarcodeFormat.QRCode):
            if HEAD.match(c.bytes):
                left = left or c.bytes
            elif c.bytes.startswith(b"**"):
                right = right or c.bytes
        if left and right:
            break
    return parse(left, right or b"**") if left else None
