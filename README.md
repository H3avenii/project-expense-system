# 專案經費管理系統

拍下發票，系統自動辨識、分類，並記到指定的專案；同時控管預算、防止重複報帳。

## 安裝與執行（Windows，需要 Python 3.12）

1. 把壓縮檔解壓縮到**短的路徑**，例如 `C:\expense`。
   路徑太長時 Windows 無法載入套件，會出現「DLL load failed … 檔名或副檔名太長」。這時把整個資料夾換到短路徑，刪掉裡面的 `.venv`，再從步驟 2 重做。

2. 在「系統原始碼」資料夾開啟 PowerShell，執行：

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. 把 `.env.example` 複製成 `.env`，填入自己的 OpenAI API 金鑰。**不要把 `.env` 傳給別人或放進繳交檔案。**

4. 啟動系統，瀏覽器會開啟 http://localhost:8501：

   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run app.py
   ```

沒有金鑰也能執行，但只能讀取有 QR Code 的電子發票，分類要自己選。

## 檔案說明

| 檔案 | 用途 |
|---|---|
| `app.py` | 網頁介面（Streamlit） |
| `pipeline.py` | 整合 QR Code 與 AI 的結果、互相核對 |
| `qr.py` | 解析電子發票 QR Code（依財政部規格 1.9 版） |
| `ai.py` | 呼叫 ChatGPT API 看圖與分類 |
| `store.py` | 資料庫（SQLite）與 Excel 匯出 |
| `test_ledger.py` | 自動測試：`python -m unittest -v` |
| `make_samples.py` | 產生測試樣本與標準答案 |
| `evaluate.py` | 準確率測試（會呼叫 API、產生少量費用） |
| `samples/` | 20 張測試樣本，店家與號碼全部虛構，不是真實發票 |
| `results/` | 測試結果與匯出的 Excel；`real_summary.json` 是 3 張真實發票的結果（不含照片與號碼） |
| `screenshots/` | 系統實際執行的截圖 |

## 注意事項

- 發票照片會傳送到 OpenAI 進行辨識；含有個人資料的單據請先評估是否適合上傳。
- QR Code 內的「加密驗證資訊」需要營業人的金鑰才能驗證，所以本系統不能判斷發票真偽。
