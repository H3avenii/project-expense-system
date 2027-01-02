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

## 安裝與執行（WSL，需要 Python 3.12）

1. 還沒有 WSL 的話，用系統管理員身分開啟 PowerShell，執行下面的指令，裝好後重新開機，再依畫面設定 Linux 帳號密碼。已經有 WSL 就跳過這步。

   ```powershell
   wsl --install -d Ubuntu-24.04
   ```

   接下來的步驟都在 Ubuntu 終端機執行。

2. 安裝 Python 3.12 和 Git：

   ```bash
   sudo apt update
   sudo apt install -y python3.12 python3.12-venv git
   ```

   Ubuntu 22.04 內建的是 Python 3.10，會出現「Unable to locate package python3.12」。先加入套件來源，再重新執行上面的安裝指令：

   ```bash
   sudo apt install -y software-properties-common
   sudo add-apt-repository -y ppa:deadsnakes/ppa
   ```

3. 下載專案。請放在 Linux 的家目錄（`~`），不要放在 `/mnt/c` 底下，否則讀寫會很慢：

   ```bash
   cd ~
   git clone https://github.com/H3avenii/project-expense-system.git
   cd project-expense-system
   ```

4. 建立虛擬環境並安裝套件。Windows 建立的 `.venv` 不能在 WSL 使用，要重新建立：

   ```bash
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

5. 用 `nano .env` 建立設定檔，填入自己的 OpenAI API 金鑰，再按 `Ctrl+O`、`Enter` 存檔，`Ctrl+X` 離開：

   ```
   OPENAI_API_KEY=你的金鑰
   ```

6. 啟動系統，在 Windows 的瀏覽器開啟 http://localhost:8501：

   ```bash
   .venv/bin/python -m streamlit run app.py
   ```

   要停止時，在終端機按 `Ctrl+C`。

### WSL 常見問題

| 狀況 | 處理方式 |
|---|---|
| `ensurepip is not available` | 缺少 `python3.12-venv`，重做步驟 2，刪掉 `.venv` 後再做步驟 4 |
| `Port 8501 is not available` | 已經有一個系統在執行，先關掉它，或在啟動指令後面加上 `--server.port 8502` |
| 瀏覽器沒有自動開啟 | 正常，自己在 Windows 的瀏覽器輸入網址即可 |
| 瀏覽器連不上 localhost | 在 PowerShell 執行 `wsl --shutdown`，重新開啟 Ubuntu 再啟動系統 |
| 想從 Windows 檔案總管開啟專案 | 在專案資料夾執行 `explorer.exe .` |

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
