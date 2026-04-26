import argparse
import queue
import sys
import time
import wave
import tempfile
import requests
import numpy as np
import sounddevice as sd

from faster_whisper import WhisperModel
from rich.console import Console
from rich.panel import Panel


console = Console()
audio_q = queue.Queue()


SUPPORTED_LANGS = {
    "auto": None,
    "zh": "zh",
    "en": "en",
    "ja": "ja",
    "ko": "ko",
}


def list_devices():
    devices = sd.query_devices()
    console.print("\n[bold cyan]可用音訊裝置：[/bold cyan]\n")
    for i, d in enumerate(devices):
        max_in = d.get("max_input_channels", 0)
        max_out = d.get("max_output_channels", 0)
        console.print(f"[{i}] {d['name']} | input={max_in} | output={max_out}")


def audio_callback(indata, frames, time_info, status):
    if status:
        print(status, file=sys.stderr)
    audio_q.put(indata.copy())


def save_wav(path, audio, sample_rate):
    audio = np.clip(audio, -1.0, 1.0)
    audio_int16 = (audio * 32767).astype(np.int16)

    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_int16.tobytes())


def contains_korean(text):
    return any("\uac00" <= ch <= "\ud7a3" for ch in text)


def ollama_polish(text, model, target_lang=None):
    if not model:
        return text

    target_name_map = {
        "zh": "繁體中文",
        "en": "英文",
        "ja": "日文",
        "ko": "韓文",
    }

    if target_lang in target_name_map:
        target_name = target_name_map[target_lang]
        prompt = f"""
你是專業即時口譯字幕系統。

任務：
把「輸入文字」翻譯成「{target_name}」。

嚴格規則：
1. 最終輸出只能是{target_name}。
2. 不可以保留原文。
3. 不可以解釋。
4. 不可以加註解。
5. 不可以說「以下是翻譯」。
6. 如果輸入已經是{target_name}，請只修正錯字、標點與斷句。
7. 請輸出自然、口語、適合字幕顯示的句子。

輸入文字：
{text}

{target_name}字幕：
"""
    else:
        prompt = f"""
你是即時字幕整理系統。

任務：
修正下面文字的錯字、標點與斷句。
請保留原本語言，不要翻譯。
只能輸出整理後的字幕，不要解釋。

輸入文字：
{text}

整理後字幕：
"""

    try:
        r = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0,
                    "top_p": 0.8,
                    "num_predict": 256,
                },
            },
            timeout=60,
        )
        r.raise_for_status()
        result = r.json().get("response", "").strip()

        if not result:
            return text

        if target_lang == "zh" and contains_korean(result):
            retry_prompt = f"""
你剛才沒有完成翻譯。

請把下面文字完整翻譯成繁體中文。
只能輸出繁體中文。
不可保留任何韓文、日文、英文原文。
不可解釋。

原文：
{text}

繁體中文：
"""
            r2 = requests.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": model,
                    "prompt": retry_prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0,
                        "top_p": 0.8,
                        "num_predict": 256,
                    },
                },
                timeout=60,
            )
            r2.raise_for_status()
            result2 = r2.json().get("response", "").strip()
            if result2:
                return result2

        return result

    except Exception as e:
        console.print(f"[yellow]Ollama 翻譯失敗，使用原始字幕：{e}[/yellow]")
        return text


def ollama_summarize(text, model):
    if not model or not text.strip():
        return ""

    prompt = f"""
你是一位專業會議紀錄整理員。

請根據下面的即時字幕內容，整理成繁體中文摘要。

請輸出：
1. 目前主題
2. 重點整理
3. 提到的問題或風險
4. 後續可能需要注意的事項

要求：
- 使用繁體中文
- 不要逐字翻譯
- 不要加入原文沒有的內容
- 如果內容很少，請簡短摘要即可

即時字幕內容：
{text}

繁體中文摘要：
"""

    try:
        r = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.2,
                    "top_p": 0.9,
                    "num_predict": 512,
                },
            },
            timeout=120,
        )
        r.raise_for_status()
        return r.json().get("response", "").strip()
    except Exception as e:
        console.print(f"[yellow]Ollama 摘要失敗：{e}[/yellow]")
        return ""


