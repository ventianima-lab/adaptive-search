"""Optional on-device OCR. The renderer supplies files in an isolated temporary directory."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import time


def recognize(directory, images, deadline):
    files = []
    for image in images:
        index = image.get("index")
        if type(index) is not int or not 1 <= index <= 12 or image.get("file") != f"{index}.png":
            continue
        path = Path(directory) / image["file"]
        if path.is_file() and not path.is_symlink():
            files.append(path)
    if not files:
        return [], "capture-unverified"

    def execute(args):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError()
        return subprocess.run(args, timeout=left, capture_output=True, check=True, encoding="utf-8",
                              errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout

    rows = []
    try:
        if os.name == "nt" and shutil.which("powershell.exe"):
            program = Path(__file__).with_name("windows_ocr.ps1")
            output = execute(["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle",
                              "Hidden", "-File", str(program), *map(str, files)])
            rows = json.loads(output)
        elif shutil.which("tesseract"):
            for path in files:
                text = execute(["tesseract", str(path), "stdout", "-l", "kor+eng"])
                if text.strip():
                    rows.append(dict(index=int(path.stem), text=text.strip()))
        else:
            return [], "ocr-unavailable"
    except (OSError, ValueError, subprocess.SubprocessError):
        return rows, "ocr-partial" if rows else "ocr-failed"
    if not rows:
        return [], "ocr-empty"
    return rows, "ocr-unverified" if len(rows) == len(files) else "ocr-partial"
