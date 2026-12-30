"""Synthetic-only Linux native isolation probe. No outbound destination or documents."""
import ctypes
import errno
import os
from pathlib import Path
import subprocess
import sys
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from offline_linux import install

def probe():
    lib=ctypes.CDLL(None,use_errno=True)
    lib.socket.argtypes=[ctypes.c_int]*3
    lib.connect.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_uint]
    lib.sendto.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_void_p,ctypes.c_uint]
    lib.sendmsg.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_int]
    lib.socketpair.argtypes=[ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_void_p]
    results={}
    for name,fn in [
        ("ipv4_tcp",lambda:lib.socket(2,1,0)),
        ("ipv6_udp",lambda:lib.socket(10,2,0)),
        ("connect_invalid_fd",lambda:lib.connect(-1,None,0)),
        ("sendto_invalid_fd",lambda:lib.sendto(-1,None,0,0,None,0)),
        ("sendmsg_invalid_fd",lambda:lib.sendmsg(-1,None,0)),
        ("socketpair",lambda:lib.socketpair(1,1,0,None)),
    ]:
        ctypes.set_errno(0);rc=fn();err=ctypes.get_errno()
        if rc>=0 and name.startswith("ipv"):os.close(rc)
        results[name]=(rc==-1 and err==errno.EPERM)
    if sys.platform.startswith("linux") and os.uname().machine=="x86_64":
        for name,num in (("io_uring_setup",425),("io_uring_enter",426),("io_uring_register",427)):
            ctypes.set_errno(0);rc=lib.syscall(num,-1,0,0,0,0,0);results[name]=(rc==-1 and ctypes.get_errno()==errno.EPERM)
    return results

if __name__=="__main__":
    install()
    if "--child" in sys.argv:
        import json
        print(json.dumps(probe(),sort_keys=True));sys.exit()
    import json
    assert os.environ.get("ORT_DISABLE_TELEMETRY")=="1", "set ORT_DISABLE_TELEMETRY=1 before process"
    status=dict(line.split(":",1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    assert status["Seccomp"].strip()=="2"
    assert status["NoNewPrivs"].strip()=="1"
    main=probe();other={}
    t=threading.Thread(target=lambda:other.update(probe()));t.start();t.join()
    child=json.loads(subprocess.check_output([sys.executable,__file__,"--child"],text=True))
    assert all(main.values()) and all(other.values()) and all(child.values()),(main,other,child)
    print(json.dumps({"seccomp_mode":2,"main":main,"thread":other,"child":child},sort_keys=True))
