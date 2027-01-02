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
def publish_local_core_result(pdf,original,out,staged,code,summary):
    """Publish only the staged Rust workbook after final source validation."""
    from local_windows_pdf import local_path
    local_path(pdf,kind="file")
    if fingerprint(pdf)!=original:raise RuntimeError("Source PDF changed during conversion")
    from output_validation import expected_review,validated_output
    if os.path.lexists(out) or os.path.lexists(expected_review(out)):
        raise RuntimeError("Local output path changed or already exists")
    produced,review=validated_output(code,summary,staged)
    target=expected_review(out) if review else out
    local_path(target,kind="output")
    # This entry point is Windows-only: rename cannot replace an existing path.
    os.rename(produced,target)
    summary["output"]=str(target)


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

def convert(input_pdf,output,issuer="auto",draft=False,threads=2,core=None,verified_segments=None,review=False,local_pdf=False,verified_segments_source_sha256=None,ask_year=None):
    from ocr_worker import _windows_local_mode
    if local_pdf and sys.platform!="win32":raise ValueError("Windows local selection only")
    token=_windows_local_mode.set(bool(local_pdf))
    try:
        if verified_segments_source_sha256 is None:
            return _convert(input_pdf,output,issuer,draft,threads,core,verified_segments,review,local_pdf,**({"ask_year":ask_year} if ask_year else {}))
        return _convert(input_pdf,output,issuer,draft,threads,core,verified_segments,review,local_pdf,verified_segments_source_sha256,**({"ask_year":ask_year} if ask_year else {}))
    finally:_windows_local_mode.reset(token)

def _convert(input_pdf,output,issuer,draft,threads,core,verified_segments,review,local_pdf,verified_segments_source_sha256=None,ask_year=None):
    if draft and review:raise ValueError("미검증 출력과 검토필요 출력은 함께 사용할 수 없습니다.")
    from ocr_worker import run, isolate_worker
    isolate_worker()  # Fail before reading input or importing parsers.
    from dispatch import parse_document, identify
    from period_context import validate_segments,scan_date
    if verified_segments:
        verified_segments=validate_segments(verified_segments)
        if issuer not in ("auto","HYUNDAI"):
            raise ValueError("명시 연월 입력은 현대카드의 해당 서식에만 사용할 수 있습니다.")
    start=time.monotonic()
    pdf=Path(input_pdf);out=Path(output)
    if local_pdf:
        from local_windows_pdf import local_path
        pdf=local_path(pdf,kind="file")
        out=local_path(out,kind="output")
        # Check the already-installed pinned local models before reading PDF bytes.
        from model_setup import MODEL_DIR,MODELS,checked_paths
        try:
            local_path(MODEL_DIR,kind="directory")
            for name in MODELS:local_path(MODEL_DIR/name,kind="model")
            checked_paths()
        except (OSError,ValueError,RuntimeError):
            raise RuntimeError("\uc124\uce58\ub41c OCR \ubaa8\ub378\uc774 \uc5c6\uac70\ub098 \uc62c\ubc14\ub974\uc9c0 \uc54a\uc2b5\ub2c8\ub2e4. setup_windows.cmd\ub97c \uba3c\uc800 \uc2e4\ud589\ud558\uc138\uc694.") from None
    if pdf.suffix.lower()!=".pdf" or not pdf.is_file():
        raise ValueError("읽을 PDF를 선택하세요.")
    if out.suffix.lower()!=".xlsx":raise ValueError("엑셀 출력 파일 확장자는 .xlsx여야 합니다.")
    if not out.parent.is_dir():raise ValueError("출력 폴더가 존재하지 않습니다.")
    if out.exists():raise ValueError("출력 파일이 이미 있습니다. 다른 이름을 선택하세요.")
    exe=locate_core(core)
    with tempfile.TemporaryDirectory(prefix="cardocr_private_",dir=out.parent if local_pdf else None) as tmp:
        safe=Path(tmp); ocr=safe/"ocr.json"; data=safe/"parsed.json"
        trial_bytes=None
        if sys.platform=="win32":
            # Read once, hash these exact immutable synthetic bytes, and
            # render only them. A changed caller path is never reread by OCR.
            if local_pdf:
                from local_windows_pdf import read_local_pdf
                trial_bytes=read_local_pdf(pdf)
            else:
                from offline_windows import read_trial_pdf
                trial_bytes=read_trial_pdf(pdf)
            source=pdf;original=hashlib.sha256(trial_bytes).digest()
        else:
            source,original=snapshot_input(pdf,safe)
        if verified_segments_source_sha256 is not None or (local_pdf and verified_segments):
            if not local_pdf or not verified_segments or original.hex()!=verified_segments_source_sha256:
                raise ValueError("기간 확인 자료가 이 PDF 원본과 일치하지 않습니다.")
        # Review only: continue past page-local empty/invalid OCR. Model, PDF
        # rendering, security and IO failures still propagate to a hard stop.
        page_dir=safe/"ocr_pages"
        run(source,ocr,dpi=300,render_dir=safe/"render",page_json_dir=page_dir if (review or draft) else None,threads=threads,continue_unreadable_pages=review or draft,verified_pdf_bytes=trial_bytes)
        ocr_elapsed=time.monotonic()-start
        doc=json.loads(ocr.read_text(encoding="utf-8"))
        physical_count=len(doc["pages"])
        doc["_scan_date"]=scan_date(pdf.name)
        if trial_bytes is None:doc["_source_pdf"]=str(source)
        else:doc["_source_pdf_bytes"]=trial_bytes
        has_gap=any(pg.get("page_error") for pg in doc["pages"])
        # A document with unread pages is parsed page by page, which would ask again each time.
        if ask_year and not has_gap:doc["_ask_year"]=ask_year
        if verified_segments and not has_gap:
            if issuer=="auto" and identify(doc)[0]!="HYUNDAI":
                raise ValueError("현대카드 서식으로 확인되지 않아 입력한 연월을 적용하지 않았습니다.")
            if any(x["start_page"]>physical_count for x in verified_segments):
                raise ValueError("입력한 현대 구간 시작 쪽이 PDF 전체 쪽수를 벗어났습니다.")
            doc["verified_segments"]=verified_segments
        try:
            with contextlib.redirect_stdout(sys.stderr):
                if has_gap:
                    if not (review or draft):raise ValueError("일부 원본 페이지 미판독")
                    from gap_recovery import parse_gapped
                    result=parse_gapped(doc,issuer)
                else:result=parse_document(doc,issuer)
        except ValueError:
            if not (review or draft):raise
            detected,_=identify(doc)
            confirmed=detected if issuer in ("auto",detected) else None
            result=unreadable_report(physical_count,["카드사/서식 또는 거래행을 안전하게 식별하지 못했습니다. 원본 범위와 카드사를 확인하세요."],confirmed or "UNKNOWN")
            result["unread_pages"]=[{"page":pg["page"],"reason":"독립 서식/상세 범위 미확정"} for pg in doc["pages"]]
        if has_gap and verified_segments:result.setdefault("errors",[]).append("일부 페이지 미판독으로 입력한 청구월/이용연도를 적용하지 않았습니다.")
        data.write_text(json.dumps(result,ensure_ascii=False),encoding="utf-8")
        if local_pdf:local_path(pdf,kind="file")
        if fingerprint(pdf)!=original:
            raise RuntimeError("변환 도중 원본 PDF가 변경되었습니다. 기존 결과는 저장하지 않았습니다.")
        staged=safe/"converted.xlsx" if local_pdf else out
        code,summary=output_core(data,staged,draft,exe,review)
        if local_pdf:publish_local_core_result(pdf,original,out,staged,code,summary)
        if local_pdf or summary.get("review_saved"):
            summary["source_pdf_sha256"]=original.hex()
        summary["ocr_seconds"]=round(ocr_elapsed,1)
        summary["total_seconds"]=round(time.monotonic()-start,1)
    return code,summary
