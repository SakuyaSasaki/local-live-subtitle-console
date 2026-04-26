#!/usr/bin/env bash
set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR"

echo "======================================"
echo " Local Live Subtitle Console Setup"
echo "======================================"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "❌ This setup script is intended for macOS."
  exit 1
fi

if command -v brew >/dev/null 2>&1; then
  if brew list --cask blackhole-2ch >/dev/null 2>&1; then
    echo "✅ BlackHole 2ch already installed."
  else
    read -r -p "Install BlackHole 2ch via Homebrew? [Y/n] " ans
    if [[ "$ans" == "" || "$ans" == "y" || "$ans" == "Y" ]]; then
      brew install --cask blackhole-2ch
      echo "⚠️ Please reboot macOS after installing BlackHole."
    fi
  fi
else
  echo "⚠️ Homebrew not found. Please install Homebrew first if you want to install BlackHole automatically."
fi

if [[ ! -d ".venv" ]]; then
  python3 -m venv .venv
fi

source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

if command -v ollama >/dev/null 2>&1; then
  ollama list || true
  read -r -p "Pull recommended model qwen2.5:7b? [Y/n] " ans
  if [[ "$ans" == "" || "$ans" == "y" || "$ans" == "Y" ]]; then
    ollama pull qwen2.5:7b
  fi
else
  echo "⚠️ Ollama CLI not found. Please install Ollama from https://ollama.com/download/mac"
fi

python check_env.py
