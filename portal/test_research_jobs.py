"""End-to-end isolation checks for the staff-only evidence worker, with no live traffic."""
import base64
import hashlib
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import research_jobs as jobs
import test_sessions as sessions


class ResearchJobs(unittest.TestCase):
    setUp = sessions.Sessions.setUp
    login = sessions.Sessions.login
    request = sessions.Sessions.request
    api = sessions.Sessions.api
    signup = sessions.Sessions.signup
    change = sessions.Sessions.change
    expert = sessions.Sessions.expert

    def submit(self):
        owner=self.signup()
        expert=self.expert('sample-expert')
        p=self.api('projects/create',owner,**dict(sessions.FORM,title='模拟纳滤膜测试'))
        self.api('files/add',owner,id=p['id'],version=p['version'],bytes=base64.b64encode('模拟纳滤膜'.encode()).decode(),
                 name='sample.txt',pages=[dict(page=1,text='模拟纳滤膜')])
        self.change('submit',owner,p)
        return self.api('projects/get',self.center,id=p['id']), owner, expert

    def test_isolation_idempotency_and_message_revocation(self):
        p,owner,expert=self.submit()
        self.enterContext(patch.dict(os.environ,MOYAN_RESEARCH_PUBLIC='1',MOYAN_ENABLE_RESEARCH_MAIL='0'))
        for user in (owner,expert):
            for op in ('deepinbox','deepstart','deepmail','deepstatus','deepread','deepreport','deepfile'):
                self.change(op,user,p,403,consent=True)
        self.change('deepstart',self.center,p,403)
        self.change('deepstart',self.center,p,400,consent=True,recipient='broken\r\nHeader:')
        with patch.object(jobs.POOL,'submit',side_effect=lambda f:f()), \
             patch.object(jobs.research_sources,'collect',return_value=dict(items=[],errors=[])) as fake:
            first=self.change('deepstart',self.center,p,consent=True)
            second=self.change('deepstart',self.center,p,consent=True)
            self.assertEqual(first,second)
            self.assertEqual(fake.call_count,1)
        status=self.change('deepstatus',self.center,p)
        self.assertEqual(status['phase'],'partial')
        self.assertEqual(status['notice']['pct'],100)
        self.assertEqual(status['verification']['verified'],0)
        inbox=lambda:self.api('projects/deepinbox',self.center)['items']
        self.assertFalse(inbox()[0]['read'])
        self.assertTrue(self.api('projects/deepmail',self.center,**first)['text'])
        self.api('projects/deepread',self.center,**first)
        self.assertTrue(inbox()[0]['read'])
        self.api('files/add',self.center,id=p['id'],version=p['version'],kind='internal',name='internal.txt',
                 bytes='RE9D',pages=[dict(page=1,text='additional data')])
        self.assertEqual(inbox(),[])
        self.api('projects/deepmail',self.center,403,**first)
        self.change('deepstatus',self.center,p,409)

    def test_failure_and_opt_out(self):
        p,*_=self.submit()
        with patch.dict(os.environ,MOYAN_RESEARCH_PUBLIC='1'),patch.object(jobs.POOL,'submit',side_effect=lambda f:f()), \
                patch.object(jobs.research_sources,'collect',side_effect=TimeoutError),patch.object(jobs,'send_record') as send:
            self.change('deepstart',self.center,p,consent=True,notify=False)
            self.assertEqual(self.change('deepstatus',self.center,p)['phase'],'failed')
            self.assertEqual(self.api('projects/deepinbox',self.center)['items'],[])
            send.assert_not_called()

    def test_path_hash_and_company_exact_match(self):
        home=Path(self.home)
        (home/'originals').mkdir(exist_ok=True)
        f=home/'originals'/'test'
        f.write_bytes(b'SAMPLE')
        info={'file':'originals/test','sha256':hashlib.sha256(b'SAMPLE').hexdigest()}
        self.assertEqual(jobs.safe_file(home,info),f)
        with self.assertRaises(ValueError):jobs.safe_file(home,dict(info,file='../other'))
        f.write_bytes(b'changed')
        with self.assertRaises(ValueError):jobs.safe_file(home,info)
        row=dict(kind='registry',id='ref',registration={'Name':'A公司','Status':'存续'},corporateShareholders=[])
        self.assertFalse(jobs.registry(dict(org='A公司二号'),[],[row])['rows'])
        self.assertTrue(jobs.registry(dict(org='A公司模拟'),[],[dict(row,registration={'Name':'A公司模拟','Status':'存续'})])['rows'])
