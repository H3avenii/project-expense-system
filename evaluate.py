"""用 20 張測試樣本比較三種做法：只用 QR Code、只用 AI、兩者合併。

AI 對模糊照片的回答每次不一定相同，所以每張測 3 次，分數以 60 次計算。

執行：python evaluate.py          （重新呼叫 API，會產生費用）
      python evaluate.py --cached （沿用上次的回應，只重算分數）
"""
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image

import ai
import pipeline
import qr

HERE = Path(__file__).parent
RAW = HERE / "results" / "raw.json"
FIELDS = ["invoice_no", "date", "total", "category"]
RUNS = 3
METHODS = ["只用 QR Code", "只用 AI", "QR Code＋AI"]


def collect(truth):
    rows = []
    for run, t in ((r, t) for r in range(1, RUNS + 1) for t in truth):
        image = Image.open(HERE / "samples" / t["file"])
        row = {"run": run, "file": t["file"], "qr": qr.read(image), "ai": None, "error": None}
        try:
            row["ai"] = ai.read(image)  # 只送圖片，不送檔名或標準答案
        except ai.AIError as e:
            row["error"] = str(e)
        rows.append(row)
        print(run, t["file"], "QR" if row["qr"] else "--", row["error"] or row["ai"]["fields"], flush=True)
    RAW.parent.mkdir(exist_ok=True)
    RAW.write_text(json.dumps(
        {"model": ai.model_name(), "time": datetime.now().isoformat(timespec="seconds"), "rows": rows},
        ensure_ascii=False, indent=1), encoding="utf-8")


def score(truth, raw):
    """回傳 {做法: {欄位: [答對, 總數]}} 與每一個錯誤。"""
    table = {m: {f: [0, 0] for f in FIELDS} for m in METHODS}
    errors = []
    answers = {t["file"]: t for t in truth}
    for row in raw["rows"]:
        t = answers[row["file"]]
        ai_fields = row["ai"]["fields"] if row["ai"] else None
        outputs = [row["qr"] or {}, ai_fields or {}, pipeline.merge(row["qr"], ai_fields)]
        for method, out in zip(METHODS, outputs):
            for f in FIELDS:
                if f == "invoice_no" and not t[f]:
                    continue  # 收據沒有發票號碼，不列入計分
                want = int(t[f]) if f == "total" else t[f]
                cell = table[method][f]
                cell[1] += 1
                if out.get(f) == want:
                    cell[0] += 1
                elif method != METHODS[0]:
                    errors.append([row["run"], t["file"], t["condition"], method, f, want, out.get(f)])
    return table, errors


def main():
    with open(HERE / "samples" / "ground_truth.csv", encoding="utf-8-sig") as f:
        truth = list(csv.DictReader(f))
    if "--cached" not in sys.argv:
        collect(truth)
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    table, errors = score(truth, raw)
    # 系統說「已核對」的真的可信嗎？計算兩種狀態各有幾張四個欄位全對
    review = {"已核對": [0, 0], "待確認": [0, 0]}
    wrong = {(e[0], e[1]) for e in errors if e[3] == METHODS[2]}
    for row in raw["rows"]:
        status = pipeline.merge(row["qr"], row["ai"]["fields"] if row["ai"] else None)["status"]
        review[status][1] += 1
        review[status][0] += (row["run"], row["file"]) not in wrong
    done = [r["ai"] for r in raw["rows"] if r["ai"]]
    summary = {
        "model": raw["model"], "time": raw["time"], "samples": len(truth), "runs": RUNS, "ai_calls_ok": len(done),
        "avg_seconds": round(sum(r["seconds"] for r in done) / max(len(done), 1), 2),
        "input_tokens": sum(r["input_tokens"] for r in done),
        "output_tokens": sum(r["output_tokens"] for r in done),
        "accuracy": table, "review": review, "errors": errors,
    }
    (HERE / "results" / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
