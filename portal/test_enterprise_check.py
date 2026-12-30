"""No live calls. All company identities and keys below are synthetic."""
import concurrent.futures
import json
import os
import tempfile
import time
from pathlib import Path
from unittest import TestCase, mock
import enterprise_check as check
import research_jobs as jobs


NAME='本地联调材料有限公司'
CODE='91330000A123456789'


class CompanyChecks(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ,MOYAN_PRIVATE_DIR=str(self.root)))
        if os.name!='nt':
            self.enterContext(mock.patch('sms_local.protect',side_effect=lambda body,decode=False:body[::-1]))
        self.transport=self.enterContext(mock.patch('research_sources._optional_transport'))
        self.transport.return_value=dict(Status='200',Result=dict(Name=NAME,Status='存续',CreditCode=CODE,
            RegistCapi='60万元',Contact='private-contact',Partners=[
                dict(StockName='法人出资企业有限公司',StockPercent='30%'),dict(StockName='自然人',StockPercent='70%')]))
        self.p=dict(org=NAME,registration=dict(creditCode=CODE))

    def prepare(self):
        check.configure(NAME,'key_synthetic_000','secret_synthetic_000')

    def test_no_unrelated_query(self):
        self.assertEqual(check.state(self.p)[0],'setup')
        self.prepare()
        self.assertEqual(check.state(dict(org='光学课题组（模拟）'))[0],'team')
        self.assertEqual(check.state(dict(self.p,noCompany=True))[0],'absent')
        self.assertEqual(check.state(dict(org='样例检测有限公司'))[0],'simulated')
        self.assertEqual(check.request_once('其他材料有限公司'),'unreleased')
        self.transport.assert_not_called()

    def test_reuse_and_scope(self):
        self.prepare()
        self.assertEqual(check.request_once(NAME),'ok')
        self.assertEqual(check.request_once(NAME),'ok')
        self.assertEqual(self.transport.call_count,1)
        status,r=check.state(self.p)
        self.assertEqual(status,'ok')
        it,raw=check.item(r)
        self.assertNotIn('private-contact',raw.decode())
        self.assertNotIn('自然人',raw.decode())
        self.assertEqual(len(it['corporateShareholders']),1)
        self.assertEqual(check.state(dict(self.p,registration={}))[0],'code')
        self.assertEqual(check.state(dict(self.p,registration={'creditCode':'8'*18}))[0],'mismatch')
        self.assertEqual(check.state(dict(self.p,org='其他材料有限公司'))[0],'unreleased')
        for f in self.root.rglob('*'):
            if f.is_file():
                content=f.read_bytes()
                for item in ('secret_synthetic_000',NAME,CODE):self.assertNotIn(item.encode(),content)

    def test_closed_after_failure(self):
        self.prepare()
        self.transport.side_effect=TimeoutError
        self.assertEqual(check.request_once(NAME),'failed')
        with self.assertRaises(ValueError):self.prepare()
        self.assertEqual(check.request_once(NAME),'failed')
        self.assertEqual(self.transport.call_count,1)

    def test_once_even_when_two_clicks_arrive(self):
        self.prepare()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(check.request_once,[NAME,NAME]))
        self.assertIn('ok',result)
        self.assertEqual(self.transport.call_count,1)

    def test_exact_company(self):
        self.prepare()
        self.transport.return_value['Result']['Name']='其他材料有限公司'
        self.assertEqual(check.request_once(NAME),'mismatch')
        self.assertIsNone(check.state(self.p)[1])

    def test_peer_is_a_filing_not_applicant_evidence(self):
        self.prepare()
        self.assertEqual(check.request_once(NAME),'ok')
        local=check.directory()/'public-peer.json'
        ref=dict(name=NAME,code=CODE,page=7,url='https://example.org/filing',sha256='0'*64)
        local.write_text(json.dumps(ref),'utf8')
        filing=dict(id='ref',provenance='verified_catalog',kind='filing',url=ref['url'],sha256=ref['sha256'])
        project=dict(org='测试课题组（模拟）')
        c,i,b=jobs.company_view(project,[],[filing])
        self.assertEqual(c['state'],'team')
        self.assertFalse(c['rows'])
        self.assertFalse(c['owners'])
        self.assertTrue(c['peer']['verified'])
        self.assertIn(CODE,b.decode())
        self.assertEqual(i['kind'],'registry')
        c,i,b=jobs.company_view(project,[],[dict(filing,sha256='1'*64)])
        self.assertNotIn('peer',c)
        self.assertIsNone(i)
        self.assertIsNone(b)
        c,i,b=jobs.company_view(self.p,[],[filing])
        self.assertNotIn('peer',c)
        self.assertEqual(c['state'],'ok')
        self.assertTrue(c['owners'])
        self.assertEqual(self.transport.call_count,1)

    def test_scope_is_recomputed(self):
        self.prepare()
        self.assertFalse(jobs.approve(dict(org='甲公司（模拟）有限公司'),[])['companies'])
        self.assertFalse(jobs.approve(dict(self.p,noCompany=True),[])['companies'])
        self.assertEqual(jobs.approve(self.p,[])['companies'],[NAME])
        self.assertEqual(check.request_once(NAME),'ok')
        c,it,raw=jobs.company_view(dict(self.p,registration=dict(creditCode='7'*18)),[],[])
        self.assertEqual(c['state'],'mismatch')
        self.assertIsNone(it)
        self.assertFalse(c['rows'])
