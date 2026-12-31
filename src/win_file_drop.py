"""Windows Explorer WM_DROPFILES bridge for this application's own HWNDs."""
from __future__ import annotations
import sys

if sys.platform == "win32":
    import ctypes as C
    from ctypes import wintypes as W
    U = C.WinDLL("user32", use_last_error=True)
    S = C.WinDLL("shell32", use_last_error=True)
    LONG_PTR = C.c_ssize_t
    WNDPROC = C.WINFUNCTYPE(LONG_PTR, W.HWND, W.UINT, C.c_size_t, LONG_PTR)

    def proto(lib, name, result, *args):
        f = getattr(lib, name)
        f.restype = result
        f.argtypes = args
        return f

    SetProc = proto(U, "SetWindowLongPtrW", LONG_PTR, W.HWND, C.c_int, LONG_PTR)
    GetProc = proto(U, "GetWindowLongPtrW", LONG_PTR, W.HWND, C.c_int)
    CallProc = proto(U, "CallWindowProcW", LONG_PTR, LONG_PTR, W.HWND,
                    W.UINT, C.c_size_t, LONG_PTR)
    Ancestor = proto(U, "GetAncestor", W.HWND, W.HWND, W.UINT)
    Accept = proto(S, "DragAcceptFiles", None, W.HWND, W.BOOL)
    Query = proto(S, "DragQueryFileW", W.UINT, W.HANDLE, W.UINT, W.LPWSTR, W.UINT)
    Finish = proto(S, "DragFinish", None, W.HANDLE)


class FileDrop:
    """Own the callback references until the window procedures are restored.

    A single native message becomes a single callback, including invalid/multi
    file drops. Never open a path, call OCR, or run a Tk dialog in the wndproc.
    """

    def __init__(self, root, widgets, callback):
        if sys.platform != "win32":
            raise RuntimeError("Windows file drop unavailable")
        self.hooks = []
        root.update_idletasks()
        handles = [int(root.winfo_id()), int(Ancestor(root.winfo_id(), 2) or 0)]
        handles.extend(int(w.winfo_id()) for w in widgets)
        try:
            for h in dict.fromkeys(handles):
                if not h:
                    continue
                old = GetProc(h, -4)
                if not old:
                    raise OSError("Window procedure unavailable")

                def wnd(hwnd, msg, wp, lp, prev=old):
                    if msg != 0x233:
                        return CallProc(prev, hwnd, msg, wp, lp)
                    files = ()
                    try:
                        # Only one PDF is accepted per user action. More than
                        # one file is rejected before fetching any filenames.
                        if Query(wp, 0xffffffff, None, 0) == 1:
                            size = Query(wp, 0, None, 0)
                            if 0 < size <= 32767:
                                buf = C.create_unicode_buffer(size + 1)
                                if Query(wp, 0, buf, size + 1) == size:
                                    files = (buf.value,)
                    except Exception:
                        files = ()
                    finally:
                        Finish(wp)
                    try:
                        callback(files)
                    except Exception:
                        # Exceptions must not escape a native window proc.
                        pass
                    return 0

                proc = WNDPROC(wnd)
                address = C.cast(proc, C.c_void_p).value
                C.set_last_error(0)
                previous = SetProc(h, -4, address)
                if not previous:
                    raise OSError(C.get_last_error(), "Could not enable file drop")
                self.hooks.append((h, previous, proc, address))
                Accept(h, True)
        except Exception:
            self.close()
            if self.hooks:
                root._cardocr_failed_drop = self
            raise

    def close(self):
        # Called before destroying the Tk window.
        remaining = []
        for h, previous, proc, address in reversed(self.hooks):
            Accept(h, False)
            if GetProc(h, -4) == address and SetProc(h, -4, previous):
                continue
            # If a third party changed the procedure chain or restoration
            # fails, keep the callback alive until the owning HWND dies.
            remaining.append((h, previous, proc, address))
        self.hooks[:] = remaining
