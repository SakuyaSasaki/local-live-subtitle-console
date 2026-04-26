import sys
import time
import re
import threading
import subprocess
from pathlib import Path

import gradio as gr
import sounddevice as sd
import requests


BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

subtitle_log = LOG_DIR / "subtitle_panel.txt"
summary_log = LOG_DIR / "summary_panel.txt"

process = None
reader_thread = None
running = False

subtitle_lines = []
summary_lines = []

BOX_CHARS = "─━│┃┌┐└┘┏┓┗┛╭╮╰╯├┤┬┴┼═║╔╗╚╝╠╣╦╩╬┄┅┈┉"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def reset_logs():
    global subtitle_lines, summary_lines
    subtitle_lines = []
    summary_lines = []
    subtitle_log.write_text("", encoding="utf-8")
    summary_log.write_text("", encoding="utf-8")


def clean_terminal_line(line: str) -> str:
    if not line:
        return ""

    line = ANSI_RE.sub("", line)
    line = line.rstrip("\n\r")

    stripped = line.strip()
    if not stripped:
        return ""

    if all(ch in BOX_CHARS or ch.isspace() for ch in stripped):
        return ""

    stripped = stripped.strip(BOX_CHARS).strip()
    stripped = re.sub(r"[─━═]{3,}", "", stripped).strip()
    stripped = stripped.replace("│", "").replace("┃", "").strip()
    stripped = re.sub(r"\s{4,}", "  ", stripped)

    return stripped


def is_noise_line(line: str) -> bool:
    noise_keywords = [
        "RuntimeWarning",
        "divide by zero",
        "overflow encountered",
        "invalid value encountered",
        "mel_spec",
        "warnings.warn",
        "feature_extractor.py",
        "resource_tracker",
        "leaked semaphore",
        "multiprocessing/resource_tracker.py",
        "urllib3",
        "NotOpenSSLWarning",
    ]
    return any(k in line for k in noise_keywords)


def append_subtitle(line: str):
    global subtitle_lines
    line = line.rstrip()
    if not line:
        return
    subtitle_lines.append(line)
    subtitle_lines = subtitle_lines[-400:]
    subtitle_log.write_text("\n".join(subtitle_lines), encoding="utf-8")


def append_summary(line: str):
    global summary_lines
    line = line.rstrip()
    if not line:
        return
    summary_lines.append(line)
    summary_lines = summary_lines[-400:]
    summary_log.write_text("\n".join(summary_lines), encoding="utf-8")


def get_subtitle_text():
    if subtitle_log.exists():
        return subtitle_log.read_text(encoding="utf-8")
    return ""


def get_summary_text():
    if summary_log.exists():
        return summary_log.read_text(encoding="utf-8")
    return ""


def get_ollama_models():
    try:
        result = subprocess.run(
            ["ollama", "list"],
            capture_output=True,
            text=True,
            timeout=10,
        )

        models = []
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line or line.startswith("NAME"):
                continue

            name = line.split()[0]
            if name:
                models.append(name)

        if models:
            return models

    except Exception:
        pass

    return ["qwen2.5:7b", "qwen3:8b", "gemma4:e4b", "gemma3:4b"]


def refresh_ollama_models():
    models = get_ollama_models()
    default = models[0] if models else ""
    return gr.update(choices=models, value=default)


LANGUAGE_CHOICES = [
    ("自動 Auto", "auto"),
    ("中文 Chinese", "zh"),
    ("英文 English", "en"),
    ("日文 Japanese", "ja"),
    ("韓文 Korean", "ko"),
]

TRANSLATE_CHOICES = [
    ("不翻譯 None", "none"),
    ("繁體中文 Chinese", "zh"),
    ("英文 English", "en"),
    ("日文 Japanese", "ja"),
    ("韓文 Korean", "ko"),
]


def list_audio_devices():
    devices = sd.query_devices()
    result = []

    for i, d in enumerate(devices):
        max_in = d.get("max_input_channels", 0)
        max_out = d.get("max_output_channels", 0)
        name = d.get("name", "")
        if max_in > 0:
            result.append(f"{i}: {name} | input={max_in} | output={max_out}")

    return result


