#!/usr/bin/env python3
import importlib.util
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError


ROOT = Path(__file__).resolve().parent

REQUIRED_FILES = [
    "start.py",
    "web_control.py",
    "live_subtitle.py",
    "requirements.txt",
]

PYTHON_PACKAGES = [
    "gradio",
    "sounddevice",
    "numpy",
    "requests",
    "faster_whisper",
    "rich",
]

PIP_INSTALL_NAMES = {
    "faster_whisper": "faster-whisper",
}

RECOMMENDED_OLLAMA_MODEL = "qwen2.5:7b"


def ok(msg):
    print(f"✅ {msg}")


def warn(msg):
    print(f"⚠️  {msg}")


def fail(msg):
    print(f"❌ {msg}")


def section(title):
    print()
    print("=" * 60)
    print(title)
    print("=" * 60)


def ask_yes_no(question, default=False):
    suffix = "[Y/n]" if default else "[y/N]"
    ans = input(f"{question} {suffix} ").strip().lower()
    if not ans:
        return default
    return ans in ("y", "yes")


def run(cmd, timeout=120, show=False):
    try:
        if show:
            return subprocess.run(cmd, timeout=timeout)
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        return e


def check_python():
    section("Python")
    print(f"Python: {sys.version.split()[0]}")
    print(f"Executable: {sys.executable}")
    version = sys.version_info
    if version.major == 3 and version.minor >= 9:
        ok("Python 版本可用")
        return True
    fail("建議使用 Python 3.9 以上")
    return False


def check_project_files():
    section("Project Files / 專案檔案")
    missing = []
    for f in REQUIRED_FILES:
        path = ROOT / f
        if path.exists():
            ok(f"{f} 存在")
        else:
            fail(f"{f} 不存在")
            missing.append(f)
    return missing


def check_python_packages():
    section("Python Packages / Python 套件")
    missing = []
    for pkg in PYTHON_PACKAGES:
        if importlib.util.find_spec(pkg) is not None:
            ok(f"{pkg} 已安裝")
        else:
            fail(f"{pkg} 未安裝")
            missing.append(pkg)
    return missing


def check_audio_devices():
    section("Audio Devices / 音訊裝置")
    status = {
        "sounddevice_ok": False,
        "has_input": False,
        "has_blackhole": False,
        "devices": [],
    }

    try:
        import sounddevice as sd
        status["sounddevice_ok"] = True
        devices = sd.query_devices()

        for i, d in enumerate(devices):
            name = d.get("name", "")
            max_in = d.get("max_input_channels", 0)
            max_out = d.get("max_output_channels", 0)
            status["devices"].append({"index": i, "name": name, "input": max_in, "output": max_out})

            if max_in > 0:
                status["has_input"] = True
            if "BlackHole" in name:
                status["has_blackhole"] = True

            print(f"[{i}] {name} | input={max_in} | output={max_out}")

        if status["has_input"]:
            ok("找到可用的輸入音訊裝置")
        else:
            fail("沒有找到任何輸入音訊裝置")

        if status["has_blackhole"]:
            ok("找到 BlackHole 音訊裝置")
        else:
            warn("沒有找到 BlackHole。若要擷取 macOS 系統聲音，需要安裝 BlackHole 2ch。")

    except Exception as e:
        fail(f"音訊裝置檢查失敗：{e}")

    return status


def check_homebrew():
    section("Homebrew")
    status = {"installed": False, "path": ""}
    brew = shutil.which("brew")
    if not brew:
        warn("找不到 Homebrew")
        print("若要用指令安裝 BlackHole，建議先安裝 Homebrew：")
        print('/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')
        return status
    status["installed"] = True
    status["path"] = brew
    ok(f"Homebrew 已安裝：{brew}")
    return status


def check_blackhole_cask():
    section("BlackHole via Homebrew")
    status = {"installed_by_brew": False}
    brew = shutil.which("brew")
    if not brew:
        warn("沒有 Homebrew，略過 brew cask 檢查")
        return status
    result = run(["brew", "list", "--cask", "blackhole-2ch"], timeout=15)
    if isinstance(result, Exception):
        warn(f"無法檢查 blackhole-2ch：{result}")
        return status
    if result.returncode == 0:
        status["installed_by_brew"] = True
        ok("blackhole-2ch 已透過 Homebrew 安裝")
    else:
        warn("blackhole-2ch 尚未透過 Homebrew 安裝")
    return status


