# macOS 安裝與設定筆記

這份文件記錄本機 AI 即時字幕工具在 macOS 上的安裝與設定流程。

## 架構

```text
macOS 系統聲音 / 麥克風
        ↓
BlackHole / Audio MIDI Setup
        ↓
Python sounddevice
        ↓
faster-whisper 語音辨識
        ↓
Ollama 本機 LLM 翻譯 / 摘要
        ↓
Gradio Web 控制台
        ↓
即時字幕 + 定時摘要
```

## 啟動

```bash
python start.py
```