def read_process_output(proc):
    global running

    in_summary = False
    in_subtitle_block = False

    try:
        for raw in iter(proc.stdout.readline, ""):
            if not raw:
                break

            line = clean_terminal_line(raw)

            if not line:
                continue

            if is_noise_line(line):
                continue

            if "Live Subtitle 啟動" in line:
                append_subtitle("【系統】Live Subtitle 啟動")
                continue

            if "開始聆聽" in line:
                append_subtitle("【系統】開始聆聽")
                continue

            if "已停止" in line:
                append_subtitle("【系統】已停止")
                continue

            if "摘要中" in line or "正在整理剛剛的內容" in line:
                in_summary = True
                in_subtitle_block = False
                append_summary("━━━━━━━━━━━━━━━━━━━━")
                append_summary("【摘要中】正在整理剛剛的內容...")
                continue

            if "剛剛內容摘要" in line:
                in_summary = True
                in_subtitle_block = False
                append_summary("━━━━━━━━━━━━━━━━━━━━")
                append_summary(line)
                continue

            if "| lang=" in line and "| prob=" in line:
                in_summary = False
                in_subtitle_block = True
                append_subtitle("")
                append_subtitle("━━━━━━━━━━━━━━━━━━━━")
                append_subtitle(line)
                continue

            if "[原文]" in line:
                in_subtitle_block = True
                append_subtitle("")
                append_subtitle("【原文】")
                continue

            if "[繁體中文]" in line or "[英文]" in line or "[日文]" in line or "[韓文]" in line:
                in_subtitle_block = True
                append_subtitle("")
                append_subtitle(line.replace("[", "【").replace("]", "】"))
                continue

            if in_summary:
                append_summary(line)
            else:
                if line.startswith("ASR 模型") or line.startswith("語言") or line.startswith("Ollama") or line.startswith("翻譯") or line.startswith("摘要"):
                    append_subtitle(f"【設定】{line}")
                elif in_subtitle_block:
                    append_subtitle(line)
                elif "Ollama 翻譯失敗" in line or "Ollama 摘要失敗" in line:
                    append_subtitle(f"【警告】{line}")

    except Exception as e:
        append_subtitle(f"【系統錯誤】讀取後台輸出失敗：{e}")

    running = False


def start_engine(
    device_text,
    language,
    whisper_model,
    ollama_model,
    translate_to,
    chunk_seconds,
    summary_interval,
):
    global process, reader_thread, running

    if running and process is not None and process.poll() is None:
        return "已經在執行中。", get_subtitle_text(), get_summary_text()

    reset_logs()

    try:
        device_id = int(device_text.split(":")[0])
    except Exception:
        return "請先選擇正確的音訊輸入裝置。", "", ""

    cmd = [
        sys.executable,
        "-u",
        str(BASE_DIR / "live_subtitle.py"),
        "--device", str(device_id),
        "--language", language,
        "--model", whisper_model,
        "--chunk-seconds", str(chunk_seconds),
    ]

    if ollama_model and str(ollama_model).strip():
        cmd += ["--ollama", str(ollama_model).strip()]

    if translate_to != "none":
        cmd += ["--translate-to", translate_to]

    if int(summary_interval) > 0:
        cmd += ["--summary-interval", str(int(summary_interval))]

    append_subtitle("【系統】啟動字幕服務")
    append_subtitle("【指令】" + " ".join(cmd))

    try:
        process = subprocess.Popen(
            cmd,
            cwd=str(BASE_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
    except Exception as e:
        return f"啟動失敗：{e}", get_subtitle_text(), get_summary_text()

    running = True

    reader_thread = threading.Thread(
        target=read_process_output,
        args=(process,),
        daemon=True,
    )
    reader_thread.start()

    return "已啟動。", get_subtitle_text(), get_summary_text()


def stop_engine():
    global process, running

    if process is None or process.poll() is not None:
        running = False
        append_subtitle("【系統】目前沒有執行中的字幕服務。")
        return "目前沒有執行中的字幕服務。", get_subtitle_text(), get_summary_text()

    try:
        process.terminate()
        time.sleep(1)

        if process.poll() is None:
            process.kill()

    except Exception as e:
        return f"停止失敗：{e}", get_subtitle_text(), get_summary_text()

    running = False
    append_subtitle("【系統】已停止字幕服務。")

    return "已停止。", get_subtitle_text(), get_summary_text()


def restart_engine(
    device_text,
    language,
    whisper_model,
    ollama_model,
    translate_to,
    chunk_seconds,
    summary_interval,
):
    stop_engine()
    time.sleep(1)
    return start_engine(
        device_text,
        language,
        whisper_model,
        ollama_model,
        translate_to,
        chunk_seconds,
        summary_interval,
    )


def manual_full_summary(ollama_model):
    text = get_subtitle_text().strip()

    if not text:
        return "目前沒有字幕內容可以總結。"

    if not ollama_model or not str(ollama_model).strip():
        return "請先輸入或選擇 Ollama 模型名稱。"

    prompt = f"""
你是一位專業會議紀錄整理員。

請根據下面完整字幕內容，整理成繁體中文會議摘要。

請輸出：
1. 會議/影片主題
2. 重點整理
3. 提到的問題
4. 提到的風險
5. 後續待辦事項
6. 一句話總結

要求：
- 使用繁體中文
- 不要加入原文沒有的內容
- 不要逐字翻譯
- 條列清楚

字幕內容：
{text}

完整摘要：
"""

    try:
        r = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": str(ollama_model).strip(),
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.2,
                    "num_predict": 1024,
                },
            },
            timeout=180,
        )
        r.raise_for_status()
        result = r.json().get("response", "").strip()

        append_summary("")
        append_summary("━━━━━━━━━━━━━━━━━━━━")
        append_summary("【手動完整摘要】")
        append_summary(result)

        return get_summary_text()

    except Exception as e:
        return f"完整摘要失敗：{e}"


def clear_panels():
    reset_logs()
    return "已清空畫面。", "", ""


def refresh_panels():
    return get_subtitle_text(), get_summary_text()