def check_ollama():
    section("Ollama")
    status = {"cli": False, "api": False, "models": []}
    ollama_path = shutil.which("ollama")
    if not ollama_path:
        fail("找不到 ollama CLI")
        print("請先安裝 Ollama：")
        print("https://ollama.com/download/mac")
        return status
    status["cli"] = True
    ok(f"ollama CLI：{ollama_path}")

    result = run(["ollama", "list"], timeout=15)
    if isinstance(result, Exception):
        fail(f"ollama list 執行失敗：{result}")
        return status
    if result.returncode != 0:
        fail("ollama list 執行失敗")
        if result.stderr:
            print(result.stderr.strip())
        return status

    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if len(lines) <= 1:
        warn(f"目前沒有 Ollama 模型，建議安裝：{RECOMMENDED_OLLAMA_MODEL}")
    else:
        ok("已安裝 Ollama 模型：")
        for line in lines[1:]:
            name = line.split()[0]
            status["models"].append(name)
            print(f"  - {name}")

    try:
        req = Request("http://localhost:11434/api/tags")
        with urlopen(req, timeout=5) as res:
            data = json.loads(res.read().decode("utf-8"))
            models = data.get("models", [])
            status["api"] = True
            ok(f"Ollama API 可連線，模型數量：{len(models)}")
    except URLError:
        warn("Ollama API 無法連線。請打開 Ollama App，或執行：ollama serve")
    except Exception as e:
        warn(f"Ollama API 檢查失敗：{e}")
    return status


def install_python_packages(missing_packages):
    if not missing_packages:
        ok("Python 套件已完整，不需要安裝")
        return

    print()
    print("缺少的 Python 套件：")
    for pkg in missing_packages:
        print(f"  - {PIP_INSTALL_NAMES.get(pkg, pkg)}")

    if not ask_yes_no("是否自動執行 pip install -r requirements.txt？", default=True):
        warn("已略過 Python 套件安裝")
        return

    req_path = ROOT / "requirements.txt"
    if not req_path.exists():
        fail("找不到 requirements.txt，無法自動安裝 Python 套件")
        return

    cmd = [sys.executable, "-m", "pip", "install", "-r", str(req_path)]
    print()
    print("執行：")
    print(" ".join(cmd))
    result = run(cmd, timeout=900, show=True)
    if isinstance(result, Exception):
        fail(f"pip 安裝失敗：{result}")
        return
    if result.returncode == 0:
        ok("Python 套件安裝完成")
    else:
        fail("pip install -r requirements.txt 失敗")


def install_blackhole():
    if platform.system() != "Darwin":
        warn("目前不是 macOS，略過 BlackHole 安裝")
        return

    brew = shutil.which("brew")
    if not brew:
        fail("找不到 Homebrew，無法自動安裝 BlackHole")
        print("請先安裝 Homebrew：")
        print('/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')
        return

    if not ask_yes_no("是否使用 Homebrew 安裝 BlackHole 2ch？", default=True):
        warn("已略過 BlackHole 安裝")
        return

    cmd = ["brew", "install", "--cask", "blackhole-2ch"]
    print()
    print("執行：")
    print(" ".join(cmd))
    result = run(cmd, timeout=900, show=True)
    if isinstance(result, Exception):
        fail(f"BlackHole 安裝失敗：{result}")
        return
    if result.returncode == 0:
        ok("BlackHole 2ch 安裝完成")
        warn("如果這是第一次安裝 BlackHole，請重新啟動 macOS")
    else:
        fail("BlackHole 2ch 安裝失敗")


def install_ollama_model():
    if not shutil.which("ollama"):
        fail("找不到 ollama CLI，無法自動安裝模型")
        print("請先安裝 Ollama：")
        print("https://ollama.com/download/mac")
        return

    model = input(f"請輸入要安裝的 Ollama 模型名稱，預設 {RECOMMENDED_OLLAMA_MODEL}：").strip()
    if not model:
        model = RECOMMENDED_OLLAMA_MODEL

    cmd = ["ollama", "pull", model]
    print()
    print("執行：")
    print(" ".join(cmd))
    result = run(cmd, timeout=3600, show=True)
    if isinstance(result, Exception):
        fail(f"Ollama 模型安裝失敗：{result}")
        return
    if result.returncode == 0:
        ok(f"Ollama 模型安裝完成：{model}")
    else:
        fail(f"Ollama 模型安裝失敗：{model}")


