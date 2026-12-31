"""Local, user-confirmed merchant correction suggestions; never modifies OCR or output."""
from __future__ import annotations
import contextlib
import datetime as dt
import difflib
import json
import os
from pathlib import Path
import tempfile
import unicodedata
import uuid
from dataclasses import dataclass

VERSION=1
MAX_ENTRIES=10000
MAX_FILE=4*1024*1024
ISSUERS=("NH","SHINHAN","HYUNDAI","SAMSUNG")
class DictionaryError(ValueError):pass

def _local_drive(path):
    if os.name=="nt":
        import ctypes
        drive=path.drive
        if not drive or str(path).startswith(("\\\\","//")) or ctypes.windll.kernel32.GetDriveTypeW(drive+"\\") not in (2,3,5,6):
            raise DictionaryError("로컬 저장 경로만 사용할 수 있습니다.")

def _local_path(path):
    p=Path(os.path.abspath(path))
    _local_drive(p)
    # Reject redirection before resolving: never follow a remote target.
    _reject_indirection(p)
    try:resolved=p.resolve(strict=False)
    except OSError as exc:raise DictionaryError("로컬 사전 경로를 확인하지 못했습니다.") from exc
    _local_drive(resolved)
    _reject_indirection(resolved)
    return resolved


def _reject_indirection(path):
    import stat
    for component in (path,*path.parents):
        try:st=component.lstat()
        except FileNotFoundError:continue
        except OSError as exc:raise DictionaryError("로컬 사전 경로를 확인하지 못했습니다.") from exc
        if stat.S_ISLNK(st.st_mode) or getattr(st,"st_file_attributes",0)&0x400:
            raise DictionaryError("링크 또는 재분석 지점으로 연결된 사전 경로는 사용하지 않습니다.")

def default_path():
    home=os.environ.get("LOCALAPPDATA") if os.name=="nt" else os.environ.get("XDG_DATA_HOME",str(Path.home()/".local/share"))
    if not home:raise DictionaryError("사용자 로컬 저장 경로를 확인하지 못했습니다.")
    return _local_path(Path(home)/"CardOCR"/"merchant_dictionary.json")

def _text(value):
    if not isinstance(value,str) or not value.strip() or len(value)>160:
        raise DictionaryError("원문과 확인 상호는 1~160자로 입력하세요.")
    if any(unicodedata.category(x).startswith("C") for x in value):
        raise DictionaryError("제어 문자나 보이지 않는 형식 문자는 저장하지 않습니다.")
    return value

def _issuer(value):
    if value is not None and value not in ISSUERS:raise DictionaryError("지원 카드사만 선택하세요.")
    return value

def _key(value):return unicodedata.normalize("NFC",value).casefold().strip()

def _pairs(pairs):
    obj={}
    for k,v in pairs:
        if k in obj:raise DictionaryError("사전 파일의 필드가 중복되었습니다.")
        obj[k]=v
    return obj

def _read(path):
    path=_local_path(path)
    try:
        with path.open("rb") as f:raw=f.read(MAX_FILE+1)
    except FileNotFoundError:return []
    except OSError as exc:raise DictionaryError("로컬 사전을 읽지 못했습니다.") from exc
    if len(raw)>MAX_FILE:raise DictionaryError("로컬 사전 파일 크기가 허용 범위를 넘었습니다.")
    try:d=json.loads(raw.decode("utf-8"),object_pairs_hook=_pairs)
    except (ValueError,UnicodeError) as exc:raise DictionaryError("로컬 사전 파일이 손상되었습니다. 덮어쓰지 않습니다.") from exc
    if not isinstance(d,dict) or set(d)!={"version","entries"} or type(d["version"]) is not int or d["version"]!=VERSION or not isinstance(d["entries"],list) or len(d["entries"])>MAX_ENTRIES:
        raise DictionaryError("지원하지 않거나 손상된 사전 형식입니다. 덮어쓰지 않습니다.")
    ids=set()
    for e in d["entries"]:
        if not isinstance(e,dict) or set(e)!={"id","original","correction","issuer","confirmed_at","source","original_origin"} or e["source"]!="user_confirmed" or e["original_origin"] not in ("user_entered","source_linked"):
            raise DictionaryError("사전 항목의 확인 근거가 잘못되었습니다.")
        _text(e["original"]);_text(e["correction"]);_issuer(e["issuer"])
        try:
            if uuid.UUID(e["id"]).hex!=e["id"] or not e["confirmed_at"].endswith("Z"):raise ValueError()
            dt.datetime.fromisoformat(e["confirmed_at"].replace("Z","+00:00"))
        except (ValueError,TypeError,AttributeError) as exc:raise DictionaryError("사전 항목 식별 또는 확인 시각 오류") from exc
        if e["id"] in ids:raise DictionaryError("사전 항목 ID가 중복되었습니다.")
        ids.add(e["id"])
    return d["entries"]

