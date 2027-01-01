"""Local CPU-only scanned statement reader. Does not upload files or fetch models."""
import argparse
from contextvars import ContextVar
import json
import math
import os
os.environ["ORT_DISABLE_TELEMETRY"] = "1"  # Before ANY ONNX Runtime import.
import sys
import tempfile
import time
from pathlib import Path
from model_setup import checked_paths
from pipeline_errors import OCRFatalError


_offline_guard_installed=False
# Set only by the explicit user-selected local conversion entry point.
_windows_local_mode=ContextVar("windows_local_pdf",default=False)


def disable_worker_network():
    """Deny Python network connections in this process; no effect on separate explicit setup."""
    global _offline_guard_installed
    if _offline_guard_installed:return
    def guard(event,args):
        if event in {"socket.connect","socket.connect_ex","socket.getaddrinfo","socket.sendto","socket.sendmsg"}:
            raise PermissionError("오프라인 변환은 네트워크 연결을 허용하지 않습니다.")
    sys.addaudithook(guard)
    _offline_guard_installed=True


def isolate_worker():
    if sys.platform.startswith("linux"):
        from offline_linux import install
        install()
    elif sys.platform == "win32":
        if not _windows_local_mode.get():
            from offline_windows import assert_disconnected
            assert_disconnected()
    else:
        raise RuntimeError("이 OS에서 네트워크 격리를 확인하지 못했습니다.")
    disable_worker_network()


def make_engine(threads=2):
    try:return _make_engine(threads)
    except OCRFatalError:raise
    except Exception as exc:raise OCRFatalError("OCR 모델 또는 네트워크 격리 초기화 실패. 설치 및 오프라인 설정을 확인하세요.") from exc

def _make_engine(threads=2):
    isolate_worker()
    from rapidocr import RapidOCR, LangRec, ModelType, OCRVersion
    from rapidocr.utils.download_file import DownloadFile
    import cv2
    import onnxruntime as ort
    det, rec = checked_paths()
    # Fail closed if a future library change requests a fallback dictionary or font.
    def offline(*args, **kwargs):
        raise RuntimeError("오프라인 OCR은 다운로드를 허용하지 않습니다.")
    DownloadFile.run = staticmethod(offline)
    ort.disable_telemetry_events()
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    return RapidOCR(params={
        "Global.use_cls":False, "Global.text_score":0.0, "Global.log_level":"error",
        "Global.max_side_len":4000, "Det.limit_type":"max", "Det.limit_side_len":2048,
        "Det.ocr_version":OCRVersion.PPOCRV5, "Det.model_type":ModelType.MOBILE,
        "Det.model_path":det, "Rec.ocr_version":OCRVersion.PPOCRV5,
        "Rec.lang_type":LangRec.KOREAN, "Rec.model_type":ModelType.MOBILE,
        "Rec.model_path":rec, "Rec.rec_batch_num":12,
        "EngineConfig.onnxruntime.intra_op_num_threads":max(1,min(int(threads),8)),
        "EngineConfig.onnxruntime.inter_op_num_threads":1,
        "EngineConfig.onnxruntime.use_cuda":False, "EngineConfig.onnxruntime.use_dml":False,
    })


def recognize_crops(engine, bgr_crops):
    """One-cell-per-crop recognition, ordered output; each uint8 BGR crop must contain ink."""
    from rapidocr.ch_ppocr_rec import TextRecInput
    if not len(bgr_crops):
        return []
    try:r=engine._load_rec_model()(TextRecInput(img=list(bgr_crops), return_word_box=False))
    except OCRFatalError:raise
    except Exception as exc:raise OCRFatalError("OCR 칸 재판독 엔진 처리 실패. 결과를 저장하지 않습니다.") from exc
    if r.txts is None or r.scores is None or len(r.txts)!=len(bgr_crops) or len(r.scores)!=len(bgr_crops):
        raise OCRFatalError("OCR 칸 재판독 응답 형식 오류. 결과를 저장하지 않습니다.")
    try:values=[(str(t),float(q)) for t,q in zip(r.txts,r.scores)]
    except (ValueError,TypeError) as exc:raise OCRFatalError("OCR 칸 재판독 응답 형식 오류") from exc
    if any(not math.isfinite(q) for _,q in values):raise OCRFatalError("OCR 칸 재판독 점수 형식 오류")
    return values


