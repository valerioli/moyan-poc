"""Run from portal with python -m unittest -v test_projects."""
import json
import sqlite3
import unittest

import projects as p


def synthetic_form(**fields):
    """A valid, fictional registration shared by isolated workflow tests."""
    company = bool(fields.get("org"))
    reg = dict(channel="模拟渠道推荐", filledDate="2026-12-01", noCompany=not company,
               contact="模拟联系人甲", phone="099-5550123", track="I",
               scene="试验线模拟回水验证", division="研发组制样，测试组复核",
               patent="尚无授权专利", goal="核对两批性能数据",
               funding="自筹模拟经费三万元", attachments="模拟申报说明", author="模拟填报人甲",
               confirmed=True)
    if company:
        reg.update(creditCode="TEST00000000000001", founded="2021-05-06",
                   address="模拟园区甲单元", registered="十万元", paid="0", legal="模拟负责人甲", insured="0")
    result = dict(title="模拟样膜", summary="取得两批模拟试验结果", maturity="小试",
                  need="复测样品", registration=reg)
    result.update(fields)
    return result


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


form = synthetic_form(**form)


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

    def test_single_confirmation_still_validates_saved_snapshot(self):
        item = synthetic_form(org="模拟主体甲")
        item["registration"]["confirmed"] = False
        draft = self.call(a, "create", **item)
        self.call(a, "submit", draft, 400, confirmSaved="true")
        self.call(b, "submit", draft, 404, confirmSaved=True)
        saved = self.call(a, "save", draft, title="已保存的测试项目")
        self.call(a, "submit", draft, 409, confirmSaved=True)
        submitted = self.call(a, "submit", saved, confirmSaved=True, title="替换")
        self.assertEqual(submitted["title"],"已保存的测试项目")
        self.assertIs(submitted["registration"]["confirmed"],True)
        item["registration"]["phone"] = ""
        incomplete = self.call(a, "create", **item)
        self.call(a, "submit", incomplete, 400, confirmSaved=True, **synthetic_form())
        self.assertEqual(self.call(a, "get", incomplete)["status"],"draft")

    def test_registration_all_24_fields_and_confirmation_checked_at_submit(self):
        complete = synthetic_form(org="模拟主体甲")
        fields = [("top", key) for key in ("title", "org", "summary", "maturity", "need")]
        fields += [("reg", key) for key in complete["registration"] if key not in ("confirmed", "noCompany")]
        self.assertEqual(len(fields), 24)
        for scope, key in fields + [("reg", "confirmed")]:
            with self.subTest(key=key):
                payload = synthetic_form(org="模拟主体甲")
                section = payload if scope == "top" else payload["registration"]
                section[key] = False if key == "confirmed" else ""
                draft = self.call(a, "create", **payload)
                # Supplying a replacement form only in submit must not bypass the saved version.
                self.call(a, "submit", draft, 400, **complete)
                self.assertEqual(self.call(a, "get", draft)["status"], "draft")
        self.assertFalse(self.call(s, "list")["projects"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM project_revisions").fetchone()[0], 0)
        filed = self.call(a, "submit", self.call(a, "create", **complete))
        self.assertEqual(filed["team"], [])
        self.assertEqual(filed["registration"]["insured"], "0")

    def test_company_exemption_partial_merges_and_optional_people(self):
        x = self.call(a, "create", **synthetic_form(org="模拟主体乙"))
        x = self.call(a, "save", x, registration={"noCompany": True})
        self.assertEqual(x["org"], "")
        self.assertTrue(all(x["registration"][k] == "" for k in p.COMPANY_KEYS))
        self.assertEqual(x["registration"]["track"], "I")
        x = self.call(a, "save", x, org="不应保留", registration={"address": "不得保留"})
        self.assertEqual((x["registration"]["address"], x["org"]), ("", ""))
        x = self.call(a, "save", x, registration={"noCompany": False})
        self.call(a, "submit", x, 400)
        x = self.call(a, "save", x, registration={"noCompany": True, "track": "II"},
                      team=[{"name": "模拟成员乙"}])
        self.call(a, "submit", x, 400)
        x = self.call(a, "save", x, team=[], registration={"phone": "+86 (010) 5550 0123 转 42"})
        self.assertEqual(self.call(a, "submit", x)["registration"]["track"], "II")

    def test_registration_format_types_and_placeholder_values(self):
        for patch in (None, [], {"confirmed": 1}, {"noCompany": "true"}, {"confirmed": "yes"},
                      {"insured": 0}, {"creditCode": "A"*19}):
            self.call(a, "create", expect=400, registration=patch)
        for patch in ({"filledDate": "2026-02-29"}, {"founded": "20211209"}, {"creditCode": "0000"},
                      {"founded": "2026-12-02"}, {"author": "000"}, {"funding": "000"},
                      {"creditCode": "test00000000000001"}, {"insured": "-1"}, {"insured": "1.0"},
                      {"track": "1"}, {"phone": "123"}, {"phone": "00000000000"}, {"phone": "110-abc"},
                      {"channel": "\u200b"}, {"funding": " N/A "}, {"patent": "暂无"},
                      {"contact": "XXX"}, {"author": "——"}, {"goal": "待填写"}):
            with self.subTest(patch=patch):
                data = synthetic_form(org="模拟主体丙")
                data["registration"].update(patch)
                self.call(a, "submit", self.call(a, "create", **data), 400)
        for phone in ("+86 130 0000 0000", "130-0000-0000", "010-55500123", "0571-55500123-88",
                      "+86 21 5550 0123", "86550123", "（021）55500123转12", "400-000-0000"):
            self.assertTrue(p._valid_phone(phone), phone)

    def test_registration_redacted_for_both_experts_and_return_snapshots(self):
        x = self.filed()
        y = self.call(s, "get", x)
        self.assertEqual(y["registration"], x["registration"])
        y = self.call(s, "update", y, expertId=e["id"], coExpertId=f["id"])
        y = self.call(s, "request", y, text="请补充资金计划")
        x = self.call(a, "save", self.call(a, "get", y), registration={"funding": "第二版模拟经费", "confirmed": False})
        self.call(a, "submit", x, 400)
        self.assertEqual(self.call(s, "get", x)["registration"], y["registration"])
        x = self.call(a, "save", x, registration={"confirmed": True})
        x = self.call(a, "submit", x)
        versions = self.call(s, "revisions", x)["revisions"]
        self.assertEqual([v["registration"]["funding"] for v in versions], ["第二版模拟经费", "自筹模拟经费三万元"])
        for who in (e, f):
            for output in (self.call(who, "get", x), self.call(who, "list"), self.call(who, "revisions", x)):
                text = json.dumps(output, ensure_ascii=False)
                for marker in ("registration", "模拟联系人甲", "模拟填报人甲", "099-5550123", "模拟经费"):
                    self.assertNotIn(marker, text)

    def test_legacy_registration_readable_without_implicit_consent(self):
        x = self.filed()
        legacy = json.loads(self.db.execute("SELECT form FROM projects WHERE id=?", (x["id"],)).fetchone()[0])
        del legacy["registration"]
        raw = json.dumps(legacy)
        self.db.execute("UPDATE projects SET form=?,submitted=? WHERE id=?", (raw,raw,x["id"]))
        self.db.execute("UPDATE project_revisions SET form=? WHERE projectId=?", (raw,x["id"]))
        y = self.call(s, "get", x)
        self.assertEqual(y["registration"], {})
        for actor in (a, s):
            self.assertEqual(self.call(actor, "get", x)["registration"], {})
            self.assertEqual(self.call(actor, "list")["projects"][0]["registration"], {})
            self.assertEqual(self.call(actor, "revisions", x)["revisions"][0]["registration"], {})
        self.call(s, "request", y, text="补齐登记表")
        returned = self.call(a, "get", x)
        self.call(a, "submit", returned, 400)
        updated = self.call(a, "save", returned, registration=synthetic_form()["registration"])
        self.assertEqual(self.call(a, "submit", updated)["revision"], 2)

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