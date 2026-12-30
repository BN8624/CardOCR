"""CardOCR prototype CLI: local PDF -> local CPU OCR -> Rust validation / Excel.
Requires OS-level network isolation on Linux and a disconnected Windows preflight. Local temp files are removed on normal/handled exit."""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
BASE=Path(__file__).resolve().parent
ROOT=BASE.parent
def locate_core(explicit=None):
    if explicit:
        p=Path(explicit)
        if p.is_file():return p
        raise RuntimeError("선택한 검산 실행 파일을 찾지 못했습니다.")
    suffix=".exe" if os.name=="nt" else ""
    candidates=[ROOT/f"cardocr-core{suffix}",BASE/f"cardocr-core{suffix}",BASE/"core"/"target"/"release"/f"cardocr-core{suffix}"]
    for p in candidates:
        if p.is_file():return p
    raise RuntimeError("Rust 검산 실행 파일이 없습니다. 설치 안내의 빌드·초기 설정을 확인하세요.")
def output_core(parsed_path,output,draft,core,review=False):
    command=[str(core),str(parsed_path),str(output)]
    if draft:command.append("--draft")
    if review:command.append("--review")
    proc=subprocess.run(command,capture_output=True,encoding="utf-8",errors="replace")
    if proc.returncode not in (0,2):
        raise RuntimeError("검산/엑셀 저장에 실패했습니다. 출력 파일 존재 여부와 설치를 확인하세요.")
    try:s=json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError,IndexError):raise RuntimeError("검산 결과를 읽지 못했습니다.")
    return proc.returncode,s
