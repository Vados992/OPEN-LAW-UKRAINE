from unittest import TestCase
from unittest.mock import patch
import tempfile,json,sqlite3
from pathlib import Path
import sources as s,modules as m,runner as r

def example():
    return json.loads((r.BASE/'fixtures/reference.json').read_text(encoding='utf-8'))

class Modules(TestCase):
    def setUp(self):
        self.d=example()
        self.a,self.b=self.d['reports']

    def test_vote(self):
        q=m.interest(self.d)
        self.assertEqual(sum(q['counts'].values()),395)
        self.assertEqual(q['counts']['for'],257)
        self.assertEqual(q['individual_conflict'],'not_assessed')
        self.assertEqual(q['state'],'REVIEW_INSTITUTIONAL_OVERLAP')

    def test_missing_authority(self):
        self.b['article55']=False
        self.assertEqual(m.interest(self.d)['state'],'NO_VERIFIED_LINK')

    def test_duplicate_identity(self):
        self.d['ballot']['rows'][1]['member']=self.d['ballot']['rows'][0]['member']
        self.assertRaises(ValueError,m.interest,self.d)

    def test_delta(self):
        a=m.impact(self.a,self.b)
        self.assertEqual((a['delta'],a['growth_pct']),(265668700,'226.48'))
        self.assertEqual(a['three_year_scenario_delta'],1594012200)

    def test_zero(self):
        self.a['mp_reimbursement']=0
        self.assertIsNone(m.impact(self.a,self.b)['growth_pct'])
        self.b['plan']=0
        self.assertIsNone(m.execution(self.b)['execution_pct'])

    def test_mismatch(self):
        for k,v in [('year',2028),('period','Q3'),('currency','EUR'),('code','2111'),('plan',-1)]:
            self.assertRaises(ValueError,m.impact,self.a,{**self.b,k:v})

    def test_plan(self):
        a=m.execution(self.b)
        self.assertEqual(a['execution_pct'],'96.35')
        self.assertEqual(a['gap'],15375200)
        self.assertIsNone(a['component_execution'])
        self.assertRaises(ValueError,m.execution,dict(self.b,cash=21))

    def test_drafts_only(self):
        a=m.analyze(self.d)['M5']
        self.assertEqual(len(a),4)
        for t in a.values():
            self.assertIn('НЕ НАДІСЛАНО',t)
            self.assertIn(s.REPORTS[2026],t)

    def test_title_only(self):
        w=m.warning(self.d['items'][0])
        self.assertTrue(w['tags'])
        self.assertFalse(w['pre_vote_confirmed'])

    def test_parser_guard(self):
        self.assertRaises(ValueError,s.report,'0111010 КЕКВ 2730',2026,'x')
        self.assertRaises(ValueError,s.bills,'<html></html>')
        self.assertRaises(ValueError,s.download,'https://example.invalid/')
        self.assertRaises(ValueError,s.ballot,'<html/>')

    def test_window(self):
        snippet='за період 01.01.2026 - 03.01.2026<tr><td></td><td><a href="/billinfo/Bills/Card/123">9</a></td><td>02.01.2026</td><td>Про бюджет</td></tr>'
        self.assertEqual(s.bills(snippet)[1][0]['number'],'9')
        self.assertRaises(ValueError,s.bills,snippet.replace('02.01.','02.02.'))

class Workflow(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.d=example()
    def run_one(self):
        return r.cycle(self.root,'demo',lambda:self.d)
    def test_idempotent(self):
        a=self.run_one();b=self.run_one()
        self.assertEqual(a['release'],b['release'])
        self.assertEqual(b['changes'],0)
        with sqlite3.connect(self.root/'demo/state.sqlite') as db:
            self.assertEqual(db.execute('select count(*) from releases').fetchone()[0],1)
    def test_new_and_changed_alert(self):
        self.run_one()
        self.d['items'].append(dict(self.d['items'][0],key='test',title='Про податки'))
        self.assertEqual(self.run_one()['changes'],1)
        self.d['items'][-1]['title']='Зміна пенсій'
        self.assertEqual(self.run_one()['changes'],1)
        self.assertEqual(self.run_one()['changes'],0)
    def test_last_good(self):
        self.run_one()
        self.d['reports'][1]['plan']=-1
        self.assertRaises(ValueError,self.run_one)
        self.assertIn('DEGRADED',(self.root/'demo/index.html').read_text(encoding='utf-8'))
        self.d=example()
        self.assertEqual(self.run_one()['changes'],0)
    def test_markup(self):
        self.d['items'][0]['title']='<script>alert(1)</script>'
        self.run_one()
        self.assertNotIn('<script>',(self.root/'demo/index.html').read_text(encoding='utf-8'))
    def test_fallback_vote(self):
        def fetch(url):
            if url==s.VOTE:raise TimeoutError()
            return b'ok'
        with patch.object(s,'report',return_value={}),patch.object(s,'bills',return_value=([],[])),patch.object(s,'decisions',return_value=[]):
            self.assertTrue(s.capture(self.root,fetch,0)['vote_source'].startswith('archive'))

