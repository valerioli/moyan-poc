"""Only synthetic evidence and independently constructed arithmetic checks."""
import unittest
import rubric as r


def votes(track="I", values=(8,8,8)):
    return [{"role":role,"scores":{key:score for key,_,_ in r.TRACKS[track]}}
            for role,score in zip(r.ROLES,values)]


def project(track="I", trl=3):
    return {"registration":{"track":track,"confirmed":True},"maturity":"当前TRL"+str(trl)}


def pages(text):
    return [{"id":"x","page":3,"name":"synthetic.txt","text":text}]


class Panel(unittest.TestCase):
    def test_floor_round_and_aggregation(self):
        rows=votes(values=(9,9,9))
        for row in rows:row["scores"]["feasibility"]=6.5
        self.assertEqual((r.aggregate("I",rows)["score"],r.aggregate("I",rows)["grade"]),(82.5,"B"))
        rows=votes("II",(10,10,10))
        for row in rows:row["scores"]["customers"]=6
        self.assertEqual(r.aggregate("II",rows)["grade"],"B")
        rows=votes(values=(7,7,7))
        rows[1]["scores"]["market"]=7.5
        self.assertEqual(r.aggregate("I",rows)["roles"][1]["score"],71.3)
        self.assertEqual(r.aggregate("I",rows)["score"],70.4333)

    def test_spread_and_incomplete(self):
        self.assertFalse(r.aggregate("I",votes(values=(6.5,7,8.5)))["reviewRequired"])
        self.assertTrue(r.aggregate("I",votes(values=(6.5,7,9)))["reviewRequired"])
        self.assertEqual(r.aggregate("II",votes("II",(5,5,5)))["grade"],"C")
        for flag in ("recused","conflict"):
            rows=votes()
            rows[0][flag]=True
            self.assertIsNone(r.aggregate("I",rows)["score"])
        for incorrect in ("管理", "产业"):
            rows=votes()
            rows[0]["role"]=incorrect
            self.assertIsNone(r.aggregate("I",rows)["score"])
        rows=votes()
        rows[0]["reviewerId"]=rows[1]["reviewerId"]="one"
        self.assertIsNone(r.aggregate("I",rows)["score"])
        self.assertIsNone(r.aggregate("I",votes()[:2])["score"])
        for invalid in (-.5,10.5,7.25,True,None,float("nan")):
            self.assertIsNone(r.aggregate("I",votes(values=(invalid,7,7)))["score"])