def fingerprint(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.digest()
def snapshot_input(pdf,folder):
    if pdf.stat().st_size>300*1024*1024:
        raise ValueError("300MB를 초과한 파일은 처리하지 않습니다.")
    dest=folder/"input_snapshot.pdf"
    with pdf.open("rb") as f, dest.open("xb") as g:
        before=os.fstat(f.fileno())
        shutil.copyfileobj(f,g,1024*1024)
        after=os.fstat(f.fileno())
    if before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns:
        raise RuntimeError("변환 시작 중 원본 PDF가 변경되었습니다. 원본을 저장한 뒤 다시 시도하세요.")
    original=fingerprint(dest)
    if fingerprint(pdf)!=original:
        raise RuntimeError("변환 시작 중 원본 PDF가 변경되었습니다. 원본을 저장한 뒤 다시 시도하세요.")
    return dest,original
def unreadable_report(page_count,errors,issuer="UNKNOWN"):
    return {"schema":1,"issuer":issuer,"layout":"원본 인식 미완료","source_page_count":page_count,
            "rows":[],"adjustments":[],"checks":[],"errors":list(errors),"warnings":[],
            "covered_pages":[],"excluded_pages":[]}

def convert(input_pdf,output,issuer="auto",draft=False,threads=2,core=None,verified_segments=None,review=False):
    if draft and review:raise ValueError("미검증 출력과 검토필요 출력은 함께 사용할 수 없습니다.")
    from ocr_worker import run, isolate_worker
    isolate_worker()  # Fail before reading input or importing parsers.
    from dispatch import parse_document, identify
    from period_context import validate_segments
    if verified_segments:
        verified_segments=validate_segments(verified_segments)
        if issuer not in ("auto","HYUNDAI"):
            raise ValueError("명시 연월 입력은 현대카드의 해당 서식에만 사용할 수 있습니다.")
    start=time.monotonic()
    pdf=Path(input_pdf);out=Path(output)
    if pdf.suffix.lower()!=".pdf" or not pdf.is_file():
        raise ValueError("읽을 PDF를 선택하세요.")
    if out.suffix.lower()!=".xlsx":raise ValueError("엑셀 출력 파일 확장자는 .xlsx여야 합니다.")
    if not out.parent.is_dir():raise ValueError("출력 폴더가 존재하지 않습니다.")
    if out.exists():raise ValueError("출력 파일이 이미 있습니다. 다른 이름을 선택하세요.")
    exe=locate_core(core)
    with tempfile.TemporaryDirectory(prefix="cardocr_private_") as tmp:
        safe=Path(tmp); ocr=safe/"ocr.json"; data=safe/"parsed.json"
        if sys.platform=="win32":
            # Windows allows only bundled, pre-hashed synthetic documents.
            from offline_windows import assert_trial_pdf
            assert_trial_pdf(pdf)
            source=pdf;original=fingerprint(pdf)
        else:
            source,original=snapshot_input(pdf,safe)
        # Review mode can retain the verified OCR prefix after an identified page
        # recognition failure. A missing model/network guard/setup failure never
        # becomes a seemingly successful review workbook.
        page_dir=safe/"ocr_pages"
        page_failure=None
        try:
            run(source,ocr,dpi=300,render_dir=safe/"render",page_json_dir=page_dir if review else None,threads=threads)
        except ValueError as exc:
            if not review or re.fullmatch(r"[0-9]{1,3}쪽(에서 판독한 글자가 없습니다\.| 글자 위치/점수 오류)",str(exc)) is None:
                raise
            page_failure=int(re.match(r"[0-9]+",str(exc))[0])
        ocr_elapsed=time.monotonic()-start
        if page_failure is None:
            doc=json.loads(ocr.read_text(encoding="utf-8"))
            physical_count=len(doc["pages"])
        else:
            import pypdfium2 as pdfium
            with pdfium.PdfDocument(str(source)) as pdf_doc:physical_count=len(pdf_doc)
            pages=[]
            for i in range(1,page_failure):
                path=page_dir/f"p{i:03}.json"
                if not path.is_file():break
                page=json.loads(path.read_text(encoding="utf-8"))
                if page.get("page")!=i:break
                pages.append(page)
            doc={"schema":1,"dpi":300,"engine":"rapidocr-ppocrv5-korean-cpu","pages":pages}
        # Internal source snapshot only, not returned in the parsed workbook JSON.
        # Allow a parser to verify originally blank ancillary ROI at native geometry.
        doc["_source_pdf"]=str(source)
        # Incomplete pages invalidate the document-wide period attestation.
        if verified_segments and page_failure is None:
            if issuer=="auto" and identify(doc)[0]!="HYUNDAI":
                raise ValueError("현대카드 서식으로 확인되지 않아 입력한 연월을 적용하지 않았습니다.")
            if any(x["start_page"]>physical_count for x in verified_segments):
                raise ValueError("입력한 현대 구간 시작 쪽이 PDF 전체 쪽수를 벗어났습니다.")
            doc["verified_segments"]=verified_segments
        # Never log raw third-party exceptions or pretend an empty report has data.
        try:
            with contextlib.redirect_stdout(sys.stderr):
                result=parse_document(doc,issuer)
        except ValueError:
            if not review:raise
            detected,_=identify(doc)
            confirmed=detected if issuer in ("auto",detected) else None
            result=unreadable_report(physical_count,["카드사/서식 또는 거래행을 안전하게 식별하지 못했습니다. 원본 범위와 카드사를 확인하세요."],confirmed or "UNKNOWN")
        if page_failure is not None:
            result["source_page_count"]=physical_count
            result.setdefault("errors",[]).append(f"원본 {page_failure}~{physical_count}쪽 판독 미완료. 해당 페이지의 거래 행수/금액은 확인하지 못했습니다.")
            if verified_segments:result["errors"].append("일부 페이지 미판독으로 입력한 청구월/이용연도를 적용하지 않았습니다.")
            # The retained prefix is not proof of full scope. Do not offer inverse
            # candidates, date fallbacks based on max observed date, or normal status.
            for check in result.get("checks",[]):check["candidate_scope_verified"]=False
            for row in result.get("rows",[])+result.get("adjustments",[]):
                if row.get("date_source")=="policy_latest_printed":
                    row.setdefault("field_issues",{}).setdefault("date",[]).append("일부 페이지 미판독으로 명세서 이용일 최댓값 확정 불가")
        data.write_text(json.dumps(result,ensure_ascii=False),encoding="utf-8")
        if fingerprint(pdf)!=original:
            raise RuntimeError("변환 도중 원본 PDF가 변경되었습니다. 기존 결과는 저장하지 않았습니다.")
        code,summary=output_core(data,out,draft,exe,review)
        summary["ocr_seconds"]=round(ocr_elapsed,1)
        summary["total_seconds"]=round(time.monotonic()-start,1)
    return code,summary
def main():
    p=argparse.ArgumentParser(description="카드 명세서 OCR · 로컬 변환기(시험판)")
    p.add_argument("pdf");p.add_argument("xlsx")
    p.add_argument("--issuer",default="auto",choices=["auto","NH","SHINHAN","HYUNDAI","SAMSUNG","KB"])
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--draft",action="store_true",help="구형 미검증 시험 출력(업무 반영 금지)")
    mode.add_argument("--review",action="store_true",help="검산 실패 시 미판독 빈칸/사유를 별도 _검토필요 Excel로 저장")
    p.add_argument("--threads",type=int,default=2,choices=[1,2,4])
    p.add_argument("--core")
    p.add_argument("--verified-segments-json", help="현대카드의 확인한 연월 JSON 목록(원문에 없는 값만)")
    a=p.parse_args()
    try:
        from period_context import load_segments
        ctx=load_segments(a.verified_segments_json)
        code,result=convert(a.pdf,a.xlsx,a.issuer,a.draft,a.threads,a.core,ctx,a.review)
        print(json.dumps(result,ensure_ascii=False))
        return code
    except (ValueError,RuntimeError) as ex:
        # App-generated messages above do not include the PDF content. For local troubleshooting only.
        print(json.dumps({"status":"중단","errors":[str(ex)],"output":None},ensure_ascii=False))
        return 1
    except BaseException:
        print(json.dumps({"status":"중단","errors":["PDF 또는 OCR/서식 처리 오류. 원본 및 설치 상태를 확인하세요."],"output":None},ensure_ascii=False))
        return 1
if __name__=="__main__":sys.exit(main())
