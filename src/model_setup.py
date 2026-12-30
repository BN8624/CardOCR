"""Explicit one-time model installer. Invoked by setup only, never by OCR."""
import hashlib
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

MODEL_DIR = Path(os.environ.get("CARD_OCR_MODELS", str(Path(__file__).resolve().parent / "models")))
BASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/"
MODELS = {
    "ch_PP-OCRv5_det_mobile.onnx": ("det/", "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae"),
    "korean_PP-OCRv5_rec_mobile.onnx": ("rec/", "cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b"),
}


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checked_paths():
    out = []
    for name, (_, expected) in MODELS.items():
        path = MODEL_DIR / name
        if not path.is_file() or digest(path) != expected:
            raise RuntimeError("OCR 모델이 없거나 손상됐습니다. 초기 설치를 다시 실행하세요.")
        out.append(str(path))
    return out


def main():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, (sub, expected) in MODELS.items():
        dest = MODEL_DIR / name
        if dest.exists() and digest(dest) == expected:
            continue
        fd, tmp = tempfile.mkstemp(prefix=".model-", dir=MODEL_DIR)
        try:
            with os.fdopen(fd, "wb") as out:
                with urllib.request.urlopen(BASE + sub + name, timeout=75) as r:
                    total = 0
                    while chunk := r.read(1024 * 1024):
                        total += len(chunk)
                        if total > 90_000_000:
                            raise ValueError("모델 크기 초과")
                        out.write(chunk)
            if digest(tmp) != expected:
                raise ValueError("공급자가 공개한 모델 체크섬과 다릅니다.")
            os.replace(tmp, dest)
        finally:
            Path(tmp).unlink(missing_ok=True)
    checked_paths()
    print("한국어 CPU OCR 모델 2종 검증 완료")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        sys.exit(f"모델 설치 실패: {e}")
