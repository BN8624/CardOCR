"""Local Windows graphical wrapper. Conversion runs off the UI thread."""
from __future__ import annotations
import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from period_context import parse_segments_text

BASE=Path(__file__).resolve().parent
class App:
    def __init__(self,root):
        self.root=root;root.title("카드 명세서 OCR · 시험판");root.geometry("760x510");root.minsize(700,455)
        self.path=tk.StringVar(value=str(BASE/"synthetic"/"synthetic_explicit_month_ok.pdf") if sys.platform=="win32" else "");self.out=tk.StringVar();self.issuer=tk.StringVar(value="자동 판별")
        self.review=tk.BooleanVar(value=True);self.status=tk.StringVar(value="PDF를 선택하세요.")
        self.q=queue.Queue();self.running=False;self.source_session=None;self._pending_source=None;self._pending_output=None
        self.period_context=[];self.period_text=tk.StringVar(value="연월 직접 입력")
        self.path.trace_add("write",self.clear_periods)
        box=ttk.Frame(root,padding=22);box.pack(fill="both",expand=True);box.columnconfigure(1,weight=1)
        ttk.Label(box,text="카드 명세서 → 엑셀",font=("맑은 고딕",18,"bold")).grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,14))
        self.merchant_btn=ttk.Button(box,text="가맹점 사전 (별도 확인)",command=self.open_merchant_dictionary)
        self.merchant_btn.grid(row=0,column=2,sticky="e",pady=(0,14))
        ttk.Label(box,text="로컬 CPU OCR · Windows: 동봉 가상 PDF 전용 · 실제 명세서 차단").grid(row=1,column=0,columnspan=3,sticky="w",pady=(0,18))
        ttk.Label(box,text="원본 PDF").grid(row=2,column=0,sticky="w")
        ttk.Entry(box,textvariable=self.path).grid(row=2,column=1,sticky="ew",padx=10);ttk.Button(box,text="찾아보기",command=self.open).grid(row=2,column=2)
        ttk.Label(box,text="저장 Excel").grid(row=3,column=0,sticky="w",pady=10)
        ttk.Entry(box,textvariable=self.out).grid(row=3,column=1,sticky="ew",padx=10);ttk.Button(box,text="저장 위치",command=self.save).grid(row=3,column=2)
        ttk.Label(box,text="카드사").grid(row=4,column=0,sticky="w")
        choices=["자동 판별","농협","신한","현대","삼성","국민"]
        ttk.Combobox(box,textvariable=self.issuer,values=choices,state="readonly",width=18).grid(row=4,column=1,sticky="w",padx=10)
        ttk.Button(box,textvariable=self.period_text,command=self.set_periods).grid(row=4,column=2,sticky="e")
        ttk.Checkbutton(box,text="정상 검산 실패 시 _검토필요 Excel 저장 (미확정 빈칸·사유 표시)",variable=self.review).grid(row=5,column=0,columnspan=3,sticky="w",pady=15)
        self.btn=ttk.Button(box,text="변환 시작",command=self.start);self.btn.grid(row=6,column=0,columnspan=3,sticky="ew",pady=4)
        self.progress=ttk.Progressbar(box,mode="indeterminate");self.progress.grid(row=7,column=0,columnspan=3,sticky="ew",pady=(9,8))
        ttk.Label(box,textvariable=self.status,wraplength=660).grid(row=8,column=0,columnspan=3,sticky="w",pady=(0,8))
        self.log=tk.Text(box,height=7,wrap="word",font=("맑은 고딕",10),state="disabled");self.log.grid(row=9,column=0,columnspan=3,sticky="nsew");box.rowconfigure(9,weight=1)
        self.source_btn=ttk.Button(box,text="검토 항목 → 원본 PDF 쪽 보기",command=self.show_source_review,state="disabled")
        self.source_btn.grid(row=10,column=0,columnspan=3,sticky="ew",pady=(8,0))
        self.root.protocol("WM_DELETE_WINDOW",self.close)
    def show_source_review(self):
        if self.source_session is None:return
        from source_review import open_window
        try:
            open_window(self.root,self.source_session,merchant_callback=self.open_merchant_dictionary)
        except (ImportError,ValueError):
            messagebox.showerror("\uc6d0\ubcf8 \ud655\uc778","\uc6d0\ubcf8 \ubdf0\uc5b4 \uc2e4\ud589\uc744 \uc900\ube44\ud558\uc9c0 \ubabb\ud588\uc2b5\ub2c8\ub2e4. \uc124\uce58 \uc0c1\ud0dc\ub97c \ud655\uc778\ud558\uc138\uc694.",parent=self.root)
    def open_merchant_dictionary(self,item=None):
        if self.running:return
        from merchant_dictionary_ui import open_dialog
        from merchant_dictionary import DictionaryError,ISSUERS
        mapping={"\ub18d\ud611":"NH","\uc2e0\ud55c":"SHINHAN","\ud604\ub300":"HYUNDAI","\uc0bc\uc131":"SAMSUNG"}
        raw=None;issuer=mapping.get(self.issuer.get())
        if item is not None:
            if not item.item_id.endswith(":merchant"):return
            raw=item.raw_merchant
            issuer=item.issuer if item.issuer in ISSUERS else None
        try:
            return open_dialog(self.root,raw_merchant=raw,issuer=issuer)
        except (DictionaryError,OSError):
            messagebox.showerror("\uac00\ub9f9\uc810 \uc0ac\uc804","\ub85c\uceec \uc0ac\uc804 \uacbd\ub85c/\ud30c\uc77c\uc744 \ud655\uc778\ud558\uc138\uc694. \uc0ac\uc804\uc740 \ubcc0\ud658 \uacb0\uacfc\ub97c \ubcc0\uacbd\ud558\uc9c0 \uc54a\uc2b5\ub2c8\ub2e4.",parent=self.root)
    def clear_periods(self,*args):
        self.period_context=[];self.period_text.set("연월 직접 입력")
    def set_periods(self):
        if self.running:return
        if self.issuer.get() not in ("현대","자동 판별"):
            messagebox.showwarning("현대카드 전용","현대카드의 원문 연월이 없을 때만 직접 확인한 값을 입력할 수 있습니다.");return
        default="; ".join(f"{v['start_page']},{v['statement_month']},{v['transaction_year']}" for v in self.period_context)
        raw=simpledialog.askstring("현대카드 연월 직접 입력","문서 구간 시작 쪽,청구월,해당 구간의 미기재 이용일 연도. 여러 구간은 ; 로 분리합니다. 예: 1,2032-01,2031; 4,2032-02,2031\n원본 외부의 증빙을 직접 확인한 경우만 입력. 여러 거래연도가 섞이면 입력하지 마세요. 공란이면 초기화.",initialvalue=default,parent=self.root)
        if raw is None:return
        if not raw.strip():self.clear_periods();return
        confirmed=messagebox.askyesno("연월 직접 확인","각 구간의 청구월 및 연도가 없는 모든 이용일의 실제 연도를 확인했습니까? 할부 원거래일의 연도도 직접 확인해야 합니다.")
        try:ctx=parse_segments_text(raw,confirmed)
        except ValueError as e:messagebox.showerror("연월 입력",str(e));return
        self.period_context=ctx;self.period_text.set(f"연월 입력 {len(ctx)}구간")
    def open(self):
        if self.running:return
        p=filedialog.askopenfilename(initialdir=str(BASE/"synthetic"),filetypes=[("가상 시험 PDF","*.pdf")])
        if p:self.path.set(p);self.out.set(str(Path(p).with_name(Path(p).stem+"_변환.xlsx")))
    def save(self):
        if self.running:return
        p=filedialog.asksaveasfilename(defaultextension=".xlsx",filetypes=[("Excel 파일","*.xlsx")],initialfile=Path(self.out.get()).name)
        if p:self.out.set(p)
    def show(self,s):
        self.log.configure(state="normal");self.log.delete("1.0","end");self.log.insert("1.0",s);self.log.configure(state="disabled")
    def start(self):
        if self.running:return
        self.source_session=None;self.source_btn.configure(state="disabled")
        self._pending_source=None;self._pending_output=None
        if not Path(self.path.get()).is_file() or not self.out.get().strip():
            messagebox.showwarning("확인","PDF와 엑셀 저장 위치를 선택하세요.");return
        if sys.platform=="win32":
            if not messagebox.askokcancel("오프라인 시험","동봉 가상 명세서만 시험할 수 있습니다. 인터넷/Wi-Fi/LAN 및 VPN 연결을 끄고, 변환 종료까지 연결하지 마세요. Windows 네이티브 송신 차단은 아직 독립 검증되지 않았습니다."):
                return
        mapping={"자동 판별":"auto","농협":"NH","신한":"SHINHAN","현대":"HYUNDAI","삼성":"SAMSUNG","국민":"KB"}
        self._pending_source=Path(self.path.get()).resolve()
        self._pending_output=Path(self.out.get()).resolve()
        args=[sys.executable,str(BASE/"convert.py"),str(self._pending_source),str(self._pending_output),"--issuer",mapping[self.issuer.get()]]
        if self.review.get():args.append("--review")
        if self.period_context:
            if self.issuer.get() not in ("현대","자동 판별"):
                messagebox.showwarning("확인","다른 카드사에는 현대 입력 연월을 적용하지 않습니다.");return
            args.extend(["--verified-segments-json",json.dumps(self.period_context)])
        self.running=True;self.btn.configure(state="disabled");self.status.set("로컬 OCR 및 원본 검산 중… 페이지 수에 따라 수분 걸릴 수 있습니다.");self.progress.start(25);self.show("")
        def worker():
            try:
                flags=subprocess.CREATE_NO_WINDOW if sys.platform=="win32" else 0
                job=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding="utf-8",errors="replace",creationflags=flags)
                def logs():
                    for line in job.stderr:
                        if line.startswith("page="):self.q.put(("progress",line.strip()))
                t=threading.Thread(target=logs,daemon=True);t.start()
                txt=job.stdout.read();job.wait();t.join()
                try:r=json.loads(txt.strip().splitlines()[-1])
                except Exception:r={"status":"중단","errors":["변환 작업의 결과를 읽지 못했습니다."],"output":None}
                self.q.put(("result",r))
            except Exception:self.q.put(("result",{"status":"중단","errors":["변환 실행에 실패했습니다. 설치를 확인하세요."]}))
        threading.Thread(target=worker,daemon=True).start();self.root.after(100,self.poll)
    def poll(self):
        while not self.q.empty():
            kind,value=self.q.get()
            if kind=="progress":
                self.status.set("페이지 OCR 진행: "+value.split(" ",1)[0].removeprefix("page="))
            elif kind=="result":
                r=value;self.running=False;self.btn.configure(state="normal");self.progress.stop()
                output=r.get("output");errors=r.get("errors",[]);warnings=r.get("warnings",[])
                self.status.set(f"{r.get('status','중단')} · {r.get('rows',0)}행 · 원본 대조 {r.get('passed_checks',0)}/{r.get('checks',0)} · {r.get('total_seconds','?')}초")
                parts=[]
                if output:parts.append("파일: "+output)
                if r.get("policy_date_rows",0):parts.append(f"원문에 날짜가 없는 부수항목 {r['policy_date_rows']}행의 이용일은 지정한 업무규칙으로 보완했습니다. 적요 출처를 확인하세요.")
                if r.get("user_supplied_period_rows",0):parts.append("일부 이용일/청구월은 사용자가 직접 제공한 값입니다. 적요의 출처를 확인하세요.")
                if r.get("review_saved"):
                    try:
                        from source_review import SourceSession
                        expected=self._pending_output.with_name(self._pending_output.stem+"_검토필요.xlsx")
                        if not output or Path(output).resolve()!=expected or not expected.is_file():
                            raise ValueError("검토필요 파일 연결 불일치")
                        self.source_session=SourceSession(self._pending_source,r)
                        self.source_btn.configure(state="normal")
                    except (ValueError,TypeError,AttributeError,OSError):
                        self.source_session=None
                        self.source_btn.configure(state="disabled")
                    parts.append(f"미확정 {r.get('review_unknown_cells',0)}칸 · {r.get('review_affected_rows',0)}행 · 미확정 쪽 {r.get('unread_pages',0)}개 · 역산 참고 {r.get('review_candidate_count',0)}건. 검토필요 탭에서 변환 당시 사유와 확정부분합을 확인하세요. 행·페이지 누락은 별도 표시됩니다. 정상 검산완료 파일이 아닙니다.")
                if r.get("status")=="미검증":parts.append("검산이 끝나지 않은 자료입니다. 정상 회계 자료로 사용하지 마세요.")
                parts+=["확인: "+str(x) for x in errors[:25]]+["안내: "+str(x) for x in warnings[:15]]
                if not output:parts.append("정상 결과를 저장하지 않았습니다.")
                self.show("\n".join(parts))
        if self.running:self.root.after(100,self.poll)
    def close(self):
        if self.running:
            messagebox.showinfo("변환 중","원본을 처리하는 중입니다. 작업이 끝난 후 닫으세요.");return
        self.root.destroy()
if __name__=="__main__":
    root=tk.Tk();App(root);root.mainloop()
