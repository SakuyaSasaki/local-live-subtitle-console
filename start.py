import os
import sys
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)

subprocess.run([
    sys.executable,
    str(BASE_DIR / "web_control.py")
])