def rms(audio):
    if len(audio) == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(audio))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--list-devices", action="store_true", help="列出音訊裝置")
    parser.add_argument("--device", type=int, default=None, help="輸入裝置編號")
    parser.add_argument("--model", default="small", help="Whisper 模型，例如 small / large-v3-turbo")
    parser.add_argument(
        "--language",
        default="auto",
        choices=["auto", "zh", "en", "ja", "ko"],
        help="語音語言：auto/zh/en/ja/ko",
    )
    parser.add_argument(
        "--ollama",
        default="",
        help="Ollama 模型名稱，例如 gemma4:e4b、qwen2.5:7b。空白則不用 Ollama",
    )
    parser.add_argument(
        "--translate-to",
        default="none",
        choices=["none", "zh", "en", "ja", "ko"],
        help="是否用 Ollama 翻譯成指定語言",
    )
    parser.add_argument(
        "--summary-interval",
        type=int,
        default=0,
        help="每隔幾秒總結一次剛剛內容。0 表示不啟用，例如 180 = 每 3 分鐘總結一次",
    )
    parser.add_argument(
        "--summary-model",
        default="",
        help="摘要用 Ollama 模型。空白時使用 --ollama 的模型",
    )
    parser.add_argument("--sample-rate", type=int, default=16000)
    parser.add_argument("--chunk-seconds", type=float, default=5.0)
    parser.add_argument("--silence-threshold", type=float, default=0.008)
    parser.add_argument("--min-speech-seconds", type=float, default=1.0)
    args = parser.parse_args()

    if args.list_devices:
        list_devices()
        return

    whisper_lang = SUPPORTED_LANGS[args.language]

    console.print(
        Panel.fit(
            f"[bold green]Live Subtitle 啟動[/bold green]\n"
            f"ASR 模型：{args.model}\n"
            f"語言：{args.language}\n"
            f"Ollama：{args.ollama or '未使用'}\n"
            f"翻譯：{args.translate_to}\n"
            f"摘要：{'每 ' + str(args.summary_interval) + ' 秒' if args.summary_interval > 0 else '未啟用'}\n"
            f"輸入裝置：{args.device if args.device is not None else '系統預設'}",
            title="設定",
        )
    )

    console.print("[cyan]載入 Whisper 模型中，第一次會比較久...[/cyan]")

    model = WhisperModel(
        args.model,
        device="cpu",
        compute_type="int8",
    )

    console.print("[bold green]開始聆聽。按 Ctrl+C 停止。[/bold green]")

    buffer = []
    sample_rate = args.sample_rate
    blocksize = int(sample_rate * 0.5)
    last_output = ""

    transcript_buffer = []
    last_summary_time = time.time()
    summary_model = args.summary_model or args.ollama

    try:
        with sd.InputStream(
            samplerate=sample_rate,
            channels=1,
            dtype="float32",
            device=args.device,
            blocksize=blocksize,
            callback=audio_callback,
        ):
            while True:
                block = audio_q.get()
                mono = block[:, 0]
                buffer.append(mono)

                audio = np.concatenate(buffer)
                duration = len(audio) / sample_rate

                if duration < args.chunk_seconds:
                    continue

                level = rms(audio)

                if level < args.silence_threshold:
                    buffer.clear()
                    continue

                if duration < args.min_speech_seconds:
                    buffer.clear()
                    continue

                with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
                    save_wav(tmp.name, audio, sample_rate)

                    segments, info = model.transcribe(
                        tmp.name,
                        language=whisper_lang,
                        beam_size=5,
                        vad_filter=True,
                        condition_on_previous_text=False,
                    )

                    text = "".join(seg.text for seg in segments).strip()

                buffer.clear()

                if not text:
                    continue

                if text == last_output:
                    continue

                last_output = text

                lang = getattr(info, "language", "unknown")
                prob = getattr(info, "language_probability", 0)

                if args.ollama:
                    final_text = ollama_polish(
                        text,
                        model=args.ollama,
                        target_lang=args.translate_to,
                    )
                else:
                    final_text = text

                transcript_buffer.append(final_text)

                timestamp = time.strftime("%H:%M:%S")

                display_text = final_text

                target_label_map = {
                    "zh": "繁體中文",
                    "en": "英文",
                    "ja": "日文",
                    "ko": "韓文",
                }

                if args.translate_to in target_label_map and final_text != text:
                    display_text = f"[原文]\n{text}\n\n[{target_label_map[args.translate_to]}]\n{final_text}"

                console.print(
                    Panel(
                        display_text,
                        title=f"{timestamp} | lang={lang} | prob={prob:.2f}",
                        border_style="green",
                    )
                )

                if args.summary_interval > 0 and summary_model:
                    now = time.time()

                    if now - last_summary_time >= args.summary_interval and transcript_buffer:
                        recent_text = "\n".join(transcript_buffer)

                        console.print(
                            Panel(
                                "正在整理剛剛的內容...",
                                title="摘要中",
                                border_style="yellow",
                            )
                        )

                        summary = ollama_summarize(recent_text, summary_model)

                        if summary:
                            console.print(
                                Panel(
                                    summary,
                                    title=f"{time.strftime('%H:%M:%S')} | 剛剛內容摘要",
                                    border_style="cyan",
                                )
                            )

                        transcript_buffer.clear()
                        last_summary_time = now

    except KeyboardInterrupt:
        console.print("\n[bold yellow]已停止。[/bold yellow]")


if __name__ == "__main__":
    main()