def write_json(path,obj):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=".ocr-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf8") as f:
            json.dump(obj,f,ensure_ascii=False,separators=(",",":"),allow_nan=False)
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def text_layer(page, bitmap, rendered_tokens):
    """Prefer exact PDF words only where position and all visible OCR words agree.
    Disagreement or unmatched words use rendered OCR instead; never trust a partial hidden layer."""
    import pypdfium2.raw as raw
    tp=page.get_textpage()
    try:
        n=tp.count_chars()
        if not 12<=n<=80000:return None
        conv=bitmap.get_posconv(page); words=[]; chars=[]; boxes=[]
        def flush():
            if chars:
                words.append({"text":"".join(chars),"score":1.0,
                              "box":[min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)]})
                chars.clear();boxes.clear()
        for i in range(n):
            c=chr(raw.FPDFText_GetUnicode(tp,i))
            if c.isspace() or not c.isprintable(): flush();continue
            l,b,r,t=tp.get_charbox(i)
            a=conv.to_bitmap(l,b);z=conv.to_bitmap(r,t)
            box=[min(a[0],z[0]),min(a[1],z[1]),max(a[0],z[0]),max(a[1],z[1])]
            if box[0]<0 or box[1]<0 or box[2]>bitmap.width or box[3]>bitmap.height or box[0]>=box[2] or box[1]>=box[3]:return None
            if boxes:
                old=boxes[-1]; hh=max(1,old[3]-old[1])
                if abs((old[1]+old[3]-box[1]-box[3])/2)>hh*0.5 or box[0]-old[2]>hh*0.65 or box[2]<old[0]: flush()
            chars.append(c); boxes.append(box)
        flush()
        if len(words)!=len(rendered_tokens):return None
        left=list(words)
        for tok in rendered_tokens:
            a=tok['box']; cx=(a[0]+a[2])/2;cy=(a[1]+a[3])/2
            same=[j for j,w in enumerate(left) if w['text']==tok['text'] and w['box'][0]-3<=cx<=w['box'][2]+3 and w['box'][1]-3<=cy<=w['box'][3]+3]
            if len(same)!=1:return None
            left.pop(same[0])
        return words
    finally: tp.close()


def sideways(result):
    """Most multi-character boxes stand upright only on a page turned by 90."""
    if not result.txts or result.boxes is None or len(result.boxes) != len(result.txts):
        return False
    shape=[]
    for quad,text in zip(result.boxes,result.txts):
        if len(str(text).strip())>=3:
            w,h=quad.max(axis=0)-quad.min(axis=0)
            shape.append(h>w*1.5)
    return len(shape)>=12 and sum(shape)>len(shape)*.6


def _legible(result):
    if not result.txts or result.scores is None:return 0.
    return sum(len(str(t).strip())*float(s) for t,s in zip(result.txts,result.scores) if s>=.8)


def turn_upright(engine, bgr, first):
    """(image, result) of the more legible quarter turn of a sideways page."""
    import cv2
    best=(_legible(first),bgr,first)
    for turn in (cv2.ROTATE_90_CLOCKWISE,cv2.ROTATE_90_COUNTERCLOCKWISE):
        image=cv2.rotate(bgr,turn)
        result=engine(image)
        if not sideways(result) and _legible(result)>best[0]:
            best=(_legible(result),image,result)
    return best[1],best[2]


