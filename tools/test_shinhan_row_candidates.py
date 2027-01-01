import copy
import unittest
from shinhan_row_candidates import candidate_links

D='a'*64
I='b'*64
def row(d='05-01',name='shop',page=2):
    return dict(document=D,page=page,month_day=d,merchant=name)
def witness(r,y):
    return dict(r,height=1000,image_sha256=I,center_y=y,
                lane_centers=dict(date=[y],merchant=[y+1],principal=[y-1]),orphan_centers=[])

class Candidates(unittest.TestCase):
    def setUp(self):
        self.a=row();self.b=row('05-02')
        self.w=[witness(self.a,100),witness(self.b,200)]
    def test_reorder(self):
        r=candidate_links([self.b,self.a],self.w)
        self.assertFalse(r['certified'])
        self.assertEqual([v['source_center_y'] for v in r['links']],[200,100])
        self.assertEqual({v['status'] for v in r['links']},{'unverified_candidate'})
        self.assertNotIn('schema',r)
    def test_duplicate_row(self):
        self.assertEqual(candidate_links([self.a,self.a,self.b],self.w)['unmatched_row_indices'],[0,1])
    def test_duplicate_source(self):
        self.assertEqual(candidate_links([self.a,self.b],self.w+[witness(self.a,300)])['unmatched_row_indices'],[0])
    def test_collision(self):
        self.assertFalse(candidate_links([self.a,self.b],[self.w[0],witness(self.b,102)])['links'])
    def test_omission(self):
        self.assertEqual(candidate_links([self.b],self.w)['missing_witness_indices'],[0])
    def test_cross_page(self):
        self.assertFalse(candidate_links([row(page=3)],[self.w[0]])['links'])
    def test_ambiguous_lane(self):
        v=copy.deepcopy(self.w[0]);v['lane_centers']['date'].append(100)
        self.assertFalse(candidate_links([self.a],[v])['links'])
    def test_conflicting_image(self):
        v=dict(self.w[1],image_sha256='c'*64)
        self.assertFalse(candidate_links([self.a,self.b],[self.w[0],v])['links'])
    def test_orphan(self):
        v=copy.deepcopy(self.w[0]);v['orphan_centers']=[103]
        self.assertFalse(candidate_links([self.a],[v])['links'])

if __name__=='__main__':unittest.main()
