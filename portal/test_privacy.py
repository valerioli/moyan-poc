"""Trial privacy tests. No external accounts, SMS, secrets or production database."""
import base64
from contextlib import closing
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
from test_projects import synthetic_form
from unittest.mock import patch

import identity
import portfolio
import privacy
import projects
import server


class TrialPrivacy(unittest.TestCase):
    now = 1_800_000_000

    def setUp(self):
        self.enterContext(patch.object(os, "environ", {}))
        self.enterContext(patch.object(identity.time, "time", return_value=self.now))
        self.enterContext(patch.object(identity.http.client, "HTTPSConnection",
                                       side_effect=AssertionError("No network in trial tests")))
        self.enterContext(patch.multiple(server, ORIGINS=set(), DB=None, SETUP=None, CIPHER=None,
                                        EXPERIENCE=False))
        scratch = Path(tempfile.gettempdir())
        home = self.enterContext(tempfile.TemporaryDirectory(dir=scratch, prefix="mem-test-privacy-"))
        server.init(home, ["http://127.0.0.1:18579"])
        self.db = self.enterContext(closing(server.connect()))
        self.db.execute("BEGIN IMMEDIATE")
        privacy.init(self.db)
        privacy.init(self.db)
        self.a, self.ta = self.make_user("甲")
        self.b, self.tb = self.make_user("乙")
        self.staff, self.ts = self.make_user("职员", "staff", False)
        self.demo, self.td = self.make_user("样例", "applicant", False)

    def make_user(self, name, role="applicant", phone=True, login=None):
        uid = secrets.token_hex(16)
        login = login or ("p:" + secrets.token_hex(32) if phone else "a:" + uid[:8])
        self.db.execute("""INSERT INTO auth_users(id,name,role,login,salt,verifier,created)
                        VALUES(?,?,?,?,?,?,?)""", (uid, name, role, login, b"salt", b"fake", self.now))
        actor = dict(id=uid, role=role, name=name)
        token = identity._issue(self.db, actor, "", self.now)[2]
        return actor, token

    def guard(self, route, data, token=None, remote=False):
        return privacy.guard(self.db, "/api/auth/" + route, data, token, remote, self.now)

    def login_for(self, who):
        return self.db.execute("SELECT login FROM auth_users WHERE id=?", (who["id"],)).fetchone()[0]

    def seed(self, who):
        uid = who["id"]
        privacy.record(self.db, who, True, self.now)
        self.db.execute("INSERT INTO auth_profiles VALUES(?,?,?,?)", (uid, who["name"], "测试组", "项目经理"))
        self.db.execute("INSERT INTO auth_codes VALUES(?,?,?,?,?,?)",
                        (self.login_for(who), "login", b"nonce", b"unusable", self.now + 300, 2))
        args = {"title": "模拟试验" + who["name"], "summary": "合成膜材料记录",
                "team": [{"name": who["name"], "role": "经办"}]}
        args = synthetic_form(**args)
        code, created = projects.handle(self.db, "/api/projects/create", args, who)
        self.assertEqual(code, 200)
        p = created["project"]
        pid = p["id"]
        fileargs = dict(id=pid, version=p["version"], name="申报说明.txt",
                        bytes=base64.b64encode(b"unit-test-string").decode(),
                        pages=[dict(page=1, text="模拟")])
        server.fileop(self.db, who, "add", fileargs)
        code, _ = projects.handle(self.db, "/api/projects/submit", {"id": pid, "version": p["version"]}, who)
        self.assertEqual(code, 200)
        server.fileop(self.db, self.staff, "add", dict(fileargs, kind="tech", name="技术报告.txt",
                      version=projects.info(self.db, pid, self.staff)["version"]))
        server.permits(self.db, self.staff, "request", dict(id=pid, category="education",
                                                          why="仅供独立隔离测试"))
        for actor in (who, self.staff):
            self.db.execute("INSERT INTO mem VALUES(?,?,?,?)", (actor["id"], pid, "rev1", b"test"))
        self.db.execute("UPDATE projects SET stage=5,status='completed' WHERE id=?",(pid,))
        code, draft = portfolio.handle(self.db, "/api/portfolio/propose", dict(args, id=pid, consent=True), who)
        self.assertEqual(code, 200)
        status, _ = portfolio.handle(self.db, "/api/portfolio/publish",
                                     dict(id=pid, version=draft["item"]["version"]), self.staff)
        self.assertEqual(status, 200)
        return pid

    def test_trial_activation_accepts_six_digits_only_in_experience_mode(self):
        def call(action, body, token=""):
            return server.call(self.db, "/api/" + action, body, token, "127.0.0.1", True)
        code = call("invite", dict(name="测试", specialty="技术专家"), self.ts)[1]["code"]
        data = dict(invite=code, account="reviewer", password="8" * 6)
        with self.assertRaises(server.Denied):
            call("accept", dict(data, experience=True))
        with patch.object(server, "EXPERIENCE", True):
            with self.assertRaises(server.Denied):
                call("accept", dict(data, password="8" * 5))
            status, res, token = call("accept", data)
            self.assertEqual(status, 200)
            self.assertEqual(res["user"]["role"], "expert")
            self.assertTrue(token)
            with self.assertRaises(server.Denied):
                call("accept", data)
        self.assertTrue(identity._valid_name_password("Normal", data["password"]))
        self.assertFalse(identity._valid_name_password("Normal", "9" * 10))

    def test_only_owner_can_simulate(self):
        pid=self.seed(self.a)
        self.db.execute("UPDATE projects SET stage=2,status='active' WHERE id=?",(pid,))
        args=dict(id=pid,grant=True,version=projects.info(self.db,pid,self.a)['version'])
        path='/api/projects/simulate'
        def act(tok):return server.call(self.db,path,args,tok,'127.0.0.1',True)
        with self.assertRaises(server.Denied):act(self.ta)
        with patch.object(server,'EXPERIENCE',True):
            for token in (self.ts,self.tb):
                with self.assertRaises(server.Denied):act(token)
            self.assertTrue(act(self.ta)[1]['simulated'])
            self.assertTrue(server.demo_flag(self.db,pid,projects.info(self.db,pid,self.staff),self.staff))
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM permits WHERE pid=?",(pid,)).fetchone()[0],1)
            args['grant']=False
            self.assertFalse(act(self.ta)[1]['simulated'])

    def test_chsi_explicit_scope(self):
        pid=self.seed(self.a)
        self.db.execute("UPDATE projects SET stage=2,status='active' WHERE id=?",(pid,))
        self.db.execute("UPDATE permits SET state='declined' WHERE pid=?",(pid,))
        def call(user, op, **args):
            return server.permits(self.db,user,op,dict(id=pid,**args))
        call(self.staff,'request',category='education',method='chsi',why='核对本人申报的学历')
        ticket=call(self.a,'list')['items'][0]['ticket']
        grant=dict(ticket=ticket,own=True,person=self.a['name'])
        deny=self.assertRaises
        with deny(server.Denied):call(self.staff,'lookup',ticket=ticket)
        with deny(server.Denied):call(self.a,'grant',**grant)
        call(self.a,'grant',method='chsi',**grant)
        with deny(server.Denied):call(self.a,'lookup',ticket=ticket)
        record=dict(ticket=ticket,method='chsi',manual=True)
        with deny(server.Denied):call(self.staff,'confirm',result='seen',**record)
        call(self.staff,'confirm',result='unverified',**record)
        self.assertEqual(call(self.a,'list')['items'][0]['state'],'unverified')
        self.assertEqual(call(self.staff,'lookup',ticket=ticket),
                         {'url':'https://www.chsi.com.cn/xlcx/lscx/query.do'})
        with deny(server.Denied):call(self.staff,'confirm',result='seen',**dict(record,manual=False))
        call(self.staff,'confirm',result='seen',**record)
        with deny(server.Denied):call(self.staff,'lookup',ticket=ticket)
        call(self.a,'withdraw',ticket=ticket)
        with deny(server.Denied):call(self.staff,'lookup',ticket=ticket)
        call(self.staff,'request',category='education',method='chsi',why='核对本人申报的学历')
        other=call(self.a,'list')['items'][0]['ticket']
        call(self.a,'grant',method='chsi',**dict(grant,ticket=other))
        self.db.execute("UPDATE permits SET until=1 WHERE ticket=?",(other,))
        with deny(server.Denied):call(self.staff,'lookup',ticket=other)

    def test_proof_access_and_scope(self):
        pid=self.seed(self.a)
        self.db.execute("UPDATE projects SET stage=2,status='active' WHERE id=?",(pid,))
        args=dict(id=pid,category='criminal',why='测试申请人自愿出示证明')
        with self.assertRaises(server.Denied):
            server.permits(self.db,self.staff,'request',args)
        server.permits(self.db,self.staff,'request',dict(args,basis=True))
        row=next(r for r in server.permits(self.db,self.a,'list',args)['items'] if r['category']=='criminal')
        request=dict(id=pid,ticket=row['ticket'],person=self.a['name'],own=True)
        with self.assertRaises(server.Denied):server.permits(self.db,self.b,'grant',request)
        server.permits(self.db,self.a,'grant',request)
        server.permits(self.db,self.staff,'confirm',dict(request,manual=True,result='seen'))
        server.permits(self.db,self.a,'withdraw',request)
        with self.assertRaises(server.Denied):server.permits(self.db,self.staff,'confirm',dict(request,manual=True,result='seen'))
        self.assertTrue(server.file_visible(dict(role='expert',name='A · 技术专家'),'tech'))
        self.assertFalse(server.file_visible(dict(role='expert',name='A · 技术专家'),'market'))
        self.assertFalse(server.file_visible(dict(role='expert',name='B · 投资复核'),'tech'))

    def test_current_policy_on_both_routes(self):
        for route in ("send", "phone"):
            for remote in (False,True):
                for consent in (None, True, "trial-2026-12-v0", "trial-2026-12-v1", privacy.VERSION+" "):
                    self.assertEqual(self.guard(route, dict(consent=consent, transfer=True), remote=remote)[0], 403)
                data = dict(consent=privacy.VERSION)
                self.assertIsNone(self.guard(route, data, remote=remote))
                self.assertEqual(len(data), 1)
        self.assertIsNone(self.guard("me", {}))
        self.assertFalse(self.db.execute("SELECT 1 FROM trial_consent").fetchone())

    def test_region_and_latest_login_time_only(self):
        privacy.record(self.db, self.a, True, self.now)
        privacy.record(self.db, self.a, True, self.now + 50)
        privacy.record(self.db, self.a, False, self.now + 70)
        rows = [dict(r) for r in self.db.execute("SELECT * FROM trial_consent ORDER BY first_at")]
        self.assertEqual(rows, [
            dict(uid=self.a["id"], version=privacy.VERSION, region="remote", transfer=0,
                 first_at=self.now, last_at=self.now + 50),
            dict(uid=self.a["id"], version=privacy.VERSION, region="local", transfer=0,
                 first_at=self.now + 70, last_at=self.now + 70),
        ])
        self.assertNotIn(self.login_for(self.a), str(rows))
        with self.assertRaises(ValueError):
            privacy.record(self.db, self.demo, False, self.now)

    def test_denied_missing_session_role_or_confirm(self):
        for token, status in [(None, 401), (self.ts, 403), (self.td, 403)]:
            self.assertEqual(self.guard("withdraw", {"confirm": True}, token)[0], status)
        for data in ({}, {"confirm":1}, {"confirm":"true"}, {"confirm":True, "id":self.b["id"]},
                     {"confirm": True, "_actor": self.b["id"]}):
            self.assertEqual(self.guard("withdraw", data, self.ta)[0], 400)
        self.assertEqual(identity.user(self.db, self.ta), self.a)

    def test_withdraw_removes_children_and_other_sessions_preserving_others(self):
        mine, other = self.seed(self.a), self.seed(self.b)
        extra = identity._issue(self.db, self.a, None, self.now)[2]
        login = self.login_for(self.a)
        owner_id = self.a["id"]
        projects.handle(self.db, "/api/projects/create", {"title":"草稿"}, self.a)
        self.db.execute("INSERT INTO auth_events VALUES(?,?)", (b"anti-abuse", self.now))
        self.assertEqual(self.guard("withdraw", {"confirm": True}, self.ta), (200, {"ok":True}, ""))
        for token in (self.ta, extra):
            self.assertIsNone(identity.user(self.db, token))
        self.assertEqual(identity.user(self.db, self.tb), self.b)
        self.assertEqual(identity.user(self.db, self.ts), self.staff)
        for table, column in (("files", "pid"), ("permits", "pid"), ("mem", "pid"), ("audit", "pid"),
                              ("portfolio", "pid"), ("portfolio_history", "pid"),
                              ("project_events", "projectId"), ("project_revisions", "projectId")):
            rows = self.db.execute(f"SELECT DISTINCT {column} FROM {table}").fetchall()
            self.assertEqual([r[0] for r in rows], [other], table)
        for table, column in (("auth_sessions", "uid"), ("auth_users", "id"), ("auth_profiles", "uid"),
                              ("trial_consent", "uid"), ("projects", "ownerId")):
            self.assertIsNone(self.db.execute(f"SELECT 1 FROM {table} WHERE {column}=?",
                                              (owner_id,)).fetchone(), table)
        self.assertEqual(self.db.execute("SELECT count(*) FROM auth_codes").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM auth_events").fetchone()[0], 1)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertFalse(projects.access(self.db, mine, self.staff))
        self.assertEqual(self.guard("phone", {}, remote=True)[0], 403)
        replacement, _ = self.make_user("新账号", login=login)
        self.assertNotEqual(owner_id, replacement["id"])
        self.assertFalse(projects.access(self.db, mine, replacement))

    def test_atomic_failure_rolls_back_all_tables(self):
        mine = self.seed(self.a)
        self.db.execute("""CREATE TRIGGER test_block BEFORE DELETE ON auth_users
                         BEGIN SELECT RAISE(ABORT,'test rollback'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.guard("withdraw", {"confirm":True}, self.ta)
        self.assertEqual(identity.user(self.db, self.ta), self.a)
        self.assertTrue(projects.access(self.db, mine, self.staff))
        self.assertEqual(self.db.execute("SELECT count(*) FROM files").fetchone()[0], 2)
        self.assertTrue(self.db.execute("SELECT 1 FROM portfolio").fetchone())
        self.assertTrue(self.db.execute("SELECT 1 FROM trial_consent").fetchone())

    def test_thirty_day_boundary_only_for_enrolled_mobile_accounts(self):
        mine, other = self.seed(self.a), self.seed(self.b)
        legacy, _ = self.make_user("未登记手机用户")
        privacy.record(self.db, self.b, False, self.now + 10)
        cutoff = self.now + 30 * 86400
        self.assertEqual(privacy.expire(self.db, cutoff - 1), 0)
        self.assertEqual(privacy.expire(self.db, cutoff), 1)
        self.assertFalse(projects.access(self.db, mine, self.staff))
        self.assertTrue(projects.access(self.db, other, self.staff))
        self.assertEqual(privacy.expire(self.db, cutoff + 9), 0)
        self.assertEqual(privacy.expire(self.db, cutoff + 10), 1)
        self.assertEqual(privacy.expire(self.db, cutoff + 11), 0)
        self.assertEqual({r[0] for r in self.db.execute("SELECT id FROM auth_users")},
                         {legacy["id"], self.demo["id"], self.staff["id"]})
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())


if __name__ == "__main__":
    unittest.main()
