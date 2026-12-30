"""Automatic discovery uses controlled terms and never submits a private draft."""
import base64
import os
import unittest
from contextlib import closing
from unittest.mock import patch

import evidence_checks
import research_auto as auto
import research_jobs as jobs
import server
import test_sessions as sessions


class AutomaticTests(unittest.TestCase):
    setUp = sessions.Sessions.setUp
    login = sessions.Sessions.login
    request = sessions.Sessions.request
    api = sessions.Sessions.api
    signup = sessions.Sessions.signup
    change = sessions.Sessions.change

    def test_draft_to_staff(self):
        owner=self.signup()
        self.enterContext(patch.dict(os.environ,MOYAN_RESEARCH_PUBLIC='1',MOYAN_RESEARCH_AUTO='1',
                                     MOYAN_ENABLE_RESEARCH_MAIL='0',MOYAN_SERVER_PARSE='0'))
        self.enterContext(patch.object(jobs.POOL,'submit',side_effect=lambda fn:fn()))
        p=self.api('projects/create',owner,**dict(sessions.FORM,title='模拟纳滤膜测试'))
        text='纳滤膜试验 代号 private123 申请人 保密大学王某教授 CN11111111A'
        upload=self.api('files/add',owner,id=p['id'],version=p['version'],
                        bytes=base64.b64encode(text.encode()).decode(),name='sample.txt',
                        pages=[dict(page=1,text=text)])
        self.assertTrue(upload['discovery'])
        calls=[]
        def fake(project,pages,folder,*args,**kwargs):
            plan=kwargs['public_plan']
            calls.append((project,pages,plan))
            (folder/'originals').mkdir(parents=True,exist_ok=True)
            raw=b'synthetic reference'
            (folder/'originals'/'test.pdf').write_bytes(raw)
            import hashlib
            return dict(items=[dict(id='sample',title='public',url='https://example.org/test.pdf',at='test',
                file='originals/test.pdf',kind='paper',sha256=hashlib.sha256(raw).hexdigest())],
                plan=plan,errors=[])
        self.enterContext(patch.object(jobs.research_sources,'collect',side_effect=fake))
        with closing(server.connect()) as db,db:
            db.execute('UPDATE discovery_queue SET due=0')
        self.assertTrue(auto.tick(server))
        with closing(server.connect()) as db,db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM research_tasks').fetchone()[0],0)
        self.change('submit',owner,p)
        self.assertTrue(auto.tick(server))
        self.assertFalse(auto.tick(server))
        p=self.api('projects/get',self.center,id=p['id'])
        self.change('deepstatus',owner,p,403)
        status=self.change('deepstatus',self.center,p)
        self.assertEqual(status['phase'],'partial',status.get('notice'))
        self.assertTrue(status['automatic'])
        self.assertIn('sample',[x['id'] for x in status['items']])
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][:2],({},[]))
        self.assertNotIn('private123',str(calls))
        self.assertNotIn('CN11111111A',str(calls))
        self.assertEqual(calls[0][2]['companies'],[])
        self.assertEqual(calls[0][2]['people'],[])

    def test_off_means_off(self):
        with patch.dict(os.environ,MOYAN_RESEARCH_PUBLIC='0',MOYAN_RESEARCH_AUTO='1'):
            self.assertFalse(auto.schedule(None,'draft',True))

    def test_independent_measurements(self):
        run=lambda key,text:evidence_checks.calculate(key,[{'text':text,'page':2,'id':'file'}])
        out=run('CER','热收缩率三批分别为1.8%、2.1%、1.9%，目标不高于2%')
        self.assertEqual([x['value']for x in out],['1 / 3 批','1.93%'])
        self.assertEqual(out[0]['page'],2)
        self.assertFalse(run('ALK','竞品面积电阻由0.9增至1.1 Ω·cm²'))
        self.assertFalse(run('ALK','面积电阻由0增至0.31 Ω·cm²'))
        self.assertFalse(run('ALK','面积电阻由0.4增至0.7 Ω·cm²。面积电阻由0.5增至0.8 Ω·cm²。'))
        self.assertEqual(run('N','测试压力0.45MPa。通量为23 LMH，截留率96.2%')[0]['value'],'5.11 LMH/bar')

    def test_area_unit_must_be_present(self):
        page={'text':'面积电阻由0.20增至0.25 Ω·cm。'}
        self.assertEqual(evidence_checks.calculate('ALK',[page]),[])
        page['text']=page['text'].replace('cm','cm^2')
        self.assertEqual(evidence_checks.calculate('ALK',[page])[0]['value'],'25%')

    def test_draft_routing(self):
        plan,_=auto._key({},[{'text':'一种碱性电解槽复合隔膜，电话 13800000000'}])
        self.assertIn('electrolysis',plan['en'])
        self.assertNotIn('138',str(plan))
