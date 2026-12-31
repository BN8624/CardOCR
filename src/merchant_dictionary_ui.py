"""Standalone local merchant dictionary dialog; no OCR or workbook mutation."""
from __future__ import annotations
import argparse
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox
from merchant_dictionary import MerchantDictionary,DictionaryError,ISSUERS

LABELS={"전체/미지정":None,"농협":"NH","신한":"SHINHAN","현대":"HYUNDAI","삼성":"SAMSUNG"}
class MerchantDialog:
    def __init__(self,parent,raw_merchant=None,issuer=None,dictionary_path=None):
        self.dictionary=MerchantDictionary(dictionary_path)
        self.window=tk.Toplevel(parent);self.window.title("가맹점 사전 · 사용자 확인");self.window.geometry("660x450");self.window.minsize(560,380)
        self.window.transient(parent)
        self.raw_source=raw_merchant if isinstance(raw_merchant,str) and raw_merchant.strip() else None
        self.original=tk.StringVar(value=self.raw_source or "")
        self.correction=tk.StringVar()
        self.issuer=tk.StringVar(value=next((k for k,v in LABELS.items() if v==issuer),"전체/미지정"))
        self.status=tk.StringVar(value="사전은 정정 후보만 제안하며 원본·엑셀·검산 상태는 변경하지 않습니다.")
        self.saved=None;self.suggestions=()
        frame=ttk.Frame(self.window,padding=16);frame.pack(fill="both",expand=True)
        frame.columnconfigure(1,weight=1);frame.rowconfigure(4,weight=1)
        ttk.Label(frame,text="원문 OCR 문자열(그대로 유지)").grid(row=0,column=0,sticky="w")
        self.original_entry=ttk.Entry(frame,textvariable=self.original,state="readonly" if self.raw_source is not None else "normal")
        self.original_entry.grid(row=0,column=1,columnspan=2,sticky="ew",pady=4)
        ttk.Label(frame,text="카드사 (선택)").grid(row=1,column=0,sticky="w")
        ttk.Combobox(frame,textvariable=self.issuer,values=tuple(LABELS),state="readonly",width=18).grid(row=1,column=1,sticky="w")
        self.search_button=ttk.Button(frame,text="사전 후보 찾기",command=self.search);self.search_button.grid(row=1,column=2,sticky="e")
        ttk.Label(frame,text="후보 선택은 저장 또는 사용자 확인이 아닙니다.",wraplength=600).grid(row=3,column=0,columnspan=3,sticky="w",pady=(9,0))
        self.listbox=tk.Listbox(frame,height=7,exportselection=False)
        self.listbox.grid(row=4,column=0,columnspan=2,sticky="nsew",pady=4)
        self.choose_button=ttk.Button(frame,text="선택한 후보 입력",command=self.choose);self.choose_button.grid(row=4,column=2,sticky="ne",padx=(8,0))
        ttk.Label(frame,text="직접 확인한 상호").grid(row=5,column=0,sticky="w")
        ttk.Entry(frame,textvariable=self.correction).grid(row=5,column=1,columnspan=2,sticky="ew",pady=6)
        ttk.Label(frame,textvariable=self.status,wraplength=600).grid(row=6,column=0,columnspan=3,sticky="w",pady=(6,8))
        self.confirm_button=ttk.Button(frame,text="확인 후 사전에 저장",command=self.confirm);self.confirm_button.grid(row=7,column=1,sticky="e")
        self.cancel_button=ttk.Button(frame,text="닫기 (저장 안 함)",command=self.cancel);self.cancel_button.grid(row=7,column=2,sticky="e",padx=(8,0))
        self.window.protocol("WM_DELETE_WINDOW",self.cancel)
        # A changed key invalidates old displayed suggestions.
        self.original.trace_add("write",self._invalidate)
        self.issuer.trace_add("write",self._invalidate)
    def _invalidate(self,*_):
        self.suggestions=();self.listbox.delete(0,tk.END)
        self.correction.set("")
        self.status.set("입력 변경됨. 원문과 확인 상호를 다시 확인하세요.")
    def _raw(self):
        if self.raw_source is not None:
            if self.original.get()!=self.raw_source:raise DictionaryError("원문 근거가 변경되었습니다. 저장하지 않았습니다.")
            return self.raw_source
        return self.original.get()
    def search(self):
        self.suggestions=();self.listbox.delete(0,tk.END)
        try:r=self.dictionary.suggest(self._raw(),LABELS[self.issuer.get()])
        except (DictionaryError,KeyError) as e:self.status.set(str(e));return
        self.suggestions=r.candidates
        for s in self.suggestions:
            label="문자열 일치" if s.relation=="exact" else f"유사 {s.score:.0%}"
            self.listbox.insert(tk.END,f"{label} · {s.original} → {s.correction}  (이전 사용자 확인, {s.issuer or '카드사 미지정'})")
        if not self.suggestions:self.status.set("저장된 후보 없음. 원문 확인 후 직접 입력하세요.")
        elif r.ambiguous:self.status.set("서로 다른 후보가 있습니다. 원본 없이 선택하지 마세요.")
        else:self.status.set("후보는 참고입니다. 원본을 직접 확인해야 저장할 수 있습니다.")
    def choose(self):
        ix=self.listbox.curselection()
        if ix and ix[0]<len(self.suggestions):
            self.correction.set(self.suggestions[ix[0]].correction)
            self.status.set("사전 후보를 입력했습니다. 직접 확인 전에는 저장하지 않습니다.")
    def confirm(self):
        try:
            raw=self._raw(); corrected=self.correction.get();issuer=LABELS[self.issuer.get()]
            if not raw.strip() or not corrected.strip():raise DictionaryError("원문과 확인 상호를 입력하세요.")
        except (DictionaryError,KeyError) as e:self.status.set(str(e));return
        message=f"원문: {raw}\n확인 상호: {corrected}\n카드사: {self.issuer.get()}\n\n원문 증빙을 직접 대조했습니까? 로컬 사전에만 저장하며 원본 OCR, 엑셀, 검산 결과는 바뀌지 않습니다."
        if not messagebox.askyesno("사용자 직접 확인",message,parent=self.window):
            self.status.set("확인하지 않았습니다. 저장하지 않았습니다.");return
        try:
            self.saved=self.dictionary.confirm(raw,corrected,issuer,confirmed=True,original_origin="source_linked" if self.raw_source is not None else "user_entered")
        except (DictionaryError,KeyError) as e:self.status.set(str(e));return
        self.status.set("사용자 확인 후보를 로컬 사전에 저장했습니다. 원본·엑셀·검산 상태는 변경하지 않았습니다.")
    def cancel(self):
        self.window.destroy()

def open_dialog(parent,raw_merchant=None,issuer=None,dictionary_path=None):
    """No source value is inferred if absent. Return controller for host/UI test."""
    dialog=MerchantDialog(parent,raw_merchant,issuer,dictionary_path)
    return dialog

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--dictionary",type=Path,help="local dictionary path")
    args=ap.parse_args()
    root=tk.Tk();root.withdraw()
    dialog=open_dialog(root,dictionary_path=args.dictionary)
    dialog.window.bind("<Destroy>",lambda event:root.quit() if event.widget==dialog.window else None)
    root.mainloop();root.destroy()
if __name__=="__main__":main()