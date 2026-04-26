# Troubleshooting / 常見問題

## BlackHole 沒有出現

```bash
brew list --cask blackhole-2ch
```

如果已安裝但沒有出現在音訊裝置，請重新啟動 macOS。

## 沒有字幕輸出

請確認 macOS 輸出是多重輸出裝置，且工具輸入裝置選 BlackHole 2ch。

## Ollama 模型沒有出現在選單

```bash
ollama list
ollama pull qwen2.5:7b
```

## Gradio / huggingface_hub 錯誤

```bash
pip uninstall -y gradio huggingface_hub
pip install "huggingface_hub==0.25.2" "gradio==4.44.1"
```
