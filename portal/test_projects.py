"""Run from portal with python -m unittest -v test_projects."""
import json
import sqlite3
import unittest

import projects as p


def actor(key, role):
    return {"id": key, "name": key + "姓名", "role": role}


a = actor("甲", "applicant")
b = actor("乙", "applicant")
s = actor("中心", "staff")
z = actor("复核员", "staff")
e = actor("专家一", "expert")
f = actor("专家二", "expert")
bad = actor("失效", "expert")
form = {"title": "离子交换膜", "summary": "验证导电率", "marketPlan": "储能", "maturity": "小试",
        "team": [{"name": "程工", "role": "技术负责人", "education": "材料学", "awards": "原创奖"}]}


class Projects(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        p.init(self.db)
        p.init(self.db)
        self.db.execute("CREATE TABLE auth_users(id TEXT PRIMARY KEY, name TEXT, role TEXT, enabled INT)")
        for u in (a, b, s, z, e, f, bad):
            self.db.execute("INSERT INTO auth_users VALUES (?,?,?,?)",
                            (u["id"], u["name"], u["role"], int(u != bad)))

    def call(self, actor, op, item=None, expect=200, **data):
        if item is not None:
            data.update(id=item["id"], version=item["version"])
        self.db.execute("BEGIN IMMEDIATE")
        code, out = p.handle(self.db, p.BASE + op, data, actor)
        if code == 200:
            self.db.commit()
        else:
            self.db.rollback()
            self.assertIn("error", out)
        self.assertEqual(code, expect, (op, out))
        return out.get("project", out)

    def filed(self):
        return self.call(a, "submit", self.call(a, "create", **form))

    def test_empty_drafts_scoped_and_immutable_once_sent(self):
        self.call(None, "list", expect=401)
        self.call(s, "create", expect=403)
        x = self.call(a, "create", stage=5, status="active", grade="A", ownerId="乙")
        self.assertEqual((x["ownerId"], x["stage"], x["revision"]), ("甲", 1, 0))
        self.call(a, "submit", x, 400)
        self.assertEqual(self.call(s, "list")["projects"], [])
        for other in (s, b, e):
            self.call(other, "get", x, 404)
            self.assertIsNone(p.info(self.db, x["id"], other))
        x = self.call(a, "save", x, **form)
        self.assertTrue(p.access(self.db, x["id"], a, True))
        x = self.call(a, "submit", x)
        self.assertEqual(x["org"], "")
        self.assertEqual(x["team"][0]["awards"], "原创奖")
        self.assertEqual(self.call(s, "list")["projects"][0]["id"], x["id"])
        self.call(a, "save", x, 409, title="冒改")
        self.call(a, "submit", x, 409)
        self.call(a, "advance", x, 403)
        self.call(a, "review", x, 403, grade="A", text="不允许")
        self.assertFalse(p.access(self.db, x["id"], a, True))
        self.assertFalse(p.access(self.db, x["id"], b))
        self.assertEqual(self.call(b, "list")["projects"], [])
        for op in ("get", "save", "message", "revisions"):
            self.call(b, op, x, 404)

    def test_returns_and_two_distinct_clocks(self):
        x = self.filed()
        y = self.call(s, "get", x)
        y = self.call(s, "note", y, text="内部绝密")
        y = self.call(s, "review", y, grade="A", text="内部理由")
        self.assertEqual(self.call(a, "get", x), x)
        self.assertNotIn("内部", json.dumps(self.call(a, "list"), ensure_ascii=False))
        y = self.call(s, "request", y, text="需要环境温度")
        self.assertEqual(y["grade"], "")
        self.call(a, "message", x, 409, text="旧版本")
        x = self.call(a, "get", x)
        self.assertEqual(x["request"], "需要环境温度")
        for k in ("review", "reviewer", "grade", "expertId"):
            self.assertNotIn(k, x)
        x = self.call(a, "save", x, summary="退补私稿 25°C")
        self.assertEqual(self.call(s, "get", y), y)
        self.assertNotIn("私稿", json.dumps(self.call(s, "list"), ensure_ascii=False))
        self.call(s, "review", y, 409, grade="A", text="不能提前复核")
        x = self.call(a, "submit", x, text="已补充温度")
        self.assertEqual(x["revision"], 2)
        self.assertEqual(x["request"], "")
        y = self.call(s, "get", x)
        self.assertIn("25°C", y["summary"])
        self.call(s, "advance", y, 409)
        y = self.call(s, "request", y, text="还需湿度")
        x = self.call(a, "save", self.call(a, "get", y), summary="湿度 45%")
        x = self.call(a, "submit", x)
        versions = self.call(s, "revisions", x)["revisions"]
        self.assertEqual([v["summary"] for v in versions], ["湿度 45%", "退补私稿 25°C", "验证导电率"])
        self.assertNotIn("内部", json.dumps(x, ensure_ascii=False))

    def test_parallel_advisory(self):
        y=self.call(s,'get',self.filed())
        self.call(s,'update',y,400,expertId=e['id'],coExpertId=e['id'])
        self.call(s,'update',y,expertId=e['id'],coExpertId=f['id'])
        y=self.call(f,'get',y)
        self.assertTrue(y['advisory'])
        self.call(f,'review',y,403,grade='A',text='should not decide')
        self.call(f,'note',y,text='co-review')
        self.call(e,'review',self.call(e,'get',y),grade='B',text='private grade')
        self.assertNotIn('private grade',json.dumps(self.call(f,'get',y)))
        self.assertNotIn('co-review',json.dumps(self.call(e,'get',y)))
        self.assertNotIn('coExpertId',self.call(a,'get',y))
        self.call(s,'update',self.call(s,'get',y),coExpertId='')
        self.call(f,'get',y,404)

    def test_expert_grant_reassignment_revoke(self):
        x = self.filed()
        y = self.call(s, "get", x)
        self.assertCountEqual([u["id"] for u in self.call(s, "list")["experts"]], ["专家一", "专家二"])
        self.assertNotIn("experts", self.call(e, "list"))
        for spoof in (bad, a, s):
            self.call(s, "update", y, 400, expertId=spoof["id"])
        self.call(e, "get", x, 404)
        y = self.call(s, "update", y, expertId=e["id"])
        self.assertEqual(x, self.call(a, "get", x))
        y = self.call(s, "note", y, text="中心私批")
        er = self.call(e, "get", x)
        self.assertNotIn("中心私批", json.dumps(er, ensure_ascii=False))
        self.assertTrue(p.access(self.db, x["id"], e))
        self.assertFalse(p.access(self.db, x["id"], e, True))
        er = self.call(e, "note", er, text="专家私批")
        self.call(e, "advance", er, 403)
        self.call(e, "message", er, 403, text="冒名答复")
        er = self.call(e, "review", er, grade="B", text="工艺需验证")
        y = self.call(s, "get", y)
        self.assertEqual(y["grade"], "B")
        self.assertEqual(y["reviewer"], e["name"])
        y = self.call(s, "update", y, expertId=f["id"])
        self.assertFalse(p.access(self.db, x["id"], e))
        self.call(e, "review", er, 404, grade="A", text="旧委派")
        er2 = self.call(f, "get", y)
        self.assertNotIn("私批", json.dumps(er2, ensure_ascii=False))
        self.call(s, "update", y, expertId="")
        self.call(f, "get", y, 404)
        self.assertEqual(x, self.call(a, "get", x))

    def test_five_stages_double_reports_and_conflicting_staff(self):
        x = self.filed()
        y = self.call(s, "get", x)
        self.call(s, "advance", y, 409)
        y = self.call(s, "review", y, grade="service", text="做技术验证，暂不投资")
        y = self.call(s, "update", y, due="2027-01-01", node="设备确认", next="安排确认", manager="陈工")
        old = self.call(z, "get", y)
        y = self.call(s, "advance", y, node="成膜小试", due="2027-01-31")
        self.call(z, "advance", old, 409)
        self.assertEqual((y["stage"], y["next"], y["manager"]), (2, "", "陈工"))
        y = self.call(s, "advance", y)
        self.assertEqual((y["stage"], y["due"], y["node"]), (3, "", ""))
        y = self.call(s, "advance", y, node="中试")
        y = self.call(s, "update", y, tech="done", market="working")
        self.call(s, "advance", y, 409)
        y = self.call(s, "update", y, market="done")
        y = self.call(s, "advance", y)
        self.assertEqual(y["stage"], 5)
        y = self.call(s, "advance", y)
        self.assertFalse(p.access(self.db, x["id"], s, True))
        x = self.call(a, "get", x)
        self.assertEqual(x["status"], "completed")
        self.assertEqual([event["stage"] for event in x["events"] if event["kind"] == "advance"], [2,3,4,5,5])
        self.assertNotIn("暂不投资", json.dumps(x, ensure_ascii=False))
        self.call(s, "update", y, 409, market="pending")
        self.call(s, "advance", y, 409)

    def test_validations_message_and_stop(self):
        for badform in ({"team": ["1"]}, {"team":[{}]*51}, {"title":"a"*161}, {"title":"\udc01"}):
            self.call(a, "create", expect=400, **badform)
        x = self.filed()
        y = self.call(s, "get", x)
        for badmeta in ({"market":"yes"}, {"due":"2026-02-30"}, {"tech":{}}, {"due":"20261229"}):
            self.call(s, "update", y, 400, **badmeta)
        self.call(s, "review", y, 400, grade="自动", text="不可")
        self.call(s, "stop", y, 400, text="  ")
        x = self.call(a, "message", x, text="何时小试？")
        y = self.call(s, "get", y)
        self.assertEqual(y["events"][-1]["text"], "何时小试？")
        y = self.call(s, "message", y, text="周三")
        self.assertEqual(self.call(a, "get", x)["events"][-1]["text"], "周三")
        y = self.call(s, "stop", y, text="样品遭污染，暂停本轮验证")
        self.assertEqual(self.call(a, "get", x)["status"], "stopped")
        self.call(s, "request", y, 409, text="不应补交")


if __name__ == "__main__":
    unittest.main()