"""Isolated evidence workflow checks. Run python -B -m unittest -v test_leads."""
import sqlite3
import time
import unittest
from test_projects import synthetic_form

import leads
import projects


APPLICANT = {'id': 'a', 'role': 'applicant', 'name': '申报人甲'}
OTHER = {'id': 'b', 'role': 'applicant', 'name': '申报人乙'}
STAFF = {'id': 's', 'role': 'staff', 'name': '模拟中心'}
EXPERT = {'id': 'x', 'role': 'expert', 'name': '评审甲'}
OTHER_EXPERT = {'id': 'y', 'role': 'expert', 'name': '评审乙'}
FORM = {'title': '模拟涂布膜', 'summary': '只有技术方向',
        'team': [{'name': '模拟甲', 'role': '负责人'}]}
FORM = synthetic_form(**FORM)
PLAN = dict(topic='team', channel='team', question='谁负责上次交付？',
            followup='核对历史交付记录', due='2027-01-03', verdict='pending')


class EvidenceChecks(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        projects.init(self.db)
        leads.init(self.db)
        leads.init(self.db)
        self.db.execute('CREATE TABLE auth_users(id TEXT PRIMARY KEY,role TEXT,name TEXT,enabled INT)')
        self.db.executemany('INSERT INTO auth_users VALUES (?,?,?,1)',
                            ((u['id'], u['role'], u['name']) for u in (APPLICANT, OTHER, STAFF, EXPERT, OTHER_EXPERT)))
        self.db.execute('''CREATE TABLE permits(pid TEXT,uid TEXT,rev INT,category TEXT,
                         state TEXT,responded INT,until INT)''')
        self.db.commit()
        self.draft = self.project('create', APPLICANT, FORM)
        self.pid = self.draft['id']
        self.filed = self.change('submit', APPLICANT)

    def project(self, op, user=STAFF, d=None):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            code, answer = projects.handle(self.db, '/api/projects/' + op, d or {'id': self.pid}, user)
            self.assertEqual(200, code, answer)
            return answer['project']

    def change(self, op, actor, **fields):
        p = self.project('get', actor)
        return self.project(op, actor, {**fields, 'id': p['id'], 'version': p['version']})

    def call(self, op='list', user=STAFF, **kw):
        data = dict(id=self.pid, op=op)
        if op in ('create', 'update'):
            data.update(PLAN, revision=1)
        data.update(kw)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return leads.handle(self.db, data, user)

    def test_internal_only_and_no_automatic_decision(self):
        before = self.project('get')
        self.assertEqual(self.call()['items'], [])
        first = self.call('create')['items'][0]
        self.assertEqual(first['verdict'], 'pending')
        self.assertNotIn('actorId', first)
        self.assertEqual(before, self.project('get'))
        self.assertEqual(self.project('get', APPLICANT), self.filed)
        for actor in (None, APPLICANT, OTHER, EXPERT, OTHER_EXPERT):
            for op in ('list', 'create', 'history', 'credit'):
                with self.subTest(actor=actor, op=op), self.assertRaises(PermissionError):
                    self.call(op, actor, lead=first['lead'])
        self.change('update', STAFF, expertId=EXPERT['id'])
        reviewer = self.call('list', EXPERT)
        self.assertFalse(reviewer['write'])
        self.assertNotIn('credit', reviewer)
        self.assertEqual(reviewer['items'], [first])
        self.assertEqual(self.call('history', EXPERT, lead=first['lead'])['items'], [first])
        for op in ('create', 'update', 'credit'):
            with self.assertRaises(PermissionError):
                self.call(op, EXPERT)
        self.change('update', STAFF, expertId=OTHER_EXPERT['id'])
        with self.assertRaises(PermissionError):
            self.call('history', EXPERT, lead=first['lead'])
        self.assertEqual(self.call('list', OTHER_EXPERT)['items'], [first])

    def test_dual_window_reclassification_and_history(self):
        lead = self.call('create')['saved']
        update = dict(lead=lead, version=1, verdict='support', source='试验记录，第 3 页',
                      finding='记录包含签字与交付时间', reason='已核对第一版')
        self.call('update', **update)
        with self.assertRaises(ValueError):
            self.call('update', **update)
        update.update(version=2, verdict='conflict', reason='样品编号与旧表不一致', finding='编号不符')
        self.call('update', **update)
        self.call('update', lead=lead, version=3, reason='后续改为线下跟进', closed=True,
                  followup='', due='')
        self.assertTrue(self.call()['items'][0]['closed'])
        self.call('update', lead=lead, version=4, reason='新交付记录到达')
        self.assertFalse(self.call()['items'][0]['closed'])
        hist = self.call('history', lead=lead)['items']
        self.assertEqual([5, 4, 3, 2, 1], [v['version'] for v in hist])
        self.assertEqual([x['verdict'] for x in hist[2:]], ['conflict', 'support', 'pending'])
        self.assertNotIn('编号不符', str(self.project('get', APPLICANT)))

    def test_stale_submission_and_closed_projects(self):
        key = self.call('create')['saved']
        self.change('request', STAFF, text='请补记录')
        self.change('save', APPLICANT, summary='已补充说明')
        self.change('submit', APPLICANT)
        with self.assertRaises(ValueError):
            self.call('update', lead=key, version=1, reason='旧页面')
        self.assertEqual(self.call()['items'][0]['revision'], 1)
        self.call('update', lead=key, version=1, revision=2, reason='复核新材料')
        self.assertEqual(self.call()['items'][0]['revision'], 2)
        self.change('stop', STAFF, text='中心决定停止跟进')
        self.assertFalse(self.call()['write'])
        with self.assertRaises(PermissionError):
            self.call('create', revision=2)

    def test_credit_requires_current_explicit_grant_and_rechecks_withdrawal(self):
        self.assertFalse(self.call()['credit'])
        for wrong in (
            {'uid': 'b'}, {'category': 'education'}, {'rev': 2}, {'state': 'withdrawn'},
            {'state': 'requested'}, {'responded': None}, {'until': 1},
        ):
            row = dict(pid=self.pid, uid='a', rev=1, category='credit', state='granted',
                       responded=int(time.time()), until=int(time.time()) + 99)
            row.update(wrong)
            with self.db:
                self.db.execute('DELETE FROM permits')
                self.db.execute('INSERT INTO permits VALUES(:pid,:uid,:rev,:category,:state,:responded,:until)', row)
            self.assertFalse(self.call()['credit'])
            with self.assertRaises(PermissionError):
                self.call('credit')
        with self.db:
            self.db.execute('UPDATE permits SET until=?', (int(time.time())+600,))
        self.assertEqual(self.call('credit'), {'credit': True})
        self.assertTrue(self.call()['credit'])
        self.change('update', STAFF, expertId=EXPERT['id'])
        self.assertNotIn('credit', self.call('list', EXPERT))
        with self.assertRaises(PermissionError):
            self.call('credit', EXPERT)
        with self.db:
            self.db.execute("UPDATE permits SET state='withdrawn'")
        with self.assertRaises(PermissionError):
            self.call('credit')

    def test_sources_dates_and_rejection_of_sensitive_content(self):
        for invalid in (
            dict(source='短信验证码'), dict(finding='请转发个人信用报告'),
            dict(source='https://example.invalid/'), dict(finding='13800000000'),
            dict(url='https://example.invalid'), dict(file='x.pdf'), dict(bytes='SGVsbG8='),
            dict(topic='credit'), dict(channel='untrusted'), dict(verdict='failed'),
            dict(verdict='support', source='无备注'), dict(verdict='conflict', finding='编号不同'),
            dict(closed=True), dict(due='2026-02-30'), dict(due=''), dict(followup=''),
            dict(revision=True), dict(question='x'*221), dict(question='a\u202eb')
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.call('create', **invalid)
        self.assertFalse(self.call()['items'])
        for channel in leads.CHANNELS:
            if channel in leads.TEAM_SOURCES:
                self.call('create', channel=channel, topic='team')
            else:
                self.call('create', channel=channel, topic='technology', source='CN 123456 A',
                          verdict='support', finding='技术公开文本只支持路线可行')
        self.assertEqual(len(self.call()['items']), len(leads.CHANNELS))

    def test_namesakes_and_social_connections_are_not_ratings(self):
        values = dict(source='论文第二页', finding='存在同名研究者', topic='team', channel='orcid',
                      verdict='support', attribution='same', checks=['org','work'])
        for invalid in (
            dict(channel='linkedin'), dict(channel='linkedin', topic='technology'),
            dict(channel='linkedin', verdict='conflict'), dict(attribution='other'),
            dict(attribution='unresolved', verdict='conflict'), dict(checks=['org','org']),
            dict(checks=['subject','period']), dict(checks=['name','work']),
            dict(checks='org'), dict(source=''),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.call('create', **{**values, **invalid})
        social = self.call('create', channel='linkedin', finding='仅见公开联系')['items'][0]
        self.assertEqual(social['verdict'], 'pending')
        self.assertEqual(social['attribution'], 'unresolved')
        self.call('create', **values)
        self.call('create', **{**values, 'verdict':'pending', 'attribution':'other', 'checks':[]})
        self.assertFalse(self.project('get')['grade'])
        self.assertEqual(self.project('get', APPLICANT), self.filed)
        self.assertEqual(len(self.call()['items']), 3)

    def test_project_isolation_and_withdrawal_cascade(self):
        lead = self.call('create')['saved']
        other = self.project('create', OTHER, FORM)
        self.project('submit', OTHER, dict(id=other['id'], version=other['version']))
        with self.assertRaises(PermissionError):
            self.call('history', id=other['id'], lead=lead)
        with self.assertRaises(PermissionError):
            self.call('update', id=other['id'], lead=lead, version=1, reason='错误项目')
        self.assertEqual(self.call(id=other['id'])['items'], [])
        with self.db:
            self.db.execute('DELETE FROM project_events WHERE projectId=?', (self.pid,))
            self.db.execute('DELETE FROM project_revisions WHERE projectId=?', (self.pid,))
            self.db.execute('DELETE FROM projects WHERE id=?', (self.pid,))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM project_leads').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