def run(input_pdf, out, dpi=300, render_dir=None, page_json_dir=None, threads=2, continue_unreadable_pages=False, verified_pdf_bytes=None):
    isolate_worker()  # Before native imports or file access.
    trial_bytes=None
    if sys.platform=="win32":
        if _windows_local_mode.get():
            # Only immutable bytes supplied by the selected-file converter.
            if type(verified_pdf_bytes) is not bytes or not 0<len(verified_pdf_bytes)<=300*1024*1024:
                raise ValueError("Local PDF snapshot required")
            trial_bytes=verified_pdf_bytes
        else:
            from offline_windows import read_trial_pdf,verify_trial_bytes
            trial_bytes=read_trial_pdf(input_pdf) if verified_pdf_bytes is None else verify_trial_bytes(input_pdf,verified_pdf_bytes)
    elif verified_pdf_bytes is not None:
        raise ValueError("가상 PDF 바이트 전용 경로는 Windows 시험용입니다.")
    import pypdfium2 as pdf
    import numpy as np
    import cv2
    from PIL import Image
    start=time.monotonic()
    f=Path(input_pdf); out=Path(out)
    if f.resolve()==out.resolve(): raise ValueError("입력과 출력 위치가 같습니다.")
    if not 150<=dpi<=450:raise ValueError("해상도는 150~450 dpi여야 합니다.")
    size=len(trial_bytes) if trial_bytes is not None else f.stat().st_size
    if size>300*1024*1024:raise ValueError("300MB를 초과한 파일은 처리하지 않습니다.")
    engine=make_engine(threads)
    # Windows: PDFium sees precisely the immutable, hash-verified trial bytes.
    with pdf.PdfDocument(trial_bytes if trial_bytes is not None else str(f)) as doc:
        if not 1<=len(doc)<=200:raise ValueError("1~200쪽 PDF만 처리할 수 있습니다.")
        pages=[]
        for i in range(len(doc)):
            page=doc[i]
            try:
                w,h=page.get_size(); width,height=math.ceil(w*dpi/72),math.ceil(h*dpi/72)
                if not (0<width<=12000 and 0<height<=12000 and width*height<=35_000_000):raise ValueError("페이지 크기가 지원 범위를 벗어났습니다.")
                bitmap=page.render(scale=dpi/72)
                try:
                    img=bitmap.to_pil().convert("RGB")
                    detail={"page":i+1,"width":img.width,"height":img.height,"source":"ocr"}
                    if render_dir:
                        dst=Path(render_dir)/f"p{i+1:03}.png";dst.parent.mkdir(parents=True,exist_ok=True)
                        img.save(dst,format="PNG",compress_level=1)
                        detail["image_path"]=str(dst.resolve())
                    bgr=cv2.cvtColor(np.asarray(img),cv2.COLOR_RGB2BGR)
                    result=engine(bgr);turned=False
                    if sideways(result):
                        upright,result=turn_upright(engine,bgr,result)
                        turned=upright is not bgr
                        if turned:
                            detail.update(width=upright.shape[1],height=upright.shape[0])
                            if render_dir:
                                Image.fromarray(cv2.cvtColor(upright,cv2.COLOR_BGR2RGB)).save(dst,format="PNG",compress_level=1)
                    text_count=0 if not result.txts else len(result.txts)
                    boxes_count=0 if result.boxes is None else len(result.boxes)
                    scores_count=0 if result.scores is None else len(result.scores)
                    if text_count==boxes_count==scores_count==0:
                        if not continue_unreadable_pages:
                            raise ValueError(f"{i+1}쪽에서 판독한 글자가 없습니다.")
                        detail.update(tokens=[],page_error="empty_ocr")
                        pages.append(detail)
                        print(f"page={i+1}/{len(doc)} unreadable=1",file=sys.stderr,flush=True)
                        if page_json_dir:write_json(Path(page_json_dir)/f"p{i+1:03}.json",detail)
                        continue
                    if not (text_count>0 and boxes_count==text_count==scores_count):
                        # Engine protocol failure is not an unreadable page.
                        raise RuntimeError("OCR 판독 엔진 응답 형식 오류")
                    tokens=[];invalid=False
                    for quad,t,s in zip(result.boxes,result.txts,result.scores):
                        x0,y0=quad.min(axis=0);x1,y1=quad.max(axis=0)
                        if not math.isfinite(float(s)) or not str(t).strip() or x1<=x0 or y1<=y0:
                            if not continue_unreadable_pages:raise ValueError(f"{i+1}쪽 글자 위치/점수 오류")
                            invalid=True;break
                        tokens.append({"text":str(t),"score":round(float(s),6),"box":[int(x0),int(y0),int(x1),int(y1)]})
                    if invalid:
                        detail.update(tokens=[],page_error="invalid_ocr")
                        pages.append(detail)
                        print(f"page={i+1}/{len(doc)} unreadable=1",file=sys.stderr,flush=True)
                        if page_json_dir:write_json(Path(page_json_dir)/f"p{i+1:03}.json",detail)
                        continue
                    exact=None if turned else text_layer(page,bitmap,tokens)
                    if exact is not None: tokens=exact; detail["source"]="verified_text_layer"
                    detail["tokens"]=tokens
                    pages.append(detail)
                    if page_json_dir:write_json(Path(page_json_dir)/f"p{i+1:03}.json",detail)
                    print(f"page={i+1}/{len(doc)} tokens={len(tokens)} elapsed={time.monotonic()-start:.1f}s",file=sys.stderr,flush=True)
                finally:bitmap.close()
            finally:page.close()
        write_json(out,{"schema":1,"dpi":dpi,"engine":"rapidocr-ppocrv5-korean-cpu","pages":pages})
        return len(pages)


def main():
    ap=argparse.ArgumentParser(description="로컬 CPU 한국어 OCR")
    ap.add_argument("input_pdf",type=Path);ap.add_argument("output_json",type=Path)
    ap.add_argument("--dpi",type=int,default=300);ap.add_argument("--render-dir",type=Path)
    ap.add_argument("--page-json-dir",type=Path);ap.add_argument("--threads",type=int,default=2)
    a=ap.parse_args()
    try:run(a.input_pdf,a.output_json,a.dpi,a.render_dir,a.page_json_dir,a.threads)
    except (ValueError,RuntimeError) as e:
        # Do not emit third-party exceptions (some include private file paths or text).
        safe = ("PDF 또는 OCR 모델을 판독하지 못했습니다.","입력과 출력 위치가 같습니다.","해상도는 150~450 dpi여야 합니다.","300MB를 초과한 파일은 처리하지 않습니다.","1~200쪽 PDF만 처리할 수 있습니다.","페이지 크기가 지원 범위를 벗어났습니다.","OCR 모델이 없거나 손상됐습니다. 초기 설치를 다시 실행하세요.")
        import re
        msg=str(e)
        print(msg if msg in safe or re.fullmatch(r"[0-9]{1,3}쪽(에서 판독한 글자가 없습니다\.| 글자 위치/점수 오류)",msg) else safe[0],file=sys.stderr);return 2
    except Exception:
        print("PDF 또는 OCR 모델을 판독하지 못했습니다. 설치와 입력을 확인하세요.",file=sys.stderr);return 2
    return 0


if __name__=="__main__":raise SystemExit(main())
