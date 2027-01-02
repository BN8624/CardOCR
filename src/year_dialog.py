"""Ask once which year a statement without a printed year belongs to.

No answer, closing the window and a timeout all keep the first choice offered.
"""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk

SECONDS = 60


def span(first, last, year=None):
    """Readable purchase span; year is the year of its last day."""
    (a, b), (c, d) = (map(int, v.split("-")) for v in (first, last))
    if year is None:
        return f"{a}월 {b}일~{c}월 {d}일 거래"
    start = year - ((a, b) > (c, d))
    if (start, a) == (year, c):
        return f"{year}년 {c}월"
    return f"{start}년 {a}월~{year}년 {c}월" if start != year else f"{year}년 {a}월~{c}월"


def choices(question):
    """[(text, year or None)]; None leaves the year to the program."""
    first, last, auto = question["first"], question["last"], question["auto"]
    keep = f"자동 ({span(first, last, auto)})" if auto else "빈칸으로 두기"
    return [(keep, None)] + [(span(first, last, y), y) for y in question["years"] if y != auto]


class YearDialog:
    def __init__(self, root, name, questions, answer, seconds=SECONDS):
        self.answer, self.seconds, self.left = answer, seconds, seconds
        self.questions = questions
        self.outcome = "자동으로 정합니다" if any(q["auto"] for q in questions) else "빈칸으로 둡니다"
        self.window = top = tk.Toplevel(root)
        top.title("CardOCR · 연도 확인")
        top.resizable(False, False)
        box = ttk.Frame(top, padding=18)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="언제 거래한 명세서인가요?", font=("맑은 고딕", 13, "bold")).pack(anchor="w")
        ttk.Label(box, text=f"{name}에 연도가 없습니다.", foreground="#5e5e5e", wraplength=440).pack(anchor="w", pady=(2, 10))
        holder, self.boxes = self.rows(box, len(questions)), []
        for q in questions:
            ttk.Separator(holder).pack(fill="x")
            row = ttk.Frame(holder)
            row.pack(fill="x", pady=8)
            a, b = q["pages"]
            ttk.Label(row, text=(f"{a}쪽" if a == b else f"{a}~{b}쪽") + "\n" + span(q["first"], q["last"])).pack(side="left", padx=(0, 24))
            pick = ttk.Combobox(row, state="readonly", width=32, values=[t for t, _ in choices(q)])
            pick.current(0)
            pick.pack(side="right")
            for event in ("<Button-1>", "<Key>", "<<ComboboxSelected>>"):
                pick.bind(event, self.restart, add="+")
            self.boxes.append(pick)
        ttk.Separator(box).pack(fill="x")
        foot = ttk.Frame(box)
        foot.pack(fill="x", pady=(12, 0))
        self.note = ttk.Label(foot, foreground="#5e5e5e")
        self.note.pack(side="left", padx=(0, 24))
        self.button = ttk.Button(foot, text="엑셀 만들기", command=self.finish)
        self.button.pack(side="right")
        top.protocol("WM_DELETE_WINDOW", self.dismiss)
        top.bind("<Return>", lambda _: self.finish())
        top.attributes("-topmost", True)
        top.lift()
        self.button.focus_set()
        top.bell()
        self.show()
        self.timer = top.after(1000, self.tick)

    def rows(self, box, count):
        if count <= 8:
            frame = ttk.Frame(box)
            frame.pack(fill="x")
            return frame
        outer = ttk.Frame(box)
        outer.pack(fill="both")
        canvas = tk.Canvas(outer, height=420, highlightthickness=0)
        bar = ttk.Scrollbar(outer, command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        frame = ttk.Frame(canvas)
        canvas.create_window(0, 0, window=frame, anchor="nw")
        frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"), width=e.width))
        return frame

    def show(self):
        self.note.configure(text=f"{self.left}초 동안 답이 없으면 {self.outcome}.")

    def restart(self, _=None):
        self.left = self.seconds
        self.show()

    def tick(self):
        self.left -= 1
        if self.left <= 0:
            self.finish()
            return
        self.show()
        self.timer = self.window.after(1000, self.tick)

    def finish(self):
        if self.window is not None:
            self.close([choices(q)[max(0, b.current())][1] for q, b in zip(self.questions, self.boxes)])

    def dismiss(self):
        if self.window is not None:
            self.close([None] * len(self.questions))

    def close(self, answers):
        self.window.after_cancel(self.timer)
        self.window.destroy()
        self.window = None
        self.answer(answers)
