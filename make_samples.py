"""產生 20 張測試用發票／收據照片與標準答案。

店家、統編、發票號碼全部虛構，每張都印有「測試樣本」，不可當成真實憑證使用。
執行：python make_samples.py
"""
import csv
import random
from pathlib import Path

import cv2
import numpy as np
import qrcode
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).with_name("samples")
FONTS = Path("C:/Windows/Fonts")
MARK = "※ 測試樣本・非真實發票 ※"

CODE39 = dict(zip("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ*", """
nnnwwnwnn wnnwnnnnw nnwwnnnnw wnwwnnnnn nnnwwnnnw wnnwwnnnn nnwwwnnnn nnnwnnwnw wnnwnnwnn nnwwnnwnn
wnnnnwnnw nnwnnwnnw wnwnnwnnn nnnnwwnnw wnnnwwnnn nnwnwwnnn nnnnnwwnw wnnnnwwnn nnwnnwwnn nnnnwwwnn
wnnnnnnww nnwnnnnww wnwnnnnwn nnnnwnnww wnnnwnnwn nnwnwnnwn nnnnnnwww wnnnnnwwn nnwnnnwwn nnnnwnwwn
wwnnnnnnw nwwnnnnnw wwwnnnnnn nwnnwnnnw wwnnwnnnn nwwnwnnnn nwnnwnwnn""".split()))

# (店家, 分類, 日期, [(品名, 數量, 單價)…], 拍攝狀況)；有 QR Code 的電子發票
EINVOICES = [
    ("晨光早餐坊", "餐飲", "2026-11-03", [("鮪魚蛋吐司", 1, 45), ("大冰奶", 1, 30)], "清楚"),
    ("好鄰便利店", "餐飲", "2026-11-05", [("鮭魚飯糰", 1, 39), ("無糖綠茶", 2, 25)], "清楚"),
    ("好鄰便利店", "日用品", "2026-11-08", [("三號電池四入", 1, 99), ("抽取式衛生紙", 1, 89)], "清楚"),
    ("知行書局", "學習", "2026-11-10", [("資料庫系統概論", 1, 680), ("螢光筆組", 1, 120)], "清楚"),
    ("山嵐咖啡", "餐飲", "2026-11-12", [("熱拿鐵", 2, 120), ("原味司康", 1, 75)], "一般"),
    ("青禾超市", "日用品", "2026-11-14", [("洗髮精", 1, 199), ("牙膏", 2, 79), ("垃圾袋", 1, 65)], "一般"),
    ("銀幕影城", "娛樂", "2026-11-15", [("電影票", 2, 290), ("爆米花套餐", 1, 180)], "一般"),
    ("安心藥局", "醫療", "2026-11-18", [("綜合感冒藥", 1, 180), ("醫用口罩", 1, 150)], "一般"),
    ("木棉服飾", "服飾", "2026-11-21", [("連帽外套", 1, 1290)], "一般"),
    ("大河加油站", "交通", "2026-11-23", [("九五無鉛汽油", 1, 856)], "一般"),
    ("老巷牛肉麵", "餐飲", "2026-11-26", [("紅燒牛肉麵", 1, 180), ("燙青菜", 1, 45)], "污損"),
    ("青禾超市", "餐飲", "2026-11-29", [("雞蛋一盒", 1, 95), ("鮮奶", 1, 93), ("吐司", 1, 48)], "污損"),
    ("彩虹文具行", "學習", "2026-12-02", [("計算機", 1, 399), ("活頁筆記本", 2, 65)], "污損"),
    ("知行書局", "學習", "2026-12-06", [("系統分析與設計", 1, 750)], "污損"),
]

# 沒有 QR Code 的傳統收據
RECEIPTS = [
    ("平安計程車行", "交通", "2026-11-06", [("車資", 1, 235)], "一般"),
    ("阿嬤自助餐", "餐飲", "2026-11-11", [("雞腿便當", 1, 110), ("貢丸湯", 1, 30)], "一般"),
    ("快印影印店", "學習", "2026-11-17", [("黑白影印", 86, 1), ("膠裝", 2, 50)], "一般"),
    ("仁愛牙醫診所", "醫療", "2026-11-24", [("掛號費", 1, 150), ("部分負擔", 1, 50)], "一般"),
    ("星光桌遊館", "娛樂", "2026-12-01", [("包廂三小時", 1, 450), ("飲料", 3, 40)], "污損"),
    ("阿輝機車行", "交通", "2026-12-05", [("更換機油", 1, 250), ("補胎", 1, 100)], "污損"),
]


def font(size, kai=False):
    return ImageFont.truetype(str(FONTS / ("kaiu.ttf" if kai else "msjh.ttc")), size)


