"""Simple PDF-to-Excel GUI, using the unchanged main conversion and Rust gates.

One selected/dropped PDF per action. No year/month guesses, no draft path,
no network/allow-list bypass. The existing advanced app remains available
separately; both use convert.py and its 21-column Excel writer.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, ttk, simpledialog, messagebox
from pathlib import Path
from output_validation import REVIEW_SUFFIX,NORMAL_STATUSES,expected_review,validated_output

BASE = Path(__file__).resolve().parent


def local_absolute(value):
    p = Path(value)
    if not p.is_absolute():
        raise ValueError("절대 경로의 로컬 파일을 선택하세요.")
    if sys.platform == "win32":
        # Reject UNC, device paths and mapped network drives before resolving
        # or querying the actual file. This is not a network isolation policy.
        import ctypes
        if len(p.drive) != 2 or not p.drive[0].isalpha() or p.drive[1] != ":":
            raise ValueError("로컬 드라이브의 파일만 선택하세요.")
        drive_type = ctypes.windll.kernel32.GetDriveTypeW
        drive_type.argtypes = [ctypes.c_wchar_p]
        drive_type.restype = ctypes.c_uint
        if drive_type(str(p.anchor)) not in (2, 3, 6):
            raise ValueError("로컬 드라이브의 파일만 선택하세요.")
    return p


def source_pdf(value):
    if sys.platform=="win32":
        from local_windows_pdf import local_path
        return local_path(value,kind="file")
    p = local_absolute(value)
    if p.suffix.lower() != ".pdf":
        raise ValueError("PDF 파일 한 개를 선택하세요.")
    # Keep the user's destination tied to the actual selected path, not an
    # arbitrary symlink target. No source bytes are read here.
    canonical = local_absolute(p.resolve(strict=True))
    if canonical != p or not canonical.is_file():
        raise ValueError("실제 로컬 PDF 파일을 선택하세요.")
    return canonical


def output_folder(source, folder=None):
    p = source.parent if folder is None else local_absolute(folder)
    if sys.platform=="win32":
        from local_windows_pdf import local_path
        return local_path(p,kind="directory")
    canonical = local_absolute(p.resolve(strict=True))
    if canonical != p or not canonical.is_dir():
        raise ValueError("유효한 로컬 저장 폴더가 필요합니다.")
    return canonical




def conversion_args(source, output, *, strict_trial=False, period_attestation=None):
    # The normal main CLI already writes the full 21-column schema. Do not
    # use the unpublished 06 --full mode or bypass any main parser/core gate.
    args = [sys.executable, str(BASE / "convert.py"), str(source), str(output),
            "--issuer", "auto", "--review"]
    if sys.platform == "win32" and not strict_trial:
        args.append("--local-pdf")
    if period_attestation is not None:
        if sys.platform!="win32" or strict_trial:
            raise ValueError("현대 기간 입력은 Windows 로컬 PDF에서만 지원합니다.")
        digest, segments = period_attestation
        from period_context import validate_segments
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("PDF 원본 확인값이 올바르지 않습니다.")
        args.extend(["--verified-segments-json",json.dumps(validate_segments(segments)),
                     "--verified-segments-source-sha256",digest])
    return args


def run_cli(args, notify):
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    env = os.environ.copy()
    env.update(ORT_DISABLE_TELEMETRY="1", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf-8", errors="replace", creationflags=flags,
                          env=env, shell=False) as job:
        def logs():
            for line in job.stderr:
                if line.startswith("page="):
                    notify(line.strip().split(" ", 1)[0].removeprefix("page="))
        t = threading.Thread(target=logs, daemon=True)
        t.start()
        raw = job.stdout.read()
        job.wait()
        t.join()
        try:
            summary = json.loads(raw.strip().splitlines()[-1])
        except (IndexError, ValueError):
            raise ValueError("변환 결과를 읽지 못했습니다.") from None
        return job.returncode, summary




def bounded_output_stem(source, folder):
    """Reserve component space for either export kind and every retry index."""
    import hashlib
    if sys.platform == "win32":
        limit = 255
        size = lambda s: len(s.encode("utf-16-le", errors="surrogatepass")) // 2
    else:
        try:
            limit = os.pathconf(folder, "PC_NAME_MAX")
        except (OSError, ValueError):
            limit = 255
        if limit < 1:
            limit = 255
        size = lambda s: len(os.fsencode(s))
    budget = limit - size("_변환 (10000)" + REVIEW_SUFFIX)
    stem = source.stem
    if size(stem) <= budget:
        return stem
    tag = "_" + hashlib.sha256(os.fsencode(stem)).hexdigest()[:10]
    if size(tag) >= budget:
        raise OSError("Output filesystem filename limit is too small")
    # Truncate only at Python character boundaries; never split UTF-16 or UTF-8.
    n = 0
    used = 0
    for ch in stem:
        width = size(ch)
        if used + width + size(tag) > budget:
            break
        used += width
        n += 1
    return stem[:n] + tag


def publish_unique(produced, source, folder, review):
    """Same-volume atomic no-clobber publication, including symlink collisions."""
    base_stem = bounded_output_stem(source, folder)
    for index in range(1, 10001):
        stem = base_stem + "_변환" + ("" if index == 1 else f" ({index})")
        normal = folder / (stem + ".xlsx")
        incomplete = expected_review(normal)
        # Reserve a number if either the normal or review sibling exists.
        if os.path.lexists(normal) or os.path.lexists(incomplete):
            continue
        target = incomplete if review else normal
        try:
            if sys.platform == "win32":
                # Windows rename cannot replace an existing destination.
                os.rename(produced, target)
            else:
                # POSIX rename can overwrite; hardlink is a no-replace commit.
                os.link(produced, target)
            return target
        except FileExistsError:
            continue
    raise OSError("새 Excel 파일 이름을 만들지 못했습니다.")


def convert_selected(value, notify=lambda _: None, *, folder=None, strict_trial=False, period_attestation=None):
    source = source_pdf(value)
    destination = output_folder(source, folder)
    source_hash = None
    if sys.platform == "win32" and not strict_trial:
        if not 0 < source.stat().st_size <= 300*1024*1024:
            raise ValueError("PDF size exceeds local conversion limit")
        with source.open("rb") as f:
            source_hash = hashlib.file_digest(f,"sha256").hexdigest()
    if period_attestation is not None and (source_hash is None or period_attestation[0]!=source_hash):
        raise ValueError("기간 확인 후 PDF가 변경되었습니다.")
    # Only this worker owns the staging directory. The unchanged CLI performs
    # its local snapshot and worker network/download protections before OCR.
    with tempfile.TemporaryDirectory(prefix=".cardocr-", dir=destination) as td:
        normal = Path(td) / "converted.xlsx"
        args=conversion_args(source, normal,strict_trial=strict_trial) if period_attestation is None else conversion_args(
            source, normal,strict_trial=strict_trial,period_attestation=period_attestation)
        rc, summary = run_cli(args, notify)
        produced, review = validated_output(rc, summary, normal)
        if source_hash is not None:
            source_pdf(source)
            with source.open("rb") as f:
                current_hash=hashlib.file_digest(f,"sha256").hexdigest()
            if summary.get("source_pdf_sha256")!=source_hash or current_hash!=source_hash:
                raise ValueError("Source PDF changed or is not bound to the result")
        result = publish_unique(produced, source, destination, review)
    return result, review, summary["rows"], summary["status"]


def conversion_worker(src, folder, events, strict_trial=False, period_attestation=None):
    # The worker owns no Tk widget or variable. Its last action is a queue
    # result; the UI joins it before releasing the busy state.
    try:
        value = convert_selected(src, lambda p: events.put(("page", p)), folder=folder,strict_trial=strict_trial,period_attestation=period_attestation)
        events.put(("done", value))
    except Exception as exc:
        events.put(("fail", str(exc)[:350] or "변환에 실패했습니다."))


class DropApp:
    def __init__(self, root, *, folder=None,strict_trial=False):
        self.root = root
        self.folder = folder
        self.strict_trial = strict_trial
        self.q = queue.Queue()
        self.running = False
        self.worker = None
        self.choosing = False
        self.drop_pending = False
        self.busy_drop_notice = False
        self.last = None
        self.status = tk.StringVar(value=("동봉 가상 PDF를 넣으면 자동으로 변환합니다."
                                         if sys.platform == "win32" and strict_trial
                                         else "로컬 PDF를 넣으면 자동으로 변환합니다."))
        self.path = tk.StringVar(value="")
        self.attest_next = tk.BooleanVar(value=False)
        root.title("CardOCR · 시험판")
        root.geometry("530x275")
        root.minsize(425, 250)

        box = ttk.Frame(root, padding=18)
        box.pack(fill="both", expand=True)
        self.zone = tk.Frame(box, bg="#f3f6fc", highlightbackground="#758eaf",
                             highlightthickness=2, cursor="hand2")
        self.zone.pack(fill="both", expand=True)
        self.title = tk.Label(self.zone, text="PDF를 여기에 놓으세요",
                              bg="#f3f6fc", fg="#16375c", font=("맑은 고딕", 16, "bold"),
                              cursor="hand2")
        self.title.place(relx=.5, rely=.4, anchor="center")
        self.hint = tk.Label(self.zone, text="또는 클릭하여 PDF 한 개 선택",
                             bg="#f3f6fc", fg="#45617d", cursor="hand2")
        self.hint.place(relx=.5, rely=.69, anchor="center")
        for widget in (self.zone, self.title, self.hint):
            widget.bind("<Button-1>", self.choose)
        self.progress = ttk.Progressbar(box, mode="indeterminate")
        self.progress.pack(fill="x", pady=(10, 3))
        self.status_label = ttk.Label(box, textvariable=self.status, wraplength=480)
        self.status_label.pack(anchor="w")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(4, 0))
        self.path_label = ttk.Label(row, textvariable=self.path, wraplength=340)
        self.path_label.pack(side="left", fill="x", expand=True)
        self.open_button = ttk.Button(row, text="엑셀 열기", command=self.open_result,
                                      state="disabled")
        self.open_button.pack(side="right")
        self.attest_button = ttk.Checkbutton(box,text="현대 청구월/이용연도 직접 확인 입력",variable=self.attest_next)
        if sys.platform=="win32" and not strict_trial:self.attest_button.pack(anchor="w",pady=(4,0))
        self.drop = None
        try:
            from win_file_drop import FileDrop
            self.drop = FileDrop(root, (self.zone, self.title, self.hint), self.on_native_drop)
        except (RuntimeError, OSError, AttributeError):
            self.title.configure(text="클릭하여 PDF 선택")
            self.hint.configure(text="파일 끌어놓기는 이 환경에서 지원되지 않습니다.")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Configure>", self.resize)
        self.poll_id = root.after(100, self.poll)

    def resize(self, event):
        if event.widget is self.root:
            self.path_label.configure(wraplength=max(150, event.width - 140))
            self.status_label.configure(wraplength=max(200, event.width - 36))

    BUSY_DROP_NOTICE = "추가 PDF는 처리 중이라 접수되지 않았습니다. 완료 후 다시 넣어주세요."

    def conversion_status(self,text):
        if self.busy_drop_notice and self.BUSY_DROP_NOTICE not in text:
            text += " | "+self.BUSY_DROP_NOTICE
        self.status.set(text)

    def on_native_drop(self, files):
        # The WNDPROC runs on the Tk thread. Reject at event-arrival time,
        # not when a queued event is later processed after conversion ends.
        if self.running:
            # No queued paths or workers. Coalesce repeated notifications;
            # the Tk polling loop displays it without calling UI in WNDPROC.
            if not self.busy_drop_notice:
                self.busy_drop_notice = True
                self.q.put(("busy_drop", None))
            return
        if self.choosing or self.drop_pending:
            return
        self.drop_pending = True
        self.q.put(("drop", tuple(files)))

    def choose(self, event=None):
        if self.running or self.choosing or self.drop_pending:
            return
        self.choosing = True
        try:
            path = filedialog.askopenfilename(parent=self.root, title="PDF 선택",
                                              initialdir=str(BASE / "synthetic"),
                                              filetypes=[("PDF 파일", "*.pdf")])
        finally:
            self.choosing = False
        if path:
            self.submit((path,))

    def confirm_period(self, source):
        # One-shot prompt, bound to the selected local file before any user
        # input; cancellation never leaves context for a later PDF.
        from period_context import parse_segments_text
        if not 0<source.stat().st_size<=300*1024*1024:raise ValueError("PDF size exceeds local conversion limit")
        with source.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
        raw=simpledialog.askstring("현대카드 기간 확인 입력",
            source.name+"\n구간 시작 쪽, 청구월, 직접 확인한 이용연도 (예: 1,2032-01,2031). "
            "구간은 ';'로 구분하세요. 혼합 연도 및 과거 할부 연도는 추정하지 마세요.",
            parent=self.root)
        if raw is None or not raw.strip():return None
        confirmed=messagebox.askyesno("원문 기간 확인",
            "각 구간의 청구월과 연도 없는 거래의 동일 이용연도를 직접 확인하셨습니까? "
            "과거 할부는 원문 연도만 사용합니다. 혼합 연도 구간은 입력하지 마세요.",parent=self.root)
        if not confirmed:return None
        return digest,parse_segments_text(raw,True)

    def submit(self, files):
        # Both chooser and drop use exactly this entry point.
        if self.running or self.choosing or self.drop_pending:
            return False
        try:
            if len(files) != 1:
                raise ValueError("PDF 파일 한 개씩 넣어주세요.")
            src = source_pdf(files[0])
        except (TypeError, ValueError, OSError, RuntimeError) as exc:
            self.status.set(str(exc)[:300])
            return False
        attestation=None
        if self.attest_next.get():
            self.attest_next.set(False)
            if sys.platform!="win32" or self.strict_trial:return False
            self.choosing=True
            try:
                attestation=self.confirm_period(src)
            except (ValueError,OSError) as exc:
                self.status.set(str(exc)[:300]);return False
            finally:self.choosing=False
            if attestation is None:return False
        self.running = True
        self.attest_button.configure(state="disabled")
        self.busy_drop_notice = False
        self.last = None
        self.path.set("")
        self.open_button.configure(state="disabled")
        self.status.set("로컬 OCR 및 원본 검산 중…")
        self.progress.start(25)

        try:
            self.worker = threading.Thread(target=conversion_worker,
                                           args=(src, self.folder, self.q,self.strict_trial,attestation), daemon=False)
            self.worker.start()
        except RuntimeError:
            self.worker = None
            self.running = False
            self.attest_button.configure(state="normal")
            self.progress.stop()
            self.status.set("변환 실행을 시작하지 못했습니다.")
            return False
        return True

    def poll(self):
        while True:
            try:
                kind, value = self.q.get_nowait()
            except queue.Empty:
                break
            if kind == "drop":
                self.drop_pending = False
                self.submit(value)
            elif kind == "busy_drop":
                self.conversion_status(self.status.get())
            elif kind == "page" and self.running:
                self.conversion_status(f"페이지 OCR 진행: {value}쪽")
            elif kind in ("done", "fail"):
                if self.worker is not None:
                    self.worker.join()
                    self.worker = None
                self.running = False
                self.attest_button.configure(state="normal")
                self.progress.stop()
                if kind == "fail":
                    self.conversion_status("변환 중단: " + value)
                    continue
                path, review, rows, status = value
                self.last = path
                self.path.set(str(path))
                self.open_button.configure(state="normal")
                # Never display a review workbook as an ordinary success.
                self.conversion_status(f"{status} · {rows}행")
        self.poll_id = self.root.after(100, self.poll)

    def open_result(self):
        if self.running or not self.last or not self.last.is_file():
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(self.last))
            else:
                subprocess.Popen(["xdg-open", str(self.last)], close_fds=True)
        except OSError:
            self.status.set("엑셀을 열 수 없습니다. 위 저장 경로를 확인하세요.")

    def close(self):
        if self.running or self.choosing or self.drop_pending:
            return
        self.root.after_cancel(self.poll_id)
        if self.drop:
            self.drop.close()
        self.root.destroy()


def main():
    p = argparse.ArgumentParser(description="CardOCR PDF → Excel")
    p.add_argument("--output-dir", type=Path, help="별도 고정 출력 폴더 (Sandbox 등)")
    p.add_argument("--strict-trial",action="store_true",help="Use the original strict trial workflow")
    args = p.parse_args()
    root = tk.Tk()
    DropApp(root, folder=args.output_dir,strict_trial=args.strict_trial)
    root.mainloop()


if __name__ == "__main__":
    main()
