"""Windows preflight only: require disabled/disconnected interfaces; does not change settings.
This is not a kernel egress policy. User must keep network disconnected throughout a trial.
"""
import os
import subprocess
import sys
from pathlib import Path

# Only the .NET interface type (not a name or a hard-coded index) identifies
# loopback. IPv4 and IPv6 indexes are separate namespaces.
_NETWORK_QUERY = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$net = @(Get-NetIPInterface -ErrorAction Stop)
$all = @([System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces())
if ($net.Count -eq 0 -or $all.Count -eq 0) { throw 'Empty network inventory' }
$loops = @(
    foreach ($ifc in $all) {
        if ($ifc.NetworkInterfaceType -ne [System.Net.NetworkInformation.NetworkInterfaceType]::Loopback) { continue }
        $props = $ifc.GetIPProperties()
        if ($ifc.Supports([System.Net.NetworkInformation.NetworkInterfaceComponent]::IPv4)) {
            [pscustomobject]@{ family='IPv4'; index=$props.GetIPv4Properties().Index }
        }
        if ($ifc.Supports([System.Net.NetworkInformation.NetworkInterfaceComponent]::IPv6)) {
            [pscustomobject]@{ family='IPv6'; index=$props.GetIPv6Properties().Index }
        }
    }
)
if ($loops.Count -eq 0) { throw 'No verified loopback index' }
$rows = @(
    foreach ($n in $net) {
        [pscustomobject]@{ family=[string]$n.AddressFamily; index=$n.InterfaceIndex; state=[string]$n.ConnectionState }
    }
)
[Console]::WriteLine(([pscustomobject]@{ interfaces=$rows; loopback=$loops } | ConvertTo-Json -Compress -Depth 4))
"""

def _disconnected_report(report):
    """Fail closed on malformed/empty inventory, or any connected non-loopback."""
    if type(report) is not dict or set(report) != {"interfaces", "loopback"}:
        return False
    rows, loops = report["interfaces"], report["loopback"]
    if type(rows) is not list or type(loops) is not list or not rows or not loops:
        return False

    def key(obj, expected):
        if type(obj) is not dict or set(obj) != expected:
            return None
        family, index = obj["family"], obj["index"]
        if type(family) is not str or family not in ("IPv4", "IPv6"):
            return None
        if type(index) is not int or not 0 < index <= 0xffffffff:
            return None
        return family, index

    trusted = set()
    for item in loops:
        k = key(item, {"family", "index"})
        if k is None or k in trusted:
            return False
        trusted.add(k)
    seen = set()
    for item in rows:
        k = key(item, {"family", "index", "state"})
        if k is None or k in seen:
            return False
        seen.add(k)
        state = item["state"]
        if type(state) is not str or state not in ("Connected", "Disconnected"):
            return False
        if state == "Connected" and k not in trusted:
            return False
    # A .NET loopback index missing from the IP inventory is a conflicting
    # snapshot, not proof of disconnection.
    return trusted <= seen

def assert_disconnected():
    if sys.platform!="win32":
        raise RuntimeError("Windows 오프라인 확인 전용입니다.")
    ps=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    try:
        import json
        result=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-Command",_NETWORK_QUERY],capture_output=True,encoding="utf-8",errors="strict",timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
        ok=result.returncode==0 and not result.stderr.strip() and _disconnected_report(json.loads(result.stdout))
    except Exception:ok=False
    if not ok:
        raise RuntimeError("Windows의 모든 네트워크 연결을 끄고 다시 시도하세요. 명세서 처리는 시작하지 않았습니다. 연결을 끌 수 없으면 네트워크 비활성 Windows Sandbox 또는 회사 승인 격리 환경에서만 시험하세요.")


# Windows is a synthetic-only pilot until native isolation is independently verified.
_TRIAL_HASHES={'synthetic_ok.pdf': '86e088a82c339271c6e2e41e49ad78ea76e92d9fa31311276c390eab57a66e84', 'synthetic_bad_total.pdf': 'fba110d59efc6b33777eaeda95b86029f88132ce5db93b34f06b1e1951a5d067', 'synthetic_fee_policy.pdf': 'ce2e9907e957901341144d9c9e6ab95847ff57767147376faf11b2528c92bd41', 'synthetic_explicit_month_ok.pdf': 'a47e28327568d8a6fb4c45c27b63b1fd3908ed4dd7c0cdbb790cb22b673e38fc', 'synthetic_explicit_month_bad_total.pdf': '74b6afd345ee263449e83ff6785c2d7ba6be6241fe9a72f62325e957749b125c', 'synthetic_explicit_month_fee_policy.pdf': '302f561385a78c3bc4e42a2d2ec93240df121339356fc9c7b54fcab507e06d8b'}
_TRIAL_MAX_BYTES=5*1024*1024

def _trial_path(path):
    folder=Path(__file__).resolve().parent/"synthetic"
    p=Path(path).resolve()
    if p.parent!=folder.resolve() or p.name not in _TRIAL_HASHES:
        raise RuntimeError("Windows 시험판은 동봉한 해시 고정 가상 명세서만 허용합니다. 실제 명세서는 네이티브 송신 차단이 독립 검증될 때까지 처리하지 않습니다.")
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