def fake_tax_id(rng):
    """刻意產生通不過統編檢查規則的號碼，避免撞到真實公司。"""
    while True:
        d = [rng.randint(0, 9) for _ in range(8)]
        s = sum(sum(divmod(a * b, 10)) for a, b in zip(d, (1, 2, 1, 2, 1, 2, 4, 1)))
        if s % 5 and (s + 1) % 5:
            return "".join(map(str, d))


def qr_pair(no, roc_date, rand, total, seller_id, items, rng):
    enc = "".join(rng.choice("ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz") for _ in range(22)) + "=="
    cells = [":".join(map(str, i)) for i in items]
    head = f"{no}{roc_date}{rand}{round(total / 1.05):08X}{total:08X}00000000{seller_id}{enc}"
    left = f"{head}:**********:{len(items)}:{len(items)}:1:{cells[0]}" + (":" if cells[1:] else "")
    right = "**" + ":".join(cells[1:])

    def make(text, version):
        q = qrcode.QRCode(version, qrcode.constants.ERROR_CORRECT_L, box_size=5, border=2)
        q.add_data(text.encode(), optimize=0)
        q.make(fit=True)
        return q

    version = make(left, 6).version  # 規格要求 V6 以上，左右大小一致
    return [make(t, version).make_image().convert("RGB") for t in (left, right)]


def code39(text):
    bars, x = [], 0
    for ch in f"*{text}*":
        for i, w in enumerate(CODE39[ch]):
            width = 5 if w == "w" else 2
            if i % 2 == 0:
                bars.append((x, width))
            x += width
        x += 2
    img = Image.new("RGB", (x, 56), "white")
    d = ImageDraw.Draw(img)
    for left, width in bars:
        d.rectangle((left, 0, left + width - 1, 55), fill="black")
    return img


def centre(d, y, text, f, width=600):
    d.text((width / 2, y), text, font=f, fill="black", anchor="mt")


def draw_einvoice(store, date, items, rng):
    total = sum(q * p for _, q, p in items)
    y, m, day = map(int, date.split("-"))
    no = "ZZ" + f"{rng.randint(10_000_000, 99_999_999)}"
    rand, seller_id = f"{rng.randint(0, 9999):04d}", fake_tax_id(rng)
    img = Image.new("RGB", (600, 1010 + 42 * len(items)), "white")
    d = ImageDraw.Draw(img)
    centre(d, 24, MARK, font(20))
    centre(d, 62, store, font(46))
    centre(d, 128, "電子發票證明聯", font(44))
    period = (m + 1) // 2 * 2
    centre(d, 190, f"{y - 1911}年{period - 1:02d}-{period:02d}月", font(52))
    centre(d, 256, f"{no[:2]}-{no[2:]}", font(52))
    d.text((36, 330), f"{date}  {rng.randint(8, 21):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}",
           font=font(26), fill="black")
    d.text((36, 366), f"隨機碼 {rand}", font=font(26), fill="black")
    d.text((564, 366), f"總計 {total}", font=font(26), fill="black", anchor="ra")
    d.text((36, 402), f"賣方 {seller_id}", font=font(26), fill="black")
    bar = code39(f"{y - 1911}{period:02d}{no}{rand}")
    img.paste(bar.resize((528, 56), Image.NEAREST), (36, 446))
    for x, q in zip((36, 310), qr_pair(no, f"{y - 1911}{m:02d}{day:02d}", rand, total, seller_id, items, rng)):
        img.paste(q.resize((254, 254), Image.NEAREST), (x, 520))
    d.line((36, 800, 564, 800), fill="black", width=2)
    d.text((36, 814), "交易明細", font=font(28), fill="black")
    for i, (name, qty, price) in enumerate(items):
        yy = 862 + 42 * i
        d.text((36, yy), name, font=font(26), fill="black")
        d.text((400, yy), f"{price} x {qty}", font=font(26), fill="black", anchor="ra")
        d.text((564, yy), f"{qty * price} TX", font=font(26), fill="black", anchor="ra")
    yy = 876 + 42 * len(items)
    d.text((36, yy), f"合計 {len(items)} 項", font=font(28), fill="black")
    d.text((564, yy), f"${total}", font=font(28), fill="black", anchor="ra")
    centre(d, yy + 60, MARK, font(20))
    return img, no, total


