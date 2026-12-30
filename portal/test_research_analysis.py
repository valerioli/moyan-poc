"""Offline regression fixtures. No network access, private BP or benchmark pack required."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    from .research_analysis import analyze
except ImportError:
    from research_analysis import analyze


class ResearchAnalysisTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.folder = self.root / 'job'
        self.catalog = self.root / 'catalog'
        for directory in (self.folder, self.catalog):
            (directory / 'originals').mkdir(parents=True)
        env = patch.dict(os.environ, {'MOYAN_RESEARCH_CATALOG': str(self.catalog)})
        env.start()
        self.addCleanup(env.stop)
        self.research = {'items': []}

    def snapshot(self, text, name='sample', catalog=False):
        data = text.encode()
        digest = hashlib.sha256(data).hexdigest()
        file = 'originals/'+name+'.html'
        root = self.catalog if catalog else self.folder
        (root / file).write_bytes(data)
        entry = dict(file=file, url='https://example.org/'+name, title=name,
                     id='src-'+digest[:16], kind='product', mime='text/html',
                     sha256=digest)
        if not catalog:
            self.research['items'].append(entry)
        return entry

    def run_bp(self, title, body):
        return analyze({'title': title}, [dict(page=4, id='test-page', text=body)],
                       self.research, self.folder)

    def test_server_line_breaks_across_fields_and_units(self):
        result = self.run_bp('高透气体分离膜', """
            年需求量 12 万平方米。未税单价 80 元/平方米，可服务比例 20%，可获份额
            4%。量产设计年产能 900 平方
            米，可覆盖产线数 500 条，单线装膜面积 90 平方米，更换周期 2 年。材料成
            本 30 元/平方米，加工费 10 元/平方米，良率 80%。
        """)
        a,b,c = result['markets']
        self.assertEqual((a['tam'],a['sam'],a['som']), (9600000,1920000,72000))
        self.assertIsNone(b['tam'])
        self.assertEqual((c['tam'],c['sam'],c['som']), (9000000,1800000,72000))
        self.assertEqual(a['source'], 'test-page')
        self.assertEqual(a['page'], 4)
        costs = {i['label']:i['value'] for i in result['economics']}
        self.assertEqual(costs['合格品成本'], '50 元/㎡')
        self.assertEqual(costs['单平贡献率'], '37.5%')
        self.assertTrue(any('产能约束' in s for s in result['flags']))

    def test_metric_across_pdf_soft_wrap(self):
        data=self.run_bp('废盐再生双极膜电渗析','台架以 0.5 mol/L 硫酸钠，25 ℃，实测水解\n离电压 1.1 V。')
        self.assertEqual(data['claim']['page'],4)
        self.assertIn('1.1 V',data['claim']['value'])

    def test_non_catalog_scope_harvests_actual_snapshot(self):
        entry = self.snapshot('2025年中国气体分离膜市场规模为6.5亿元。'
                              '气体分离膜产品型号 GX-51，渗透率 220 GPU，25℃，操作压力 3 bar。'
                              '反渗透膜型号 RX-55，脱盐率 98%。')
        data = self.run_bp('高透气体分离膜', '可服务占比8%，可获取份额2%，未税售价200元/㎡，年产能7000㎡。')
        self.assertEqual(data['sector'], '气体分离膜')
        self.assertEqual([x['model'] for x in data['competitors']], ['GX-51'])
        self.assertFalse(data['competitors'][0]['comparable'])
        self.assertEqual(data['competitors'][0]['source'],entry['id'])
        b=data['markets'][1]
        self.assertEqual((b['tam'],b['sam'],b['som']), (650000000,52000000,1040000))
        self.assertEqual(b['source'],entry['id'])

    def test_conflicting_bases_remain_unresolved(self):
        self.snapshot('2025年中国超滤膜市场规模为7.5亿元。')
        self.snapshot('2025年中国超滤膜市场规模为8.0亿元。','second')
        data=self.run_bp('超滤膜', '年需求量20万㎡。未税单价20元/㎡。未税单价30元/㎡。')
        self.assertIsNone(data['markets'][0]['tam'])
        self.assertIsNone(data['markets'][1]['tam'])
        self.assertTrue(any('冲突' in x for x in data['flags']))

    def test_invalid_snapshot_and_invented_excerpt_never_drive_amounts(self):
        entry = self.snapshot('2025年中国超滤膜市场规模为8.5亿元。')
        entry['sha256']='0'*64
        self.snapshot('无数据。')['excerpt']='2025年中国超滤膜市场规模为12亿元。'
        self.snapshot('<script>2024年中国超滤膜市场规模为8亿元。</script>'
                      '预计2027年中国超滤膜市场规模为5亿元。', 'script')
        data = self.run_bp('超滤膜', '含税单价 2 元/平方米。年需求量 12 万平方米。')
        self.assertTrue(all(x['tam'] is None for x in data['markets']))

    def test_unscoped_and_missing_units_must_not_create_numbers(self):
        data=self.run_bp('新型阻隔膜','可获份额500%。年需求 2500。单价 200 元/卷。良率 80。')
        self.assertEqual(data['competitors'],[])
        self.assertTrue(all(x['som'] is None for x in data['markets']))
        self.assertTrue(all(x['value']=='待核' for x in data['economics']))

    def configure(self):
        item=self.snapshot('test-only calibration record',catalog=True)
        test=dict(salt='MgSO4',ppm=2000,bar=5,celsius=25,recovery=15,rejection=95)
        row=dict(ref='example',name='Example',model='NF-TEST',page=1,
                 method='test only',metric='95%',conditions='test',test=test,verdict='未匹配')
        sibling=dict(row,model='OTHER')
        catalog={'N':dict(items={'example':item},competitors=[row]),
                 'A':dict(items={'example':item},competitors=[sibling]),
                 'B':dict(items={'example':item},competitors=[sibling])}
        (self.catalog/'catalog.json').write_text(json.dumps(catalog),encoding='utf8')
        return item

    def test_same_scope_only_with_qualifying_parameters(self):
        item=self.configure()
        line='实测MgSO₄ 2000ppm，5bar，25℃，回收率15%，稳定截留率94.5%。'
        data=self.run_bp('工业纳滤膜', line+'对比双极膜、燃料乙醇脱水分子筛膜。')
        self.assertEqual([x['model'] for x in data['competitors']],['NF-TEST'])
        self.assertTrue(data['competitors'][0]['comparable'])
        self.assertEqual(data['competitors'][0]['deltaPP'],-.5)
        self.assertEqual(data['competitors'][0]['source'],item['id'])
        self.assertTrue((self.folder / self.research['items'][0]['file']).is_file())
        for mismatch in ('5.5bar','4.8bar',''):
            other=self.run_bp('工业纳滤膜',line.replace('5bar',mismatch))
            self.assertFalse(other['competitors'][0]['comparable'])
        for other_line in (line.replace('稳定','最低'),line.replace('实测','预计'),
                           line.replace('MgSO₄','NaCl'),line+line):
            other=self.run_bp('工业纳滤膜',other_line)
            self.assertFalse(other['competitors'][0]['comparable'])
        self.assertEqual(len(self.research['items']),1)

    def test_new_technology_and_unrelated_references(self):
        self.configure()
        for title in ('有机溶剂纳滤膜','气体分离膜','聚酰亚胺高阻隔膜'):
            data=self.run_bp(title, '参考双极膜设备与乙醇脱水用NaA分子筛膜。')
            self.assertEqual(data['competitors'],[])
            self.assertEqual(data['evidence'],[])
            self.assertIsNone(data['markets'][1]['tam'])
        self.assertEqual(self.research['items'],[])

    def test_modified_catalog_original_is_ignored(self):
        item=self.configure()
        (self.catalog/item['file']).write_text('modified',encoding='utf8')
        data=self.run_bp('纳滤膜','')
        self.assertEqual(data['competitors'],[])
        self.assertEqual(data['evidence'],[])


if __name__ == '__main__':
    unittest.main()
