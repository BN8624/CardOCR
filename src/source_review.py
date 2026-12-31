"""Local review source-page viewer. No OCR, URLs, shell launches or guessed locations."""
from __future__ import annotations
import hashlib
import re
import sys
from pathlib import Path
from dataclasses import dataclass

MAX_BYTES=300*1024*1024

class SourceLinkError(ValueError):pass

@dataclass(frozen=True)
class SourceItem:
    item_id:str
    excel_location:str
    field:str
    reason:str
    page:int|None
    raw_merchant:str|None
    issuer:str|None

def items_from_summary(summary):
    count=summary.get("source_pages")
    if type(count) is not int or not 1<=count<=200:
        raise SourceLinkError("원본 전체 쪽수 미확정")
    values=summary.get("review_source_items")
    if not isinstance(values,list):
        raise SourceLinkError("검토 위치 연결 정보가 없습니다.")
    out=[]; seen=set()
    for v in values:
        if not isinstance(v,dict):
            raise SourceLinkError("검토 위치 연결 정보 오류")
        i=v.get("item_id")
        if not isinstance(i,str) or not i or i in seen:
            raise SourceLinkError("검토 항목 식별 정보 오류")
        seen.add(i)
        page=v.get("page")
        if type(page) is not int or not 1<=page<=count:page=None
        def text(key):
            value=v.get(key)
            return value if isinstance(value,str) else ""
        out.append(SourceItem(i,text("excel_location"),text("field"),text("reason"),page,
                              text("raw_merchant") or None,text("issuer") or None))
    return count,tuple(out)

def read_bound_pdf(path,expected,loader=None):
    """Compare exact bytes, render these bytes only. No path from workbook/JSON."""
    p=Path(path)
    if not p.is_absolute() or p.suffix.lower()!=".pdf" or not p.is_file():
        raise SourceLinkError("원본 PDF 경로를 확인할 수 없습니다.")
    if not isinstance(expected,str) or re.fullmatch(r"[0-9a-f]{64}",expected) is None:
        raise SourceLinkError("변환 당시 원본 지문이 없습니다.")
    if loader is None:
        if sys.platform=="win32":
            from offline_windows import read_trial_pdf
            loader=read_trial_pdf
        else:
            from offline_linux import install
            install()
            def loader(f):
                with f.open("rb") as stream:return stream.read(MAX_BYTES+1)
    data=loader(p)
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES or hashlib.sha256(data).hexdigest()!=expected:
        raise SourceLinkError("변환 당시 원본과 일치하지 않습니다. 원본을 다시 확인하세요.")
    return data

def render_page(data,page,count):
    """PDFium is initialized only after Windows trial guard / Linux isolation."""
    import pypdfium2 as pdf
    doc=pdf.PdfDocument(data)
    try:
        if len(doc)!=count or type(page) is not int or not 1<=page<=len(doc):
            raise SourceLinkError("원본 PDF 물리 쪽 정보가 일치하지 않습니다.")
        source=doc[page-1]
        try:
            w,h=source.get_size()
            if w<=0 or h<=0:raise SourceLinkError("원본 쪽 크기 미확정")
            bmp=source.render(scale=min(1300/max(w,h),2.0))
            try:return bmp.to_pil().convert("RGB").copy()
            finally:bmp.close()
        finally:source.close()
    finally:doc.close()

class SourceSession:
    def __init__(self,path,summary,*,loader=None,renderer=None):
        self.path=Path(path)
        self.digest=summary.get("source_pdf_sha256")
        if not isinstance(self.digest,str) or re.fullmatch(r"[0-9a-f]{64}",self.digest) is None:
            raise SourceLinkError("변환 당시 원본 지문이 없습니다.")
        self.count,self.items=items_from_summary(summary)
        self._items={item.item_id:item for item in self.items}
        self._loader=loader; self._renderer=renderer or render_page
    def open_item(self,item_id):
        item=self._items.get(item_id)
        if item is None or item.page is None:
            raise SourceLinkError("원본 물리 쪽 미확정: 자동 이동할 수 없습니다.")
        data=read_bound_pdf(self.path,self.digest,self._loader)
        return self._renderer(data,item.page,self.count)

