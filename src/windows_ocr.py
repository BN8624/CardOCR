"""Optional Windows Korean OCR as a second engine for already located rows.

It runs locally in the user-selected PDF mode only and returns no words when
unavailable, so callers must treat missing words as missing evidence.
"""
from __future__ import annotations
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def compact(text):
    return "".join(text.split()) if isinstance(text, str) else ""


def lane_text(words, left, right):
    inside = [w for w in words if left < w["x"] + w["w"] / 2 < right]
    return "".join(w["text"] for w in sorted(inside, key=lambda w: w["x"]))


def uncovered_ink(row, left, right, words):
    """True if printed marks in the lane extend beyond the words read there.

    Both engines can omit the same detached word; agreement cannot see that.
    """
    inside = [w for w in words if left < w["x"] + w["w"] / 2 < right]
    if not inside:
        return True
    height = max(w["h"] for w in inside)
    top = max(0, int(min(w["y"] for w in inside)))
    bottom = int(max(w["y"] + w["h"] for w in inside)) + 1
    dark = (row[top:bottom] < 128).sum(axis=0)
    lo = min(w["x"] for w in inside) - height / 2
    hi = max(w["x"] + w["w"] for w in inside) + height / 2
    outside = dark[round(left):max(round(left), int(lo))].sum() + dark[int(hi):round(right)].sum()
    return bool(outside > height * height * .05)


def read_windows(images):
    """Read named grayscale rows with the installed Korean Windows OCR."""
    from ocr_worker import _windows_local_mode
    if sys.platform != "win32" or not _windows_local_mode.get() or not images:
        return {}
    import cv2
    script = Path(__file__).with_name("windows_ocr_ko.ps1")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    folder, rows = images
    with tempfile.TemporaryDirectory(prefix="merchant_", dir=folder) as tmp:
        cells = Path(tmp) / "cells"
        cells.mkdir()
        for name, im in rows.items():
            ok, data = cv2.imencode(".png", im)
            if not ok:
                return {}
            (cells / name).write_bytes(data.tobytes())
        out = Path(tmp) / "result.json"
        # The machine's script policy is respected, never bypassed.
        done = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-File", str(script),
             "-InputDir", str(cells), "-OutputFile", str(out)],
            capture_output=True, timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if done.returncode or not out.is_file():
            return {}
        found = json.loads(out.read_text(encoding="utf-8-sig"))
    return {v["file"]: v["words"] for v in found if v.get("ok") and v["file"] in rows}
