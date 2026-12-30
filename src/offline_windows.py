"""Windows preflight only: require disabled/disconnected interfaces; does not change settings.
This is not a kernel egress policy. User must keep network disconnected throughout a trial.
"""
import os
import subprocess
import sys
from pathlib import Path

def assert_disconnected():
    if sys.platform!="win32":
        raise RuntimeError("Windows 오프라인 확인 전용입니다.")
    ps=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    cmd="$ErrorActionPreference='Stop'; $n=@(Get-NetIPInterface | Where-Object {$_.ConnectionState -eq 'Connected' -and $_.InterfaceIndex -ne 1}).Count; [Console]::WriteLine($n)"
    try:
        result=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-Command",cmd],capture_output=True,encoding="utf-8",errors="replace",timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
        ok=result.returncode==0 and result.stdout.strip()=="0"
    except Exception:ok=False
    if not ok:
        raise RuntimeError("Windows의 모든 네트워크 연결을 끄고 다시 시도하세요. 명세서 처리는 시작하지 않았습니다. 연결을 끌 수 없으면 네트워크 비활성 Windows Sandbox 또는 회사 승인 격리 환경에서만 시험하세요.")


# Windows is a synthetic-only pilot until native isolation is independently verified.
_TRIAL_HASHES={'synthetic_ok.pdf': '86e088a82c339271c6e2e41e49ad78ea76e92d9fa31311276c390eab57a66e84', 'synthetic_bad_total.pdf': 'fba110d59efc6b33777eaeda95b86029f88132ce5db93b34f06b1e1951a5d067', 'synthetic_fee_policy.pdf': 'ce2e9907e957901341144d9c9e6ab95847ff57767147376faf11b2528c92bd41'}
_TRIAL_MAX_BYTES=5*1024*1024

def _trial_path(path):
    folder=Path(__file__).resolve().parent/"synthetic"
    p=Path(path).resolve()
    if p.parent!=folder.resolve() or p.name not in _TRIAL_HASHES:
        raise RuntimeError("Windows 시험판은 동봉한 가상 명세서 3종만 허용합니다. 실제 명세서는 네이티브 송신 차단이 독립 검증될 때까지 처리하지 않습니다.")
    return p

def verify_trial_bytes(path,data):
    import hashlib
    assert_disconnected()
    p=_trial_path(path)
    if not isinstance(data,bytes) or not 0<len(data)<=_TRIAL_MAX_BYTES or hashlib.sha256(data).hexdigest()!=_TRIAL_HASHES[p.name]:
        raise RuntimeError("가상 시험 PDF의 무결성이 맞지 않습니다.")
    # Return the same immutable object, never reopen the original path.
    return data

def read_trial_pdf(path):
    assert_disconnected()
    p=_trial_path(path)
    with p.open("rb") as f:data=f.read(_TRIAL_MAX_BYTES+1)
    return verify_trial_bytes(path,data)

def assert_trial_pdf(path):
    # Compatibility: callers must use returned verified bytes to render.
    return read_trial_pdf(path)