@contextlib.contextmanager
def _lock(path):
    path=_local_path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    lp=path.with_suffix(path.suffix+".lock")
    lp=_local_path(lp)
    try:
        with lp.open("a+b") as f:
            f.seek(0,os.SEEK_END)
            if f.tell()==0:f.write(b"\0");f.flush()
            f.seek(0)
            if os.name=="nt":
                import msvcrt
                try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                except OSError as exc:raise DictionaryError("다른 창에서 사전을 저장 중입니다. 다시 시도하세요.") from exc
                try:yield
                finally:
                    f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                try:fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                except OSError as exc:raise DictionaryError("다른 창에서 사전을 저장 중입니다. 다시 시도하세요.") from exc
                try:yield
                finally:fcntl.flock(f.fileno(),fcntl.LOCK_UN)
    except OSError as exc:raise DictionaryError("로컬 사전 잠금 또는 저장 실패") from exc

def _atomic_write(path,entries):
    path=_local_path(path)
    data=json.dumps({"version":VERSION,"entries":entries},ensure_ascii=False,indent=2).encode("utf-8")
    if len(data)>MAX_FILE:raise DictionaryError("로컬 사전 용량 한도에 도달했습니다.")
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix=path.name+".",suffix=".tmp",delete=False) as f:
            tmp=Path(f.name);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);tmp=None
    except OSError as exc:raise DictionaryError("사전 저장 실패. 기존 파일은 그대로 유지했습니다.") from exc
    finally:
        if tmp is not None:
            try:tmp.unlink()
            except OSError:pass

@dataclass(frozen=True)
class Suggestion:
    entry_id:str
    original:str
    correction:str
    issuer:str|None
    relation:str
    score:float
    confirmed_at:str
    original_origin:str
    source:str="dictionary_suggestion"

@dataclass(frozen=True)
class Suggestions:
    candidates:tuple[Suggestion,...]
    ambiguous:bool
    auto_apply:bool=False

class MerchantDictionary:
    """The only mutating function requires explicit confirmation. No OCR setter exists."""
    def __init__(self,path=None):
        self.path=_local_path(path) if path is not None else default_path()
    def entries(self):return tuple(dict(e) for e in _read(self.path))
    def suggest(self,original,issuer=None,*,fuzzy=True,limit=12):
        original=_text(original);issuer=_issuer(issuer)
        if type(limit) is not int or not 1<=limit<=50:raise DictionaryError("후보 개수 범위 오류")
        key=_key(original);matches=[]
        for e in self.entries():
            # A known issuer never silently accepts a conflicting issuer.
            if issuer is not None and e["issuer"] not in (None,issuer):continue
            ek=_key(e["original"]);exact=ek==key
            score=1.0 if exact else difflib.SequenceMatcher(None,key,ek,autojunk=False).ratio()
            if exact or fuzzy and score>=.68:
                matches.append(Suggestion(e["id"],e["original"],e["correction"],e["issuer"],"exact" if exact else "similar",score,e["confirmed_at"],e["original_origin"]))
        matches.sort(key=lambda s:(s.relation!="exact",-s.score,s.entry_id))
        # Distinct entries are kept even when Unicode comparison keys collide.
        # Ambiguity is based on raw corrections, never truncated display candidates.
        ambiguous=len({s.correction for s in matches})>1
        return Suggestions(tuple(matches[:limit]),ambiguous)
    def confirm(self,original,correction,issuer=None,*,confirmed=False,original_origin="user_entered"):
        if confirmed is not True:raise DictionaryError("사용자 직접 확인이 필요합니다. 저장하지 않았습니다.")
        original=_text(original);correction=_text(correction);issuer=_issuer(issuer)
        if original_origin not in ("user_entered","source_linked"):raise DictionaryError("원문 입력 경로 확인 실패")
        with _lock(self.path):
            entries=_read(self.path)
            for e in entries:
                if (e["original"],e["correction"],e["issuer"],e["original_origin"])==(original,correction,issuer,original_origin):return dict(e)
            if len(entries)>=MAX_ENTRIES:raise DictionaryError("로컬 사전 항목 한도에 도달했습니다.")
            e={"id":uuid.uuid4().hex,"original":original,"correction":correction,"issuer":issuer,
               "confirmed_at":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),"source":"user_confirmed","original_origin":original_origin}
            _atomic_write(self.path,[*entries,e])
            return dict(e)