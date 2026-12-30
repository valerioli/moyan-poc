"""Offline regression coverage for the review desk's numerical reference layer."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,mock

import reference_economy as refs
import rubric


class EconomyTests(TestCase):
    def test_range_does_not_change_weights_or_decisions(self):
        data=dict(items=[{'points':0,'weight':60},{'points':None,'weight':40}],
                  estimate=dict(range=[0,40]),score=None)
        self.assertEqual(rubric.display_score(data)['value'],'0–40 / 100')
        self.assertIsNone(data['items'][1]['points'])
        self.assertIsNone(rubric.display_score(dict(data,eligibility='不通过')))
        self.assertIsNone(rubric.display_score(dict(data,estimate={'range':None})))
        self.assertIsNone(rubric.display_score(dict(data,items=[])))
        self.assertEqual(rubric.display_score(dict(data,score=0,panel={'count':3}))['value'],'0 / 100')
        self.assertEqual(rubric.display_score(dict(data,score=73.25,panel={'count':3}))['gap'],0)
        self.assertEqual(rubric.display_score(dict(data,estimate={'range':[30,70]}))['gap'],40)

    def test_links_for_plan_and_cash(self):
        pages=[dict(id='a',page=1,text='总预算 48 万元，自筹30 万元已到位，另18万元待落实。'),
               dict(id='b',page=2,text='首轮做两轮试验，支出11万元。第 6 周提交复测报告。需提供24小时试验机时。')]
        got={r['label']:r for r in refs._project(pages)}
        self.assertEqual(got['资金缺口']['value'],'18 万元')
        self.assertIn('62.5%',got['资金缺口']['detail'])
        self.assertEqual(got['首轮后自筹结余']['value'],'19 万元')
        self.assertEqual(got['首轮后自筹结余']['also'],[dict(source='a',page=1)])
        self.assertEqual(got['计划交付']['value'],'第 6 周')
        self.assertEqual(got['申请机时']['value'],'24 小时')
        self.assertEqual(got['首轮支出']['page'],2)
        conflict=pages+[dict(id='c',text='资金缺口12万元')]
        self.assertEqual(next(z['value'] for z in refs._project(conflict) if z['label']=='资金缺口'),'需对账')
        self.assertFalse(refs._project([dict(id='b',kind='internal',text='总预算200万元')]))
        self.assertFalse(refs._project([dict(id='b',text='总预算200万元。总预算180万元。')]))

    def test_peer_pricing_requires_both_documents_and_sector(self):
        with mock.patch.dict(os.environ,MOYAN_RESEARCH_CATALOG=''):
            items=[dict(id=k,sha256=v[1],provenance='verified_catalog') for k,v in refs.PUBLIC.items()]
            a={'sector':'锂电陶瓷涂覆隔膜','markets':[]}
            refs.enrich(a,[],items)
            rows={r['label']:r for r in a['comparables']}
            self.assertEqual(rows['行业规模情景']['value'],'247.45–289.10 亿元')
            self.assertEqual(rows['行业规模情景']['also'][0]['page'],32)
            self.assertEqual(rows['涂覆成品单位成本']['value'],'0.9273 元/㎡')
            self.assertEqual(rows['涂覆成品单位毛利']['value'],'0.2524 元/㎡')
            self.assertFalse(a['markets'])
            refs.enrich(a,[],[i for i in items if i['id']!='price'])
            self.assertNotIn('行业规模情景',[r['label'] for r in a['comparables']])
            a['sector']='待核细分赛道'
            refs.enrich(a,[],items)
            self.assertFalse(a['comparables'])

    def test_no_unverified_catalog_file(self):
        with TemporaryDirectory() as tmp,mock.patch.dict(os.environ,MOYAN_RESEARCH_CATALOG=tmp):
            p=Path(tmp)/'references'
            p.mkdir()
            filename,digest,*_=refs.PUBLIC['price']
            (p/filename).write_bytes(b'changed')
            entries=[]
            refs._add_public(entries)
            self.assertFalse(entries)
            with self.assertRaises(ValueError):
                refs.reference_bytes({'referenceFile':filename,'sha256':digest})
            with self.assertRaises(ValueError):
                refs.reference_bytes({'referenceFile':'../other','sha256':digest})

    def test_other_sectors(self):
        from research_analysis import _LABELS
        for k,v in refs.ARCHIVES.items():
            a=dict(sector=_LABELS[k])
            refs.enrich(a,[],[dict(id=k,sha256=v,provenance='verified_catalog')])
            self.assertTrue(a['comparables'])
            self.assertNotIn('markets',a)
