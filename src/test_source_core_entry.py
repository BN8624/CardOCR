import json,subprocess,sys,os,hashlib,zipfile,xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch
from app import App
from source_review import SourceSession
base=Path(__file__).resolve().parents[1]
core=Path(os.environ.get('CARD_OCR_TEST_CORE',str(base/'target/debug/cardocr-core.exe')))
pdf=(base/'src/synthetic/synthetic_ok.pdf').resolve()
fixture={
 "schema":1,"issuer":"NH","layout":"가상","source_page_count":1,"covered_pages":[1],
 "rows":[{"page":1,"statement_month":"2032-05","statement_scope":"s1","date":"2032-05-01","merchant":"가상업체A","raw_merchant":"가상 OCR 원문","source":"가상 쪽 1","original_amount":1000,"billed_principal":1000,"fee":20,"billed_amount":1020,"field_issues":{"merchant":["가상 판독 충돌"]}},
 {"page":1,"statement_month":"2032-05","statement_scope":"s1","date":"2032-05-02","merchant":"가상업체B","original_amount":2000,"billed_principal":2000,"fee":None,"billed_amount":None,"field_issues":{"fee":["가상 미확정"]}},
 {"page":9,"statement_month":"2032-05","statement_scope":"s1","date":"2032-05-03","merchant":"가상업체C","original_amount":3000,"billed_principal":3000,"fee":20,"billed_amount":3020,"field_issues":{"merchant":["쪽 불일치"]}}],
 "errors":["가상 문서 검토"],"checks":[{"metric":"billed_principal","name":"합계","expected":6000,"actual":6000,"ok":True}]}
with TemporaryDirectory(dir=base) as td:
 p=Path(td); inp=p/'parsed.json';out=p/'result.xlsx';inp.write_text(json.dumps(fixture,ensure_ascii=False),encoding='utf-8')
 proc=subprocess.run([str(core),str(inp),str(out),'--review'],capture_output=True,encoding='utf-8')
 assert proc.returncode==2,proc.stderr
 d=json.loads(proc.stdout)
 d['source_pdf_sha256']=hashlib.sha256(pdf.read_bytes()).hexdigest()
 assert d['review_saved'] and not out.exists()
 items=d['review_source_items']
 merchant=next(x for x in items if x['item_id']=='t:0:merchant')
 assert merchant['page']==1 and merchant['raw_merchant']=='가상 OCR 원문' and merchant['issuer']=='NH'
 unknown=next(x for x in items if x['item_id']=='t:2:merchant')
 assert unknown['page'] is None and unknown['raw_merchant'] is None
 fee=next(x for x in items if x['item_id']=='t:1:fee')
 assert fee['page']==1 and fee['raw_merchant'] is None
 glob=next(x for x in items if x['item_id'].startswith('g:'))
 assert glob['page'] is None
 with zipfile.ZipFile(d['output']) as z:
  assert z.testzip() is None
  # Only internal workbook links; no external hyperlink relationship.
  links=[]
  for f in z.namelist():
   if f.startswith('xl/worksheets/sheet') and f.endswith('.xml'):
    node=ET.fromstring(z.read(f))
    links.extend(n.attrib for n in node.iter() if n.tag.endswith('}hyperlink'))
   if f.endswith('.rels'):
    for n in ET.fromstring(z.read(f)):
     assert not (n.attrib.get('Type','').endswith('/hyperlink') and n.attrib.get('TargetMode')=='External')
  assert any(v.get('location')=="'검토필요_거래내역'!D2" for v in links),links
  assert len(links)>0
 root=tk.Tk();root.withdraw()
 try:
  app=App(root); app._pending_source=pdf;app._pending_output=out
  app.q.put(('result',d));app.poll()
  assert app.source_session.path==pdf and str(app.source_btn['state'])=='normal'
  # Actual UI controls, synthetic-only renderer and temporary dictionary.
  from PIL import Image
  from tkinter import ttk
  from merchant_dictionary_ui import open_dialog as actual_open_dialog
  from merchant_dictionary import MerchantDictionary
  def loader(path):
   assert path.resolve()==pdf
   return path.read_bytes()
  rendered=[]
  app.source_session._loader=loader
  app.source_session._renderer=lambda data,page,count: rendered.append(page) or Image.new("RGB",(50,50),"white")
  original_workbook=Path(d['output']).read_bytes()
  dict_path=p/"virtual_dictionary.json"
  dialogs=[]
  def local_dialog(parent,**kwargs):
   dialog=actual_open_dialog(parent,dictionary_path=dict_path,**kwargs)
   dialog.window.withdraw();dialogs.append(dialog);return dialog
  with patch("merchant_dictionary_ui.open_dialog",side_effect=local_dialog):
   app.source_btn.invoke();root.update()
   viewer=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
   viewer.withdraw()
   tree=next(w for f in viewer.winfo_children() for w in f.winfo_children() if isinstance(w,ttk.Treeview))
   dictionary_button=next(w for w in viewer.winfo_children() if isinstance(w,ttk.Button))
   tree.selection_set("t:0:merchant");root.update()
   assert rendered==[1] and str(dictionary_button["state"])=="normal",rendered
   dictionary_button.invoke();root.update()
   assert len(dialogs)==1 and dialogs[0].original.get()==merchant["raw_merchant"]
   assert str(dialogs[0].original_entry["state"])=="readonly"
   assert not dict_path.exists()
   dialogs[0].correction.set("Virtual Corrected Merchant")
   with patch("merchant_dictionary_ui.messagebox.askyesno",return_value=False):
    dialogs[0].confirm_button.invoke()
   assert not dict_path.exists()
   with patch("merchant_dictionary_ui.messagebox.askyesno",return_value=True):
    dialogs[0].confirm_button.invoke()
   entries=MerchantDictionary(dict_path).entries()
   assert len(entries)==1 and entries[0]["original"]==merchant["raw_merchant"]
   assert entries[0]["correction"]=="Virtual Corrected Merchant" and entries[0]["original_origin"]=="source_linked"
   assert Path(d["output"]).read_bytes()==original_workbook
   dialogs[0].cancel_button.invoke()
   tree.selection_set("g:0");root.update()
   assert str(dictionary_button["state"])=="disabled" and rendered==[1]
   viewer.destroy()
   print("PASS linked merchant raw exact read-only, cancel no-write, explicit confirm dictionary only, review Excel unchanged")
  # Edit input field to another path. The result still binds to original captured path.
  app.path.set(str(pdf.with_name('synthetic_bad_total.pdf')));assert app.source_session.path==pdf
  # New invalid start clears stale link even if validation terminates.
  app.path.set(str(p/'missing.pdf'))
  with patch('app.messagebox.showwarning'):app.start()
  assert app.source_session is None and str(app.source_btn['state'])=='disabled'
  # Wrong result workbook is not accepted.
  app._pending_source=pdf;app._pending_output=p/'different.xlsx'
  app.q.put(('result',d));app.poll();assert app.source_session is None
 finally:root.destroy()
 print("PASS actual synthetic Rust review output: stable items, raw optional, unknown page, in-workbook hyperlinks, app button capture/clear/reject",len(items),len(links))