def open_window(parent,session,*,merchant_callback=None):
    import tkinter as tk
    from tkinter import ttk
    from PIL import ImageTk
    window=tk.Toplevel(parent);window.title("검토 항목 · 원본 PDF 연결");window.geometry("1120x820")
    ttk.Label(window,text="변환 당시 위치 기준 · Excel 정렬 후 셀 주소가 바뀔 수 있습니다. 원본 페이지는 물리 쪽 기준입니다.",
              wraplength=1080).pack(fill="x",padx=8,pady=6)
    list_frame=ttk.Frame(window);list_frame.pack(fill="x",padx=8)
    list_frame.columnconfigure(0,weight=1)
    tree=ttk.Treeview(list_frame,columns=("loc","field","page","reason"),show="headings",height=7)
    for col,label,width in [("loc","최초 Excel 위치",230),("field","검토 항목",160),("page","원본 쪽",100),("reason","사유",550)]:
        tree.heading(col,text=label);tree.column(col,width=width,stretch=(col=="reason"))
    list_scroll=ttk.Scrollbar(list_frame,orient="vertical",command=tree.yview)
    tree.configure(yscrollcommand=list_scroll.set);tree.grid(row=0,column=0,sticky="ew");list_scroll.grid(row=0,column=1,sticky="ns")
    for item in session.items:
        tree.insert("","end",iid=item.item_id,values=(item.excel_location,item.field,item.page if item.page is not None else "미확정",item.reason))
    dictionary_button=None
    def open_merchant():
        sel=tree.selection()
        item=session._items.get(sel[0]) if sel else None
        if item and item.item_id.endswith(":merchant") and merchant_callback is not None:
            merchant_callback(item)
    if merchant_callback is not None:
        dictionary_button=ttk.Button(window,text="\uc120\ud0dd \uac00\ub9f9\uc810 \uc0ac\uc804 \ud655\uc778 (\ubcc4\ub3c4 \uc800\uc7a5)",command=open_merchant,state="disabled")
        dictionary_button.pack(anchor="e",padx=8,pady=4)
    status=tk.StringVar(value="검토 항목을 선택하세요.")
    ttk.Label(window,textvariable=status,wraplength=1080).pack(fill="x",padx=8,pady=4)
    holder=ttk.Frame(window);holder.pack(fill="both",expand=True,padx=8,pady=4)
    canvas=tk.Canvas(holder,background="#e8e8e8");ys=ttk.Scrollbar(holder,orient="vertical",command=canvas.yview)
    xs=ttk.Scrollbar(holder,orient="horizontal",command=canvas.xview)
    canvas.configure(yscrollcommand=ys.set,xscrollcommand=xs.set)
    holder.columnconfigure(0,weight=1);holder.rowconfigure(0,weight=1)
    canvas.grid(row=0,column=0,sticky="nsew");ys.grid(row=0,column=1,sticky="ns");xs.grid(row=1,column=0,sticky="ew")
    def selected(*_):
        canvas.delete("all");canvas.image=None
        sel=tree.selection()
        if dictionary_button is not None:
            item=session._items.get(sel[0]) if sel else None
            dictionary_button.configure(state="normal" if item and item.item_id.endswith(":merchant") else "disabled")
        if not sel:return
        try:
            img=session.open_item(sel[0]);photo=ImageTk.PhotoImage(img)
            canvas.image=photo;canvas.create_image(0,0,anchor="nw",image=photo)
            canvas.configure(scrollregion=(0,0,img.width,img.height));canvas.xview_moveto(0);canvas.yview_moveto(0)
            item=session._items[sel[0]];status.set(f"원본 {item.page}쪽 · 변환 당시 PDF 지문 일치")
        except Exception as exc:
            # Never show third-party error strings, which can contain raw paths.
            status.set(str(exc) if isinstance(exc,SourceLinkError) else "원본 페이지를 열 수 없습니다. 파일/설치 상태를 확인하세요.")
    tree.bind("<<TreeviewSelect>>",selected)
    return window
