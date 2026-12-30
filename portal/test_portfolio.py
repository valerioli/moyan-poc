"""Run under Python using python -B -m unittest -v test_portfolio, no external services."""
import json
import sqlite3
import unittest
from test_projects import synthetic_form

import portfolio
import projects


OWNER = {"id": "owner-1", "role": "applicant", "name": "甲"}
OTHER = {"id": "owner-2", "role": "applicant", "name": "乙"}
STAFF = {"id": "staff-1", "role": "staff", "name": "中心经办人"}
EXPERT = {"id": "expert-1", "role": "expert", "name": "技术评审"}
PRIVATE = {"title": "模拟内部全名", "org": "模拟保密单位", "field": "秘密领域",
           "summary": "不公开工艺", "team": [{"name": "保密成员", "role": "主研", "bio": "秘密履历"}]}
PRIVATE = synthetic_form(**PRIVATE)
PUBLIC = {"consent": True, "title": "功能膜", "field": "新材料", "summary": "面向水处理",
          "titleEn": "Functional membrane", "fieldEn": "Materials",
          "team": [{"name": "周工", "role": "技术", "nameEn": "Zhou",
                    "roleEn": "Development", "bio": "不可见", "education": "私人学历"}]}


class PortfolioTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys = ON")
        projects.init(self.db)
        portfolio.init(self.db)
        portfolio.init(self.db)
        self.draft = self.call(OWNER, "create", PRIVATE, api=projects)["project"]
        self.pid = self.draft["id"]

    def call(self, actor, op, data=None, expected=200, api=portfolio):
        self.db.execute("BEGIN IMMEDIATE")
        status, body = api.handle(self.db, api.BASE + op, data if data is not None else {}, actor)
        self.db.commit() if status < 400 else self.db.rollback()
        self.assertEqual(expected, status, (op, body))
        if status >= 400:
            self.assertEqual(list(body), ["error"])
        return body

    def complete(self,pid):
        self.db.execute("UPDATE projects SET stage=5,status='completed' WHERE id=?",(pid,))

    def test_gate(self):
        self.call(OWNER, 'submit', dict(id=self.pid,version=self.draft['version']),api=projects)
        self.action('propose',expected=409)
        self.db.execute("UPDATE projects SET stage=5,status='active'")
        self.action('propose',expected=409)
        self.complete(self.pid)
        draft=self.action('propose')
        self.db.execute("UPDATE projects SET status='stopped'")
        self.action('publish',STAFF,409,version=draft['version'])
        self.assertFalse(self.listing())

    def submit(self):
        self.call(OWNER, "submit", {"id": self.pid, "version": self.draft["version"]}, api=projects)

        self.complete(self.pid)

    def action(self, op, actor=OWNER, expected=200, **data):
        d = {**(PUBLIC if op == "propose" else {}), "id": self.pid, **data}
        return self.call(actor, op, d, expected).get("item")

    def listing(self, actor=None):
        return self.call(actor, "list")["items"]

    def test_denies_unsubmitted_unsigned_and_unrelated(self):
        self.assertIsNone(self.action("get"))
        self.action("propose", expected=409)
        self.action("get", STAFF, 404)
        self.submit()
        for flag in [False, 1, "true", None, []]:
            self.action("propose", consent=flag, expected=400)
        for who, expected in [(OTHER, 404), (EXPERT, 403), (None, 401)]:
            for op in ("get", "propose", "publish", "withdraw"):
                self.action(op, who, expected)
        self.action("propose", STAFF, 403)
        self.action("publish", OWNER, 403)
        self.assertIsNone(self.action("get", STAFF))
        self.assertEqual(self.listing(), [])

    def test_only_display_fields_reach_public_list(self):
        self.submit()
        draft = self.action("propose", org="保密机构", reviewer="评审记录", state="live",
                            files=["原件.pdf"], notes="内部意见", ownerId=OTHER["id"])
        self.assertEqual(draft["state"], "pending")
        self.assertEqual(self.action("get", STAFF), draft)
        self.assertFalse(self.listing())
        self.assertFalse(self.listing(EXPERT))
        self.assertFalse(self.listing(OWNER))
        self.action("get", OTHER, 404)
        for invalid in (True, None, 0, 2, "1"):
            self.action("publish", STAFF, 409, version=invalid)
        live = self.action("publish", STAFF, version=draft["version"], title="未经授权的改写")
        self.assertEqual(live["state"], "live")
        self.assertEqual(len(self.listing()), 1)
        row = self.listing()[0]
        self.assertEqual(row["id"], draft["id"])
        self.assertNotEqual(row["id"], self.pid)
        self.assertEqual(set(row), set(portfolio.FIELDS) | {"team", "id"})
        self.assertEqual(set(row["team"][0]), set(portfolio.PERSON))
        self.assertEqual(row["title"], PUBLIC["title"])
        self.assertEqual(row["titleEn"], PUBLIC["titleEn"])
        self.assertEqual(row["summaryEn"], "")
        self.assertEqual(row["team"][0]["roleEn"], "Development")
        text = json.dumps(row, ensure_ascii=False)
        for forbidden in [self.pid, OWNER["id"], PRIVATE["title"], "私人学历", "不可见",
                          "秘密", "保密", "评审", "原件", "内部", "未经授权"]:
            self.assertNotIn(forbidden, text)
        self.action("get", STAFF, 404, id=row["id"])
        self.action("publish", STAFF, 409, version=live["version"])
        self.action("withdraw", EXPERT, 403)
        self.action("withdraw", OTHER, 404)
        self.assertEqual(len(self.listing()), 1)

    def test_stale_approval_rejected_and_either_party_can_withdraw(self):
        self.submit()
        first = self.action("propose")
        second = self.action("propose", title="修订稿", team=[])
        self.action("publish", STAFF, 409, version=first["version"])
        self.assertFalse(self.listing())
        self.action("publish", STAFF, version=second["version"])
        self.assertEqual(self.listing()[0]["team"], [])
        third = self.action("propose", title="第三稿")
        self.assertFalse(self.listing())
        self.assertNotEqual(third["id"], second["id"])
        self.action("propose", expected=409, version=second["version"])
        withdrawn = self.action("withdraw", version=0)
        self.assertEqual(withdrawn["state"], "withdrawn")
        self.assertEqual(self.action("withdraw"), withdrawn)
        self.action("publish", STAFF, 409, version=third["version"])
        fourth = self.action("propose", title="第四稿")
        self.action("publish", STAFF, version=fourth["version"])
        self.assertEqual(self.listing()[0]["title"], "第四稿")
        self.action("withdraw", STAFF)
        self.assertFalse(self.listing())
        audit = self.db.execute("SELECT * FROM portfolio_history ORDER BY version").fetchall()
        self.assertEqual([row["version"] for row in audit], list(range(1, 9)))
        self.assertEqual(sum(x["consent"] for x in audit), 4)
        self.assertEqual(audit[-1]["sha256"], audit[-2]["sha256"])
        self.assertEqual(audit[-2]["sha256"], audit[-3]["sha256"])

    def test_one_owner_can_revoke_only_their_own_live_snapshot(self):
        self.submit()
        first = self.action("propose")
        first_live = self.action("publish", STAFF, version=first["version"])
        draft = self.call(OTHER, "create", PRIVATE, api=projects)["project"]
        other_id = draft["id"]
        self.call(OTHER, "submit", {"id": other_id, "version": draft["version"]}, api=projects)
        self.complete(other_id)
        second = self.action("propose", OTHER, id=other_id, title="另一个项目")
        second_live = self.action("publish", STAFF, id=other_id, version=second["version"])
        self.assertNotEqual(first_live["id"], second_live["id"])
        self.assertEqual(len(self.listing()), 2)
        self.action("withdraw", OWNER, 404, id=other_id)
        self.action("withdraw", OWNER, version=first["version"])
        self.assertEqual([x["id"] for x in self.listing()], [second_live["id"]])
        self.assertEqual(self.action("get")["state"], "withdrawn")
        self.action("publish", STAFF, 409, version=first_live["version"])
        self.action("withdraw", STAFF, id=other_id)
        self.assertEqual(self.listing(), [])

    def test_validation_and_limits(self):
        self.submit()
        for key, limit in portfolio.FIELDS.items():
            self.action("propose", expected=400, **{key: "甲" * (limit + 1)})
        for key, limit in portfolio.PERSON.items():
            self.action("propose", expected=400, team=[{"name": "张工", "role": "技术", key: "甲" * (limit + 1)}])
        for bad in [None, 3, False, "", "13800000000", "<script>", "内部编号 " + self.pid,
                    "simulated@example.test", "https://example.test", "测试\u202e", "模\u0000拟"]:
            self.action("propose", expected=400, summary=bad)
        for bad in [[{}], [False], "格式错误", None, PUBLIC["team"] * 51]:
            self.action("propose", expected=400, team=bad)
        self.assertIsNone(self.action("get"))
        draft = self.call(OWNER, "propose", {"id": self.pid, "consent": True, "title": "甲", "summary": "乙"})["item"]
        self.assertEqual(draft["field"], "")
        self.assertEqual(draft["team"], [])
        self.assertNotIn("org", draft)
        self.assertFalse(self.listing())


if __name__ == "__main__":
    unittest.main()
