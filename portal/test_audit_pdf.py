"""Local report checks. Only generated data and public-format dummy links."""
import importlib.util
import re
import unittest

import audit_pdf


@unittest.skipUnless(audit_pdf.available() and importlib.util.find_spec('pymupdf'),
                     'Install ReportLab, PyMuPDF and a CJK TrueType font')
class AuditPDF(unittest.TestCase):
    def setUp(self):
        self.appl = {'title':'模拟项目 · 膜分离', 'revision':1}
        self.rubric = {'score':98,'grade':'A','track':'I','panel':{'count':1},
                    'items':[{'label':f'指标{k}','weight':10,'raw':None if k==2 else 6,
                              'reason':'核对批次原单'} for k in range(8)],
                    'gates':[{'label':f'条件{k}','value':None,'status':'待核'} for k in range(8)]}
        self.paper = {'rubric':self.rubric,'action':'复核实测数据'}
        self.link = 'https://example.org/patents/123'
        self.item = {'id':'p1','kind':'patent','title':'模拟专利','claim':'独立权利要求原文',
                     'url':self.link,'sha256':'7'*64,'at':'2026-01-05','status':'Active'}
        self.deep = {'verification':{'rate':None,'rows':[{'claim':'纳滤膜','state':'自述待验',
                         'detail':'尚无独立试验','source':'p1'}]},
                     'items':[self.item,dict(self.item,id='p2'),
                              {'id':'p3','kind':'reference','title':'附注','url':'javascript:noop()'}],
                     'analysis':{'competitors':[{'name':'模拟型号','conditions':'温度 25℃',
                                  'metric':'98%','source':'p2'}],'questions':['交叉验证如何取样？']}}
    def render(self):
        import pymupdf
        raw=audit_pdf.generate(self.appl,self.paper,self.deep,[{'id':'a','page':1,'text':'申报材料'}])
        self.assertTrue(raw.startswith(b'%PDF-'))
        return pymupdf.open(stream=raw,filetype='pdf')

    def test_review_and_missing_values(self):
        with self.render() as doc:
            self.assertIn('长文模型未运行',doc[0].get_text())
            s=''.join(pg.get_text() for pg in doc)
            for term in ['待三方合评','未核验','自述待验','专利与权属','独立权利要求原文',
                         '复测与访谈','原件索引','技术与竞对','主体与资本','团队与科研']:
                self.assertIn(term,s)
            for term in ['小计','正式合评','三方独立评议的均值','\ufffd','[U+']:
                self.assertNotIn(term,s)
        self.rubric['panel']['count']=3
        with self.render() as doc:
            self.assertIn('正式合评',doc[0].get_text())

    def test_catalog_origins_and_raw_html(self):
        self.deep['items'][0].update(provenance='verified_catalog',
            excerpt='pH < 7 &amp; 试验 <b>合格</b><input type="hidden" name="propJson" value=\'{"type":9,')
        self.deep['analysis']['competitors'][0].update(basis='catalog')
        self.deep['analysis']['markets']=[{'key':'A','label':'口径一','basis':'application'},
            {'key':'B','label':'口径二','basis':'live'},{'key':'C','label':'口径三','basis':'missing'}]
        with self.render() as doc:
            s=''.join(pg.get_text() for pg in doc)
            self.assertIn('准入条件 · 8 项',doc[0].get_text())
            self.assertIn('已验行业基准库 1 份',doc[0].get_text())
            self.assertIn('本轮公网归档 1 份',doc[0].get_text())
            self.assertIn('归档总量不等于实时查询产出',s)
            self.assertIn('项目申报材料',s)
            self.assertIn('依据待补',s)
            self.assertIn('本轮公开检索',s)
            self.assertIn('pH < 7 & 试验 合格',s)
            self.assertNotIn('<input',s)
            self.assertNotIn('propJson',s)
            self.assertNotIn('<b>',s)

    def test_model_failure(self):
        self.deep.update(status='partial',synthesis={'status':'生成未完成 · 仅见资料对照','sections':[]})
        with self.render() as doc:
            self.assertIn('部分完成 · 长文模型未通过 / 仅本机检索和公式核算，需人工补审',doc[0].get_text())

    def test_embedded_fonts_and_links(self):
        with self.render() as doc:
            fonts={f[0]:f[2] for pg in doc for f in pg.get_fonts()}
            self.assertNotIn('Type3',fonts.values())
            self.assertTrue(any(doc.extract_font(f)[-1] for f in fonts if fonts[f]=='TrueType'))
            links=[item for page in doc for item in page.get_links()]
            self.assertEqual({link['uri'] for link in links if 'uri' in link},{self.link})
            internal=[link['page'] for link in links if 'page' in link]
            self.assertTrue(internal and all(0<=i<len(doc) for i in internal))
            s=''.join(pg.get_text() for pg in doc)
            self.assertEqual(s.count('7'*64),1)

    def test_long_rows_and_continuations(self):
        body='这是逐行试验记录。'*600+'原件最后一行'
        self.deep['synthesis']={'sections':[{'title':'复测数据','text':body,'sources':['p1']}]}
        with self.render() as doc:
            s=re.sub(r'\s','', ''.join(pg.get_text() for pg in doc))
            self.assertIn('原件最后一行',s)
            self.assertEqual(s.count('这'),600)
            for pg in doc:
                for b in pg.get_text('blocks'):
                    self.assertTrue(18<=b[0] and b[2]<580 and b[1]>4 and b[3]<833,b[:4])


if __name__=='__main__':
    unittest.main()
