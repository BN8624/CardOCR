"""Fresh independent synthetic transaction mixtures: not real statement values."""
import random,unittest
import shinhan_parser as sh
from test_shinhan_kb import token,row
class IndependentSynthetic(unittest.TestCase):
 def test_generated_cases(self):
  rng=random.Random(8675309)
  pass_count=0
  for i in range(20):
   a,b,fa,fb=[rng.randrange(10,1000) for _ in range(4)]
   entries=[token('이용기간 일시불/할부 2032. 04. 15 ~ 2032. 05. 14',.59,.035,.52),
            token('이용일자',.073,.078,.026),token('총합계',.18,.38),token('이번달내실금액',.53,.063),
            token('당사에 5월 15일까지 접수 확정된 매출전표',.36,.402,.40),token('4건',.75,.05),token(f'{a+b+fa+fb}원',.91,.05)]
   entries+=row([(.08,'32.05.01'),(.14,'본인123'),(.23,'가상분리평가하나'),(.51,str(a))],.135)
   entries+=row([(.08,'32.05.02'),(.14,'본인123'),(.23,'가상분리평가둘'),(.51,str(b))],.165)
   entries+=row([(.23,'일시불합계'),(.51,str(a+b))],.20)
   label='서비스연회비가상독립' if i%4!=1 else '서비스일반가맹점'
   entries+=row([(.23,'기본연회비'),(.51,str(fa))],.23)
   entries+=row([(.23,label),(.51,str(fb))],.26)
   subtotal=fa+fb+(1 if i%4==2 else 0)
   entries+=row([(.23,'연회비합계'),(.51,str(subtotal))],.29)
   entries+=row([(.38,'4건'),(.51,str(a+b+fa+fb+(1 if i%4==3 else 0)))],.38)
   d={'pages':[dict(page=1,width=1000,height=1000,tokens=entries)]};r=sh.parse(d)
   expected=i%4==0
   actual=bool(r['rows']) and len(r['rows'])==4 and all(x.get('date_blank_eligible') for x in r['rows'][-2:])
   self.assertFalse(any(x.get('date_blank_verified') for x in r['rows']))
   self.assertTrue(r['errors'])
   self.assertEqual(expected, actual, (i,expected,len(r['errors'])))
   pass_count+=1
  self.assertEqual(pass_count,20)