reset_logs()

devices = list_audio_devices()
ollama_models = get_ollama_models()
default_ollama_model = ollama_models[0] if ollama_models else ""

default_device = ""
for d in devices:
    if "BlackHole" in d:
        default_device = d
        break

if not default_device and devices:
    default_device = devices[0]


with gr.Blocks(title="Live Subtitle 控制台") as demo:
    gr.Markdown("# Live Subtitle 本機控制台")
    gr.Markdown("控制後台 `live_subtitle.py`，右側顯示即時字幕與摘要。")

    with gr.Row():
        with gr.Column(scale=1):
            device = gr.Dropdown(
                choices=devices,
                value=default_device,
                label="音訊輸入裝置",
                info="選擇要讓程式聽哪個聲音來源。若要辨識電腦播放的聲音，通常選 BlackHole 2ch；若要辨識自己說話，選 MacBook 麥克風。",
            )

            language = gr.Dropdown(
                choices=LANGUAGE_CHOICES,
                value="ko",
                label="辨識語言",
                info="指定 Whisper 要辨識的語言。選 auto 會自動判斷，但準確度與速度可能不如直接指定中文、英文、日文或韓文。",
            )

            whisper_model = gr.Dropdown(
                choices=["base", "small", "medium", "large-v3-turbo", "large-v3"],
                value="small",
                label="Whisper 模型",
                info="語音辨識模型。base 最快但較不準；small 速度與品質平衡；medium 較準但較慢；large-v3-turbo 品質較好且速度尚可；large-v3 最準但最慢。",
            )

            with gr.Row():
                ollama_model = gr.Dropdown(
                    choices=ollama_models,
                    value=default_ollama_model,
                    label="Ollama 模型",
                    allow_custom_value=True,
                    info="用來翻譯字幕與產生摘要的本機 LLM 模型。建議翻譯用 qwen2.5:7b 或 qwen3:8b；小模型速度快但翻譯可能較不穩。",
                )
                refresh_ollama_btn = gr.Button("重新讀取模型")

            translate_to = gr.Dropdown(
                choices=TRANSLATE_CHOICES,
                value="zh",
                label="翻譯目標",
                info="選擇字幕要不要翻譯，以及要翻成哪種語言。none 表示只顯示 Whisper 辨識原文，不經過 Ollama 翻譯。",
            )

            chunk_seconds = gr.Slider(
                minimum=2,
                maximum=10,
                value=4,
                step=1,
                label="字幕切片秒數",
                info="每次擷取幾秒音訊送去辨識。數字越小越即時，但句子較破碎；數字越大越完整，但延遲較高。建議 3～5 秒。",
            )

            summary_interval = gr.Slider(
                minimum=0,
                maximum=600,
                value=60,
                step=30,
                label="自動摘要間隔秒數，0 = 關閉",
                info="每隔幾秒把最近字幕整理成摘要。0 表示關閉。建議會議或影片使用 60～180 秒。",
            )

            with gr.Row():
                start_btn = gr.Button("開始", variant="primary")
                stop_btn = gr.Button("停止")

            restart_btn = gr.Button("套用設定並重啟")
            full_summary_btn = gr.Button("輸出目前完整摘要")
            clear_btn = gr.Button("清空畫面")

            status = gr.Textbox(
                label="狀態",
                value="尚未啟動",
                info="顯示目前字幕服務是否啟動、停止或發生錯誤。",
            )

        with gr.Column(scale=2):
            subtitle_panel = gr.Textbox(
                label="即時字幕",
                lines=26,
                autoscroll=True,
                show_copy_button=True,
            )

            summary_panel = gr.Textbox(
                label="1 分鐘總結 / 摘要",
                lines=16,
                autoscroll=True,
                show_copy_button=True,
            )

    refresh_ollama_btn.click(
        refresh_ollama_models,
        inputs=[],
        outputs=[ollama_model],
    )

    start_btn.click(
        start_engine,
        inputs=[
            device,
            language,
            whisper_model,
            ollama_model,
            translate_to,
            chunk_seconds,
            summary_interval,
        ],
        outputs=[status, subtitle_panel, summary_panel],
    )

    stop_btn.click(
        stop_engine,
        inputs=[],
        outputs=[status, subtitle_panel, summary_panel],
    )

    restart_btn.click(
        restart_engine,
        inputs=[
            device,
            language,
            whisper_model,
            ollama_model,
            translate_to,
            chunk_seconds,
            summary_interval,
        ],
        outputs=[status, subtitle_panel, summary_panel],
    )

    full_summary_btn.click(
        manual_full_summary,
        inputs=[ollama_model],
        outputs=[summary_panel],
    )

    clear_btn.click(
        clear_panels,
        inputs=[],
        outputs=[status, subtitle_panel, summary_panel],
    )

    timer = gr.Timer(1)
    timer.tick(
        refresh_panels,
        inputs=[],
        outputs=[subtitle_panel, summary_panel],
    )


if __name__ == "__main__":
    demo.launch(
        server_name="127.0.0.1",
        server_port=7860,
        inbrowser=True,
    )