def ask_year(questions):
    """Ask the calling window through its pipes; silence or a broken pipe is no answer."""
    print("ask="+json.dumps(questions),file=sys.stderr,flush=True)
    try:return json.loads(sys.stdin.readline())
    except (ValueError,OSError,AttributeError):return []
def main():
    p=argparse.ArgumentParser(description="카드 명세서 OCR · 로컬 변환기(시험판)")
    p.add_argument("pdf");p.add_argument("xlsx")
    p.add_argument("--issuer",default="auto",choices=["auto","NH","SHINHAN","HYUNDAI","SAMSUNG","KB"])
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--draft",action="store_true",help="--review와 동일한 구형 이름(검토필요 안전 출력)")
    mode.add_argument("--review",action="store_true",help="검산 실패 시 미판독 빈칸/사유를 별도 _검토필요 Excel로 저장")
    p.add_argument("--threads",type=int,default=2,choices=[1,2,4])
    p.add_argument("--core")
    p.add_argument("--local-pdf",action="store_true",help="Convert an explicitly user-selected local Windows PDF; trial remains the default CLI mode")
    p.add_argument("--verified-segments-json", help="현대카드의 확인한 연월 JSON 목록(원문에 없는 값만)")
    p.add_argument("--verified-segments-source-sha256",help="Bind local period attestation to exact source PDF snapshot")
    p.add_argument("--ask-year",action="store_true",help="연도가 없는 명세서의 연도를 호출한 창에 묻습니다(stderr 질문, stdin 답)")
    a=p.parse_args()
    try:
        from period_context import load_segments
        ctx=load_segments(a.verified_segments_json)
        code,result=convert(a.pdf,a.xlsx,a.issuer,a.draft,a.threads,a.core,ctx,a.review,a.local_pdf,a.verified_segments_source_sha256,ask_year=ask_year if a.ask_year else None)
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
