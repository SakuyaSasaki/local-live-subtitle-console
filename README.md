# Local Live Subtitle Console 本機即時字幕控制台

English version: [README.en.md](README.en.md)

這是一個 macOS 本機 AI 即時字幕工具的個人筆記專案。

本專案不是商業產品，也不是正式發布用的軟體。  
這只是我基於開源工具，整理出來的一套本機語音轉字幕、翻譯與摘要流程，主要用途是作為個人學習、測試與技術筆記。

本專案主要使用：

- BlackHole：macOS 系統聲音擷取與音訊路由
- faster-whisper：本機語音辨識
- Ollama：本機 LLM 翻譯與摘要
- Gradio：本機 Web 控制台介面
- Python：整合音訊擷取、字幕輸出與摘要流程

---

## 快速開始

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python check_env.py
python start.py
```

瀏覽器會開啟：

```text
http://127.0.0.1:7860
```

---

## 半自動安裝

```bash
bash scripts/setup_mac.sh
```

---

## 隱私提醒

請不要上傳 logs、recordings、逐字稿、摘要內容、會議錄音或任何私人資料。
