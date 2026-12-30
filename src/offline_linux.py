"""Linux-only fail-closed kernel network guard. No admin, no host firewall change.
The Windows build must not treat the separate Python audit hook as equivalent isolation.
"""
import ctypes as C
import ctypes.util
import errno
import os
import socket
import sys
from pathlib import Path

_installed=False


def install():
    global _installed
    if _installed:return
    if not sys.platform.startswith("linux"):
        raise RuntimeError("Linux 전용 네트워크 격리 기능입니다.")
    # A connected fd could transmit using plain write(); refuse inherited network fds.
    for fd in Path("/proc/self/fd").iterdir():
        try:
            target=os.readlink(fd)
        except FileNotFoundError:
            continue
        if target.startswith("socket:["):
            raise RuntimeError("상속된 소켓이 있어 커널 격리를 시작할 수 없습니다.")
    soname=ctypes.util.find_library("seccomp")
    if not soname:raise RuntimeError("libseccomp2 설치가 필요합니다.")
    lib=C.CDLL(soname,use_errno=True)
    lib.seccomp_init.argtypes=[C.c_uint32];lib.seccomp_init.restype=C.c_void_p
    lib.seccomp_release.argtypes=[C.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes=[C.c_char_p];lib.seccomp_syscall_resolve_name.restype=C.c_int
    lib.seccomp_rule_add.argtypes=[C.c_void_p,C.c_uint32,C.c_int,C.c_uint]
    lib.seccomp_attr_set.argtypes=[C.c_void_p,C.c_int,C.c_uint32]
    lib.seccomp_load.argtypes=[C.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000)
    if not ctx:raise RuntimeError("네트워크 차단 정책 초기화 실패")
    try:
        # TSYNC: fail rather than silently leaving any pre-existing thread unconfined.
        if lib.seccomp_attr_set(ctx,4,1)!=0:raise RuntimeError("모든 스레드에 적용할 수 없습니다.")
        nrules=0
        for name in ("socket","socketpair","socketcall","connect","bind","listen","accept","accept4",
                     "sendto","sendmsg","sendmmsg","io_uring_setup","io_uring_enter","io_uring_register","pidfd_getfd","bpf"):
            nr=lib.seccomp_syscall_resolve_name(name.encode("ascii"))
            if nr<0:continue
            if lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:
                raise RuntimeError("커널 정책을 작성할 수 없습니다.")
            nrules+=1
        if nrules<10 or lib.seccomp_load(ctx)!=0:
            raise RuntimeError("커널 네트워크 격리를 적용하지 못했습니다. 원본은 열지 않습니다.")
    finally:lib.seccomp_release(ctx)
    libc=C.CDLL(None,use_errno=True)
    libc.socket.argtypes=[C.c_int,C.c_int,C.c_int]
    for domain,kind in ((socket.AF_INET,socket.SOCK_STREAM),(socket.AF_INET6,socket.SOCK_DGRAM)):
        fd=libc.socket(domain,kind,0)
        if fd>=0:
            os.close(fd)
            raise RuntimeError("외부 네트워크 차단을 검증하지 못했습니다.")
        if C.get_errno()!=errno.EPERM:raise RuntimeError("네트워크 차단 상태를 확인할 수 없습니다.")
    _installed=True


if __name__=="__main__":
    import runpy
    sys.modules.setdefault("offline_linux",sys.modules[__name__])
    if len(sys.argv)<2:sys.exit("사용법: python offline_linux.py 프로그램.py [인자...]")
    try:install()
    except Exception as e:sys.exit(str(e))
    # Apply protection before reading the target program or PDF. Children inherit the filter.
    sys.argv=sys.argv[1:]
    target=Path(sys.argv[0]).resolve()
    sys.path.insert(0,str(target.parent))
    runpy.run_path(str(target),run_name="__main__")