def draw_receipt(store, date, items, rng):
    total = sum(q * p for _, q, p in items)
    y, m, day = map(int, date.split("-"))
    img = Image.new("RGB", (600, 560 + 64 * len(items)), (253, 251, 240))
    d = ImageDraw.Draw(img)
    centre(d, 22, MARK, font(20))
    centre(d, 60, store, font(44, True))
    centre(d, 122, "免用統一發票收據", font(34, True))
    d.text((36, 190), f"中華民國 {y - 1911} 年 {m} 月 {day} 日", font=font(30, True), fill="black")
    for x, label in ((36, "品名"), (300, "數量"), (400, "單價"), (490, "金額")):
        d.text((x, 250), label, font=font(26, True), fill="black")
    d.line((36, 288, 564, 288), fill="black", width=2)
    ink = (28, 46, 130)
    for i, (name, qty, price) in enumerate(items):
        yy = 302 + 64 * i
        for x, text in ((36, name), (312, qty), (406, price), (490, qty * price)):
            d.text((x, yy + rng.randint(-4, 4)), str(text), font=font(34, True), fill=ink)
        d.line((36, yy + 52, 564, yy + 52), fill=(150, 150, 150))
    yy = 330 + 64 * len(items)
    d.text((36, yy), "合計新臺幣", font=font(32, True), fill="black")
    d.text((564, yy - 4), f"{total} 元整", font=font(40, True), fill=ink, anchor="ra")
    d.ellipse((400, yy + 70, 540, yy + 170), outline=(190, 40, 40), width=4)
    d.text((470, yy + 120), "測試章", font=font(30, True), fill=(190, 40, 40), anchor="mm")
    return img, "", total


def photograph(img, condition, rng):
    """把乾淨的票面變成像手機拍的照片。"""
    np_rng = np.random.default_rng(rng.randint(0, 2**31))
    src = np.array(img)[:, :, ::-1].copy()
    h, w = src.shape[:2]
    if condition == "污損":
        # 咖啡漬蓋住左邊 QR Code 的定位角，再加上幾道摺痕
        stain = src.copy()
        cx, cy = (95, 590) if h > 900 else (130, 250)
        cv2.ellipse(stain, (cx, cy), (92, 78), 20, 0, 360, (38, 66, 104), -1)
        src = cv2.addWeighted(cv2.GaussianBlur(stain, (0, 0), 5), 0.82, src, 0.18, 0)
        for _ in range(3):
            y0 = rng.randint(100, h - 60)
            cv2.line(src, (0, y0), (w, y0 + rng.randint(-50, 50)), (176, 176, 176), 3, cv2.LINE_AA)

    W, H = w + 220, h + 220
    desk = np.full((H, W, 3), rng.choice([(72, 96, 128), (92, 92, 88), (112, 124, 132)]), np.float32)
    desk += cv2.GaussianBlur(np_rng.normal(0, 26, (H, W, 1)).astype(np.float32), (91, 3), 0)[..., None] * 2
    tilt = {"清楚": 8, "一般": 36, "污損": 46}[condition]
    corners = np.float32([[110, 110], [110 + w, 110], [110 + w, 110 + h], [110, 110 + h]])
    corners += np.float32([[rng.randint(-tilt, tilt), rng.randint(-tilt, tilt)] for _ in range(4)])
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), corners)
    paper = cv2.warpPerspective(src, M, (W, H), flags=cv2.INTER_AREA).astype(np.float32)
    mask = cv2.warpPerspective(np.ones((h, w), np.float32), M, (W, H))[..., None]
    shadow = cv2.GaussianBlur(np.roll(mask[..., 0], (14, 12), (0, 1)), (0, 0), 14)[..., None]
    photo = desk * (1 - 0.45 * shadow) * (1 - mask) + paper * mask

    light = np.linspace(1.0, {"清楚": 0.92, "一般": 0.7, "污損": 0.6}[condition], W, dtype=np.float32)
    photo *= light[None, :, None]
    blur = {"清楚": 0.4, "一般": 0.9, "污損": 1.5}[condition]
    photo = cv2.GaussianBlur(photo, (0, 0), blur)
    photo += np_rng.normal(0, {"清楚": 2, "一般": 5, "污損": 8}[condition], photo.shape)
    return Image.fromarray(np.clip(photo, 0, 255).astype(np.uint8)[:, :, ::-1])


def main():
    rng = random.Random(17)
    OUT.mkdir(exist_ok=True)
    rows = []
    jobs = [("電子發票", draw_einvoice, r) for r in EINVOICES] + [("收據", draw_receipt, r) for r in RECEIPTS]
    for i, (kind, draw, (store, category, date, items, condition)) in enumerate(jobs, start=1):
        img, no, total = draw(store, date, items, rng)
        name = f"sample_{i:02d}.jpg"
        photograph(img, condition, rng).save(OUT / name, quality=86)
        rows.append([name, kind, condition, no, date, total, store, category])
    with open(OUT / "ground_truth.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "kind", "condition", "invoice_no", "date", "total", "seller", "category"])
        w.writerows(rows)
    print(f"已產生 {len(rows)} 張測試樣本")


if __name__ == "__main__":
    main()
