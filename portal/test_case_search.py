"""Synthetic fixtures only. No applicant or competition files are read by these tests."""
import io
import os
import unittest
import zipfile
from unittest.mock import patch

import case_search as cs

ORG, OTHER = '测试甲公司', '测试甲分部公司'
CODE, SECOND = 'A'*18, 'B'*18
NUM = 'CN000000001B'


class CaseTests(unittest.TestCase):
    def setUp(self):
        self.db = {k:[] for k in ('firms','patents','grants','cases','execution','payments',
                                  'inspections','logs','environment','judgments','skipped')}
        self.db.update(xml={},pdf={})
        self.db['firms'] = [({'Name':ORG,'CreditCode':CODE,'Status':'存续','ContactInfo':'hidden',
                              'RegisteredCapital':'100','RegisteredCapitalUnit':'万'},'a',1),
                            ({'Name':OTHER,'CreditCode':SECOND,'Status':'存续'},'b',2)]
        self.p = {'id':'p','org':ORG,'revision':1,'registration':{'creditCode':CODE}}
        self.pages = [dict(text='示例课题',id='x',page=1)]
        active=patch.object(cs,'_catalog',return_value=self.db)
        active.start()
        self.addCleanup(active.stop)

    def query(self):
        return cs.search(self.p,self.pages)

    def test_scope_and_redaction(self):
        r=self.query()
        self.assertTrue(r['gates']['entity']['value'])
        ref=r['matches'][0]['ref']
        data,name=cs.source(self.p,self.pages,'case:'+ref)
        self.assertTrue(name.endswith('.txt'))
        self.assertNotIn('hidden',data.decode())
        self.assertNotIn(OTHER,data.decode())
        for p in [dict(self.p,id='q'),dict(self.p,revision=2),dict(self.p,org=OTHER)]:
            self.assertIsNone(cs.source(p,self.pages,ref))
        self.assertIsNone(cs.source(self.p,[],ref))
        self.assertIsNone(cs.source(self.p,self.pages,'../read'))
        self.db['firms'][0]=(self.db['firms'][0][0],'changed',1)
        self.assertIsNone(cs.source(self.p,self.pages,ref))

    def test_identity(self):
        self.p['registration']={}
        self.p['org']='测试甲'
        self.assertEqual(self.query()['status'],'unmatched')
        self.p['org']=ORG
        self.db['firms'].append(({'Name':ORG,'CreditCode':'C'*18},'c',3))
        self.assertEqual(self.query()['status'],'ambiguous')
        self.p['registration']={'creditCode':CODE}
        self.assertEqual(self.query()['status'],'matched')
        self.p['registration']={'creditCode':SECOND}
        self.assertEqual(self.query()['matches'],[])
        self.p['registration']={'noCompany':True}
        self.assertNotIn('entity',self.query()['gates'])

    def test_patent_claim_and_license(self):
        row={'申请号':'000000000001.0','授权公告号':NUM,'当前权利人':OTHER,
             '当前权利人统一社会信用代码':SECOND,'登记事项':'质押','当前法律状态':'有效'}
        self.db['patents']=[(row,'t',2)]
        self.assertNotIn(NUM,str(self.query()))
        self.pages[0]['text']='核心授权专利 '+NUM
        r=self.query()
        self.assertEqual(r['counts']['conflict'],0)
        self.pages[0]['text']='本公司拥有自有专利 '+NUM
        r=self.query()
        self.assertEqual(r['counts']['conflict'],1)
        self.assertIsNone(r['gates']['ip']['value'])
        row.update({'当前权利人':OTHER+';'+ORG,'当前权利人统一社会信用代码':SECOND+';'+CODE,'登记事项':'独占许可'})
        self.assertEqual(self.query()['counts']['conflict'],0)
        self.assertIn('共同权利',str(self.query()))
        self.assertIn('独占',str(self.query()))

    def test_grant_and_project_disambiguation(self):
        title='高选择性吸附材料的回收与再生研究'
        self.pages[0]['text']=title
        self.db['grants']=[({'项目名称':title,'项目负责人':'某同学','承担单位':OTHER,
                             '统一社会信用代码':SECOND,'财政资金类别':'市级','拨付状态':'已拨付'},'u',2)]
        self.assertNotIn('subsidy',self.query()['gates'])
        self.p['team']=[{'name':'某同学'}]
        r=self.query()
        self.assertIsNone(r['gates']['subsidy']['value'])
        self.assertNotIn(OTHER,str(r))
        self.assertNotIn('某同学',str(r))

    def test_active_and_historical_records(self):
        self.db['payments']=[({'案号':'模拟案','收款人':OTHER,'收款方证照号':SECOND,'登记状态':'不应公开'},'c',3)]
        self.db['logs']=[((ORG,CODE,'UNFETCHED_TIMEOUT'),'l',2)]
        self.db['firms'][0][0]['ExceptionList']=[{'RemoveDate':'2000-01-01'}]
        self.p['registration']['registered']='200万元'
        r=self.query()
        self.assertNotIn('不应公开',str(r))
        self.assertIn('采集超时',str(r))
        self.assertIn('已列明移出',str(r))
        self.assertNotIn('capital',r['gates'])
        self.assertEqual(1,r['counts']['conflict'])

    def test_roles_do_not_establish_ownership_or_control(self):
        c=self.db['firms'][0][0]
        c.update(OperName='甲某',OperId='person-a',
                 Partners=[{'StockName':'乙某','StockPercent':'84%','KeyNo':'person-b'}],
                 Employees=[{'Name':'丙某','Job':'工程师','KeyNo':'person-c'}])
        self.p['team']=[{'name':'丁某','role':'实控人'},{'name':'丙某','role':'技术负责人'}]
        self.pages[0]['text']='核心授权专利 '+NUM
        self.db['patents']=[({'授权公告号':NUM,'当前权利人':OTHER,'当前权利人统一社会信用代码':SECOND,
                              '发明人':'丙某;路人','当前法律状态':'有效'},'a',2)]
        self.db['firms'][1][0].update(OperName='乙某',OperId='person-b')
        r=self.query()
        edges=r['relationships']
        self.assertEqual(0,r['counts']['conflict'])
        self.assertIsNone(r['gates']['ip']['value'])
        self.assertFalse(r['risks'])
        roles={e['relation'] for e in edges}
        self.assertTrue({'法定代表人','登记持股','申报实控人','同名发明人','申报技术岗位'}<=roles)
        self.assertTrue(any(e['to']==OTHER and e['relation']=='法定代表人' for e in edges))
        self.assertFalse(any(e['relation']=='实控人' for e in edges))
        for field in ['person-a','person-b','甲某','乙某','丙某','丁某','路人',CODE]:
            self.assertNotIn(field,str(edges))
        for e in edges:
            self.assertIsNotNone(cs.source(self.p,self.pages,e['ref']))
            self.assertIsNone(cs.source(dict(self.p,revision=2),self.pages,e['ref']))
        self.db['firms'][1][0]['OperId']='different'
        self.assertFalse(any(e['to']==OTHER and e['relation']=='法定代表人' for e in self.query()['relationships']))

    def test_transfer_phase_and_exclusive_licence(self):
        self.pages[0]['text']='核心授权专利 '+NUM
        self.db['patents']=[({'授权公告号':NUM,'申请人':OTHER,'申请人统一社会信用代码':SECOND,
                              '当前权利人':ORG+';'+OTHER,'当前权利人统一社会信用代码':CODE+';'+SECOND,
                              '当前法律状态':'专利权有效'},'a',2)]
        for code,expected in [('TA01','申请权转移登记'),('TR01','专利权转移登记')]:
            xml=cs.ET.fromstring(f'<doc><legal-event code="{code}"><event-detail label="变更后权利人">{ORG}</event-detail></legal-event>'
                f'<legal-event code="EE01"><event-detail label="受让人">{ORG}</event-detail>'
                f'<event-detail label="许可种类">独占许可</event-detail></legal-event></doc>')
            self.db['xml'][NUM]=(xml,'b',1)
            r=self.query()
            rel={e['relation'] for e in r['relationships']}
            self.assertTrue({'共同权利人','独占许可备案',expected}<=rel)
            self.assertEqual(1,len({ '申请权转移登记','专利权转移登记'}&rel))
            self.assertFalse(r['risks'])
            self.assertEqual(r['counts']['conflict'],0)
            self.assertIsNone(r['gates']['ip']['value'])

    def test_unrelated_people_and_unrelated_licences(self):
        self.db['firms'][0][0]['Employees']=[{'Name':'甲某','KeyNo':'x','Job':'财务'},
                                              {'Name':'甲某','KeyNo':'y','Job':'技术'}]
        self.db['patents']=[({'授权公告号':NUM,'申请人':OTHER,'申请人统一社会信用代码':SECOND,
                              '当前权利人':OTHER,'当前权利人统一社会信用代码':SECOND,'发明人':'甲某'},'a',2)]
        self.db['xml'][NUM]=(cs.ET.fromstring(f'<doc><legal-event code="EE01"><event-detail label="受让人">{OTHER}</event-detail></legal-event></doc>'),'b',1)
        self.assertFalse(self.query()['relationships'])
        self.pages[0]['text']='参考专利 '+NUM
        rel={e['relation'] for e in self.query()['relationships']}
        self.assertFalse(rel)
        self.pages[0]['text']='核心专利号 '+NUM
        rel={e['relation'] for e in self.query()['relationships']}
        self.assertNotIn('同名发明人',rel)
        self.assertNotIn('实施许可备案',rel)
        self.p['org']='其他主体'
        self.assertFalse(self.query()['relationships'])

    def test_declared_role_without_corporate_appointment(self):
        self.p['registration']['division']='技术负责人：甲某，实际控制人：乙某。'
        result=self.query()
        self.assertEqual({'申报实控人','申报技术岗位'},{r['relation'] for r in result['relationships']})
        self.assertFalse(result['risks'])

    def test_pending_transfer_is_not_registration(self):
        self.pages[0]['text']='核心专利号 '+NUM
        self.db['patents']=[({'授权公告号':NUM,'当前权利人':OTHER,
                             '当前权利人统一社会信用代码':SECOND,'当前法律状态':'专利权有效'},'a',2)]
        xml=cs.ET.fromstring(f'<doc><legal-event code="TR01"><event-title>申请中</event-title>'
            f'<event-detail label="变更后权利人">{ORG}</event-detail></legal-event></doc>')
        self.db['xml'][NUM]=(xml,'q',2)
        self.assertNotIn('专利权转移登记',str(self.query()['relationships']))

    def test_sheet_reader(self):
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            z.writestr('xl/worksheets/sheet1.xml','<sheet><row r="1"><c r="A1" t="inlineStr"><is><t>标题</t></is></c></row><row r="3"><c r="A3"><v>2</v></c></row></sheet>')
        self.assertEqual(list(cs._sheet(stream.getvalue())),[(3,{'标题':'2'})])

    def test_missing_pool(self):
        with patch.object(cs,'_catalog',return_value=None):
            self.assertEqual('unavailable',self.query()['status'])


if __name__=='__main__':
    unittest.main()
