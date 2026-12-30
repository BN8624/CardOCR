"""Sandbox-only diagnostic. Does not prove isolation on the host or beyond these probes."""
import ctypes as c
import json
import os
import sys
if sys.platform != "win32":
    raise SystemExit(1)
# Native Winsock calls, TEST-NET documentation addresses only. Run only inside .wsb
# configured Networking=Disable; no DNS or user data.
ws=c.WinDLL("ws2_32",use_last_error=True)
class WSAData(c.Structure):
    _fields_=[("buf",c.c_byte*512)]
data=WSAData()
if ws.WSAStartup(0x0202,c.byref(data))!=0: raise SystemExit(1)
ws.socket.argtypes=[c.c_int,c.c_int,c.c_int];ws.socket.restype=c.c_size_t
ws.connect.argtypes=[c.c_size_t,c.c_void_p,c.c_int];ws.connect.restype=c.c_int
ws.closesocket.argtypes=[c.c_size_t];ws.WSAGetLastError.restype=c.c_int
class SockaddrIn(c.Structure):
    _fields_=[("family",c.c_ushort),("port",c.c_ushort),("addr",c.c_ubyte*4),("zero",c.c_ubyte*8)]
addr=SockaddrIn(2,0x3500,(c.c_ubyte*4)(192,0,2,1),(c.c_ubyte*8)())
sock=ws.socket(2,1,6)
if sock==c.c_size_t(-1).value:
    result={"native_socket":"failed","error":ws.WSAGetLastError()}
else:
    rc=ws.connect(sock,c.byref(addr),c.sizeof(addr))
    result={"native_connect_succeeded":rc==0,"error":ws.WSAGetLastError() if rc else 0}
    ws.closesocket(sock)
ws.WSACleanup()
result["scope"]="Diagnostic only; verify .wsb Networking=Disable and Windows Sandbox configuration."
print(json.dumps(result))
# A failed connection is not proof of network isolation. Successful connect is an alert.
raise SystemExit(2 if result.get("native_connect_succeeded") else 0)