class Evidence(unittest.TestCase):
    def test_absence_of_patent_is_not_a_protection_measure(self):
        for note in ("","尚无授权专利","没有专利","尚未申请专利"):
            q=project("II",5)
            q["registration"]["patent"]=note
            a=r.evaluate(q,pages("研发材料"))
            row=next(x for x in a["items"] if x["key"]=="compliance")
            self.assertIsNone(row["raw"],note)
            self.assertIsNone(row["points"],note)

    def test_no_simulated_gates_no_automatic_final(self):
        for track,n,k in (("I",5,5),("II",8,6)):
            out=r.evaluate(project(track,4),[],{"reviews":votes(track)})
            self.assertEqual((out["score"],out["grade"]),(None,"待补证"))
            self.assertEqual((len(out["gates"]),len(out["items"])),(n,k))
            self.assertEqual(out["estimate"]["coverage"],0)
            self.assertTrue(all(x["value"] is None for x in out["gates"]))
            self.assertFalse(out["confirmed"])
            self.assertEqual(sum(x["weight"] for x in out["items"]),100)
        self.assertEqual(r.evaluate({},[])["grade"],"待定轨")
        old=r.evaluate({"maturity":"TRL4"},[])
        self.assertEqual((old["track"],old["trackInferred"]),("II",True))

    def test_hard_stops_and_absence(self):
        for track,level in [("II",3),("I",1),("I",6)]:
            out=r.evaluate(project(track,level),pages("实测厚度为15μm。"),{"reviews":votes(track)})
            self.assertEqual((out["grade"],out["score"]),("C",None))
            self.assertTrue(all(x["points"] is None for x in out["items"]))
        p=project()
        out=r.evaluate(p,pages("本项目已获得市级财政资金资助。实测厚度为15μm。"))
        self.assertEqual(out["grade"],"C")
        self.assertIsNone(out["estimate"]["subtotal"])
        for vague in ("本项目拟申请市级资助。","本项目获得省级财政资金。","本项目已申请市级财政资助。"):
            self.assertIsNone(r.evaluate(p,pages(vague))["gates"][2]["value"])
        self.assertTrue(r.evaluate(p,pages("本项目未获市级财政资助。"))["gates"][2]["value"])

    def test_pure_procurement_is_not_equipment_research(self):
        out=r.evaluate(project(),pages("本项目仅采购设备。"))
        self.assertEqual(out["grade"],"不适用")
        self.assertFalse(out["estimate"]["coverage"])
        out=r.evaluate(project(),pages("本项目不是纯设备采购。自主研发检测仪器。"))
        self.assertNotEqual(out["grade"],"不适用")
        uncertain=r.evaluate(project(),pages("知识产权尚未明确。"))
        self.assertIsNone(uncertain["gates"][1]["value"])

    def test_target_comparison_and_missing_context(self):
        for sentence,found in [("实测结果达到预设目标。",True),("预计达到预设目标。",False),("目标通量为100 LMH。",False)]:
            out=r.evaluate(project(),pages(sentence))
            profile=out['items'][1]['profile']
            self.assertEqual(len(profile),5)
            self.assertEqual(bool(next(x['source'] for x in profile if x['label']=='目标接近')),found)

    def test_per_item_clues_are_cited(self):
        content=("自主研发复合材料。实测厚度为15μm。用于绝缘器件。"
                 "研发负责人跟进测试。申请第三方检测，验证厚度。")
        result=r.evaluate(project(),pages(content))
        self.assertEqual(result["estimate"]["coverage"],5)
        self.assertEqual(result["grade"],"待补证")
        for item in result["items"]:
            self.assertGreater(item["points"],0)
            self.assertEqual(item["evidence"][0]["page"],3)
            self.assertIn(item["evidence"][0]["quote"],content)
        partial=r.evaluate(project(),pages("目标通量为100 LMH。预计取得订单。拟签署诚信承诺。"))
        self.assertIsNone(partial["items"][1]["points"])
        self.assertIsNone(partial["items"][2]["points"])
        self.assertIsNone(partial["estimate"]["score"])

    def test_externally_contested_fact_cannot_pass(self):
        ext=dict(value=None,reason="需核对底档",evidence=[dict(id="case:test",name="外部材料",page=2,quote="需复核")])
        out=r.evaluate(project(),pages("知识产权权属清晰无争议。"),{"gates":{"ip":ext}})
        self.assertIsNone(out["gates"][1]["value"])
        self.assertEqual(out["gates"][1]["reason"],ext["reason"])
        self.assertTrue(any(x["id"]=="case:test" for x in out["gates"][1]["evidence"]))
        unverified={key:{"value":True,"evidence":[dict(id="x",page=3,quote="不存在")]} for key,_,_ in r.GATES}
        out=r.evaluate(project(),pages("未核验"),{"gates":unverified,"reviews":votes()})
        self.assertIsNone(out["score"])

    def test_verified_gates_require_three_real_roles(self):
        findings={key:dict(value=True,evidence=[dict(id="case:"+key,page=1,quote="合成核对记录"+key)])
                  for key,_,_ in r.GATES}
        for track in ("I","II"):
            p=project(track,4)
            out=r.evaluate(p,[],{"gates":findings})
            self.assertEqual((out["score"],out["grade"]),(None,"待补评"))
            out=r.evaluate(p,[],{"gates":findings,"reviews":votes(track)})
            self.assertEqual((out["score"],out["grade"]),(80,"A"))
            self.assertFalse(out["confirmed"])


if __name__=="__main__":
    unittest.main()