def print_summary(missing_files, missing_packages, audio_status, homebrew_status, blackhole_cask_status, ollama_status):
    section("Summary / 總結")
    if not missing_files:
        ok("必要專案檔案完整")
    else:
        fail("缺少必要專案檔案：" + ", ".join(missing_files))

    if not missing_packages:
        ok("Python 套件完整")
    else:
        fail("缺少 Python 套件：" + ", ".join(missing_packages))

    if audio_status.get("has_input"):
        ok("有可用音訊輸入裝置")
    else:
        fail("沒有可用音訊輸入裝置")

    if audio_status.get("has_blackhole"):
        ok("BlackHole 可用")
    else:
        warn("BlackHole 尚未可用。若只用麥克風可暫時忽略；若要擷取系統聲音，需要安裝 BlackHole。")

    if homebrew_status.get("installed"):
        ok("Homebrew 可用")
    else:
        warn("Homebrew 不可用。若要自動安裝 BlackHole，建議先安裝 Homebrew。")

    if blackhole_cask_status.get("installed_by_brew"):
        ok("Homebrew 已安裝 blackhole-2ch")
    else:
        warn("Homebrew 尚未安裝 blackhole-2ch")

    if ollama_status.get("cli"):
        ok("Ollama CLI 可用")
    else:
        fail("Ollama CLI 不可用")

    if ollama_status.get("models"):
        ok("Ollama 已有模型")
    else:
        warn(f"Ollama 目前沒有模型，建議安裝 {RECOMMENDED_OLLAMA_MODEL}")

    if ollama_status.get("api"):
        ok("Ollama API 可連線")
    else:
        warn("Ollama API 尚未連線。可打開 Ollama App 或執行 ollama serve。")


def need_fix(missing_packages, audio_status, blackhole_cask_status, ollama_status):
    if missing_packages:
        return True
    if not audio_status.get("has_blackhole") and not blackhole_cask_status.get("installed_by_brew"):
        return True
    if ollama_status.get("cli") and not ollama_status.get("models"):
        return True
    return False


def auto_fix(missing_packages, audio_status, blackhole_cask_status, ollama_status):
    section("Auto Fix / 自動補齊")
    if missing_packages:
        install_python_packages(missing_packages)
    else:
        ok("Python 套件不需要補齊")

    if not audio_status.get("has_blackhole") and not blackhole_cask_status.get("installed_by_brew"):
        print()
        warn("BlackHole 未偵測到。")
        print("若你只要辨識麥克風，這可以略過。")
        print("若你要辨識電腦播放的聲音，建議安裝 BlackHole 2ch。")
        install_blackhole()
    else:
        ok("BlackHole 不需要補齊，或已透過 Homebrew 安裝")

    if ollama_status.get("cli") and not ollama_status.get("models"):
        print()
        install_ollama_model()
    elif not ollama_status.get("cli"):
        print()
        warn("Ollama CLI 未安裝，無法自動拉模型")
        print("請先安裝 Ollama：")
        print("https://ollama.com/download/mac")
    else:
        ok("Ollama 模型不需要補齊")


def print_next_steps(missing_files):
    section("Next Step / 下一步")
    if missing_files:
        warn("目前缺少專案主程式檔案，因此無法直接啟動。")
        print("請確認你是在正式專案資料夾中執行，而不是只在 GitHub 筆記包資料夾中執行。")
        print()
        print("正式專案資料夾通常應該包含：")
        print("  start.py")
        print("  web_control.py")
        print("  live_subtitle.py")
        print("  requirements.txt")
        return
    print("若環境正常，可執行：")
    print("python start.py")


def main():
    print("Local Live Subtitle Console - Environment Check")
    print(f"OS: {platform.platform()}")
    print(f"Project root: {ROOT}")

    check_python()
    missing_files = check_project_files()
    missing_packages = check_python_packages()
    audio_status = check_audio_devices()
    homebrew_status = check_homebrew()
    blackhole_cask_status = check_blackhole_cask()
    ollama_status = check_ollama()

    print_summary(missing_files, missing_packages, audio_status, homebrew_status, blackhole_cask_status, ollama_status)

    if need_fix(missing_packages, audio_status, blackhole_cask_status, ollama_status):
        print()
        if ask_yes_no("偵測到有缺少項目，是否進入互動式補齊？", default=True):
            auto_fix(missing_packages, audio_status, blackhole_cask_status, ollama_status)
        else:
            warn("已略過自動補齊")
    else:
        ok("環境看起來已完整，不需要補齊")

    print_next_steps(missing_files)


if __name__ == "__main__":
    main()
