"""Run with python -B -m unittest -v test_sessions.

Full WSGI requests against a disposable database, no listening socket, no real accounts.
The two tabs share a browser cookie but carry their own last-rendered actor id.
"""
import io
import json
import os
import secrets
import tempfile
import unittest
from test_projects import synthetic_form
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

import server


LOCAL = 'http://127.0.0.1:18799'
REMOTE = 'https://portal.example.invalid'
ADMIN = 'synthetic-center'
FORM = dict(title='模拟水处理', field='分离膜', summary='两批材料测试',
            team=[dict(name='模拟成员', role='试验')])
FORM = synthetic_form(**FORM)
TMP = Path(tempfile.gettempdir())


class Sessions(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            'MEMBRANE_ACCOUNT_REGISTRATION': '1',
            'MEMBRANE_SMS_ENABLED': '0',
            'MEMBRANE_PHONE_KEY': '',
        }))
        self.enterContext(patch.object(server, 'ai_ready', return_value=False))
        self.route = self.enterContext(patch.object(server.packet, 'route',
                return_value=(b'{}', 'application/json', None)))
        self.dataset = self.enterContext(patch.object(server.packet, 'dataset',
                return_value=({'docs': [], 'cases': [], 'board': [], 'trials': [], 'resources': []}, [], b'')))
        self.enterContext(patch.multiple(server, DB=None, CIPHER=None, SETUP=None, ORIGINS=set()))
        self.home = self.enterContext(tempfile.TemporaryDirectory(dir=TMP, prefix='portal-sessions-'))
        self.setup_key = server.init(self.home, [LOCAL, REMOTE])
        self.secret = secrets.token_urlsafe(24)
        setup = dict(key=self.setup_key, account=ADMIN, password=self.secret, name='模拟中心')
        self.center, _ = self.login('setup', setup)

    def request(self, path, data=None, user=None, actor=None, remote=False, cross=False, get=False):
        origin = REMOTE if remote else LOCAL
        body = dict(data or {})
        if actor is not None:
            body['_actor'] = actor
        raw = json.dumps(body).encode()
        env = {
            'PATH_INFO': path if get else '/api/'+path, 'REQUEST_METHOD': 'GET' if get else 'POST',
            'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json',
            'HTTP_HOST': origin.split('//')[1], 'REMOTE_ADDR': '127.0.0.1',
            'HTTP_ORIGIN': 'https://other.example.invalid' if cross else origin,
            'HTTP_SEC_FETCH_SITE': 'cross-site' if cross else 'same-origin',
            'HTTP_COOKIE': user['cookie'] if user else '', 'wsgi.input': io.BytesIO(raw)
        }
        response = {}
        def start(status, headers):
            response.update(status=int(status[:3]), headers=dict(headers))
        output = b''.join(server.app(env, start))
        status, headers = response['status'], response['headers']
        self.assertNotEqual(status, 500, path)
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        return status, json.loads(output), headers.get('Set-Cookie')

    def login(self, path, payload, user=None, actor='', remote=False):
        code, out, cookie = self.request(path, payload, user, actor, remote)
        self.assertEqual(code, 200, (path, out.get('error')))
        key = '__Host-mem_sid' if remote else 'mem_sid'
        morsel = SimpleCookie(cookie)[key]
        self.assertTrue(morsel['httponly'])
        self.assertEqual(morsel['samesite'], 'Strict')
        self.assertEqual(bool(morsel['secure']), remote)
        return dict(out['user'], cookie=key+'='+morsel.value), out

    def signup(self, account='synthetic-applicant'):
        person, _ = self.login('auth/register', dict(account=account, name='模拟申报人',
                              role='staff', password=self.secret))
        self.assertEqual(person['role'], 'applicant')
        return person

    def api(self, path, user, expect=200, **data):
        status, out, _ = self.request(path, data, user, user['id'])
        self.assertEqual(status, expect, (path, out.get('error')))
        return out.get('project', out)

    def expert(self, account):
        invite = self.api('invite', self.center, name=account, specialty='技术专家')
        inp = dict(account=account, password=self.secret, invite=invite['code'])
        expert, _ = self.login('accept', inp)
        self.assertEqual(expert['role'], 'expert')
        self.assertEqual(self.request('accept', inp, actor='')[0], 403)
        return expert

    def change(self, op, user, project, expect=200, **data):
        return self.api('projects/'+op, user, expect, id=project['id'], version=project['version'], **data)

    def test_local_evidence_requires_matching_original_and_organization(self):
        import hashlib,zipfile
        root=Path(self.home)
        inbox=root/'01_中心收件箱与项目申报来件'/'case'
        inbox.mkdir(parents=True)
        doc=inbox/'form.docx'
        with zipfile.ZipFile(doc,'w') as stream:
            stream.writestr('word/document.xml','<document><name>Simulated Alpha</name></document>')
        docref=dict(kind='bp',size=doc.stat().st_size,digest=hashlib.sha256(doc.read_bytes()).hexdigest())
        pr=dict(org='Simulated Alpha',registration={'confirmed':True})
        with patch.dict(os.environ,MOYAN_EVIDENCE_ROOT=str(root/'evidence')):
            self.assertTrue(server._internal_search(pr,[docref],self.center))
            self.assertFalse(server._internal_search(dict(pr,org='Different company'),[docref],self.center))
            self.assertFalse(server._internal_search(pr,[dict(docref,digest='0'*64)],self.center))
            self.assertFalse(server._internal_search(pr,[docref],{'role':'expert'}))

    def test_workpaper_access_version_and_private_stage_upload(self):
        owner=self.signup()
        specialist=self.expert('synthetic-assessor')
        form=dict(FORM,registration=dict(FORM['registration'],track='I',confirmed=True))
        draft=self.api('projects/create',owner,**form)
        pid=draft['id']
        body=dict(version=draft['version'],id=pid,bytes='QUJD',pages=[dict(page=1,text='TRL 4，3 批样品检测达标。')])
        self.api('files/add',owner,name='初筛评分表_空表模板.txt',**body)
        self.change('submit',owner,draft,400)
        self.api('files/add',owner,name='测试材料.txt',**dict(body,bytes='WFla'))
        self.change('submit',owner,draft)
        self.api('projects/report',owner,403,id=pid,version=1)
        pr=self.api('projects/get',self.center,id=pid)
        pr=self.change('update',self.center,pr,expertId=specialist['id'])
        paper=self.change('report',self.center,pr)
        status,opening,_=self.request('projects/get',dict(id=pid,workspace=True,analysis=True),self.center,self.center['id'])
        self.assertEqual(status,200)
        self.assertEqual(opening['paper'],paper)
        self.assertEqual(opening['nodes']['version'],pr['version'])
        for actor in (owner,specialist):
            status,opening,_=self.request('projects/get',dict(id=pid,workspace=True,analysis=True),actor,actor['id'])
            self.assertEqual(status,200)
            self.assertEqual('paper' in opening,actor['role']=='expert')
            if actor['role']=='expert':self.assertFalse(opening['paper']['external'])
        self.assertEqual(paper['rubric']['track'],'I')
        self.assertEqual(len(paper['flow']),5)
        self.assertEqual(sum(g['reference'] for g in paper['groups']),1)
        self.assertTrue(paper['drafts']['finance'])
        self.change('ballot',self.center,pr,403,independent=True)
        private=self.api('files/add',self.center,name='内部阶段报告.txt',kind='internal',
                         id=pid,version=pr['version'],bytes='QUJD',pages=[dict(page=1,text='internal only')])
        self.change('report',self.center,pr,409)
        self.assertGreater(private['version'],pr['version'])
        for actor in (owner,specialist):
            status,space,_=self.request('projects/get',dict(id=pid,workspace=True),actor,actor['id'])
            self.assertEqual(status,200)
            self.assertNotIn(private['id'],[a['id'] for a in space['files']])
            self.api('files/pages',actor,403,id=pid,fid=private['id'])
        assigned=self.api('projects/get',specialist,id=pid)
        self.assertNotIn('registration',assigned)
        report=self.change('report',specialist,assigned)
        self.assertEqual(report['role'],'技术')
        self.assertFalse(report['external'])
        self.assertEqual(report['rubric']['track'],'I')
        args=dict(note='复核原始数据',scores={k:7.5 for k,_,_ in server.rubric.TRACKS['I']})
        self.change('ballot',specialist,assigned,403,**args)
        self.change('ballot',specialist,assigned,independent=True,**args)
        self.change('ballot',specialist,assigned,409,independent=True,**args)
        pr=self.api('projects/get',self.center,id=pid)
        self.assertEqual(self.change('report',self.center,pr)['rubric']['panel']['count'],1)
        self.change('update',self.center,pr,expertId='')
        self.change('report',specialist,assigned,403)

    def test_shared_cookie_blocks_old_tab_and_preserves_active_session(self):
        a = self.signup()
        payload = {'account': ADMIN, 'password': self.secret}
        self.api('auth/logout', a)
        active, _ = self.login('auth/login', payload)
        self.assertEqual(active['id'], self.center['id'])
        self.assertEqual(self.request('projects/list', user=a)[0], 401)
        ticket = dict(name='模拟评审', specialty='技术专家')
        for path, data in [('projects/list', {}), ('invite', ticket), ('auth/logout', {})]:
            with self.subTest(operation=path):
                status, out, new = self.request(path, data, active, a['id'])
                self.assertIn(status, (401, 403, 409))
                self.assertIsNone(new)
                self.assertNotIn('projects', out)
                self.assertNotIn('code', out)
                self.assertEqual(self.api('auth/me', active)['user']['id'], active['id'])

    def test_stale_guest_login_and_register_cannot_take_over_another_tab(self):
        for path, form in [
            ('auth/login', {'account': ADMIN, 'password': self.secret}),
            ('auth/register', dict(name='旧窗口', account='synthetic-stale', password=self.secret))
        ]:
            with self.subTest(path=path):
                secondary, _ = self.login('auth/login', {'account': ADMIN, 'password': self.secret})
                code, _, new = self.request(path, form, secondary, '')
                self.assertIn(code, (401, 403, 409))
                self.assertIsNone(new)
                self.assertEqual(self.api('auth/me', secondary)['user']['id'], secondary['id'])
        self.assertEqual(self.api('auth/me', self.center)['user']['id'], self.center['id'])

    def test_same_role_old_tab_cannot_submit_another_owners_draft(self):
        a = self.signup()
        b = self.signup('synthetic-other')
        draft = self.api('projects/create', b, **FORM)
        self.api('projects/get', a, 404, id=draft['id'])
        status, out, _ = self.request('projects/create', FORM, b, a['id'])
        self.assertIn(status, (401, 403, 409))
        self.assertNotIn('project', out)
        self.assertEqual(len(self.api('projects/list', b)['projects']), 1)
        # Legacy clients without _actor must still be constrained to the actual session.
        self.assertEqual(self.request('projects/get', {'id': draft['id']}, a)[0], 404)

    def test_project_scope_expert_transfer_and_review_attribution(self):
        a = self.signup()
        e1, e2 = self.expert('synthetic-first'), self.expert('synthetic-second')
        draft = self.api('projects/create', a, **FORM)
        pid = draft['id']
        self.api('projects/get', self.center, 404, id=pid)
        self.change('submit', a, draft, 400)
        self.api('files/add', a, version=draft['version'], id=pid, name='模拟申报材料.txt',
                 bytes='QUJD', pages=[{'page': 1, 'text': 'ABC'}])
        self.change('submit', a, draft)
        p = self.api('projects/get', self.center, id=pid)
        self.change('update', self.center, p, expertId=e1['id'])
        p = self.api('projects/get', e1, id=pid)
        self.api('projects/get', e2, 404, id=pid)
        self.change('review', self.center, self.api('projects/get', self.center, id=pid), 409,
                    text='中心不应代专家提交', grade='B')
        self.change('review', e1, p, text='仅前任与中心可见', grade='B')
        self.api('remember', e1, id=pid, turns=[{'q':'模拟私有提问'}])
        mine = self.api('projects/get', a, id=pid)
        self.assertNotIn('review', mine)
        self.assertNotIn('仅前任与中心可见', str(mine))
        p = self.api('projects/get', self.center, id=pid)
        self.assertIn('仅前任与中心可见', str(p))
        self.change('update', self.center, p, expertId=e2['id'])
        self.api('projects/get', e1, 404, id=pid)
        self.api('recall', e1, 403, id=pid)
        self.api('files/list', e1, 403, id=pid)
        self.api('permits/list', e2, 403, id=pid)
        p = self.api('projects/get', e2, id=pid)
        self.assertFalse(p['grade'])
        self.assertEqual(self.api('recall', e2, id=pid)['turns'], [])
        self.assertNotIn('仅前任与中心可见', str(p))
        self.assertNotIn(e1['name'], str(p))

    def test_private_files_public_snapshot_and_permit_revocation(self):
        a = self.signup()
        b = self.signup('synthetic-independent')
        first = self.api('projects/create', a, **FORM)
        pid = first['id']
        body = dict(id=pid, name='test.txt', bytes='QUJD', pages=[{'page': 1, 'text': 'ABC'}])
        doc = self.api('files/add', a, version=first['version'], **body)
        self.change('submit', a, first)
        self.api('files/pages', b, 403, id=pid, fid=doc['id'])
        self.assertEqual(self.api('files/pages', self.center, id=pid, fid=doc['id'])['pages'][0]['text'], 'ABC')
        self.api('permits/request', self.center, id=pid, category='education', why='申请核验本人教育材料')
        grant = self.api('permits/list', a, id=pid)['items'][0]
        ticket = grant['ticket']
        self.api('permits/grant', b, 403, id=pid, ticket=ticket, own=True, person=a['name'])
        self.api('permits/grant', a, id=pid, ticket=ticket, own=True, person=a['name'])
        self.api('permits/lookup', self.center, 403, id=pid, ticket=ticket)
        self.api('permits/withdraw', a, id=pid, ticket=ticket)
        self.api('permits/confirm', self.center, 403, id=pid, ticket=ticket, result='seen', manual=True)
        self.assertEqual(self.api('permits/list', self.center, id=pid)['items'][0]['state'], 'withdrawn')
        p = self.api('projects/get', self.center, id=pid)
        self.change('request', self.center, p, text='请补交第二批次记录')
        p = self.api('projects/get', a, id=pid)
        p = self.change('save', a, p, summary='尚未对外提交的补充')
        extra = self.api('files/add', a, version=p['version'], id=pid, name='extra.txt',
                         bytes='REVG', pages=[{'page': 1, 'text': 'DEF'}])
        self.api('files/pages', self.center, 403, id=pid, fid=extra['id'])
        self.assertEqual(self.api('projects/get', self.center, id=pid)['summary'], FORM['summary'])
        self.change('submit', a, p)
        self.assertEqual(self.api('files/pages', self.center, id=pid, fid=extra['id'])['pages'][0]['text'], 'DEF')
        self.assertEqual(self.api('projects/get', self.center, id=pid)['summary'], '尚未对外提交的补充')

    def test_contest_local_only_and_disabled_session(self):
        a = self.signup()
        staff_remote, _ = self.login('auth/login', {'account': ADMIN, 'password': self.secret}, remote=True)
        for context, remote in ((a, False), (staff_remote, True), (None, False)):
            for path in ['/contest/check', '/contest/boot.js', '/contest/proof/0']:
                status, _, _ = self.request(path, user=context, remote=remote, get=True)
                self.assertEqual(status, 403)
            self.assertIn(self.request('packet', user=context, remote=remote)[0], (401, 403))
        self.route.assert_not_called()
        self.dataset.assert_not_called()
        self.assertEqual(self.request('/contest/check', user=self.center, get=True)[0], 200)
        self.assertEqual(self.request('packet', user=self.center)[0], 200)
        self.assertEqual(self.request('auth/logout', user=self.center, cross=True)[0], 403)
        with closing(server.connect()) as db, db:
            db.execute('UPDATE auth_users SET enabled=0 WHERE id=?', (self.center['id'],))
        self.assertEqual(self.request('/contest/check', user=self.center, get=True)[0], 403)
        self.assertEqual(self.request('projects/list', user=self.center)[0], 401)
        self.assertEqual(self.request('projects/list', user=staff_remote, remote=True)[0], 401)


if __name__ == '__main__':
    unittest.main()
