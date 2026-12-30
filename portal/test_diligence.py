"""Synthetic project statements only."""
import json
import unittest

import diligence
import markets


GOOD = [
    "技术负责人牵头完成3批中试，产线通过验收。",
    "第三方检测报告编号T12345，在25℃和0.6MPa下复测3批膜，截留率98%，对照组为90%。",
    "中试产线已完成3批试制，良率95%。",
    "发明专利已授权CN112233445B，权利人为本公司。",
    "客户已完成验收并已复购。",
    "年需求100万平方米，单价10元/平方米，可达客户20家，单户年采购2万平方米，份额5%，年产能10万平方米。",
    "含税成交价10元/平方米，单位成本6元/平方米，含人工。",
]


def run(lines, name="bp.pdf"):
    pages = [dict(text=v, id="test", name=name, page=i + 1) for i, v in enumerate(lines)]
    return diligence.evaluate(pages, markets.estimate("nf", pages))


class Evidence(unittest.TestCase):
    def test_complete(self):
        r = run(GOOD)
        self.assertEqual((r["coverage"], r["grade"]), (8, None))
        self.assertEqual(sum(d["weight"] for d in r["dimensions"]), 100)
        self.assertIsNone(r["score"])
        self.assertTrue(all(d["claim"]=="自述待验" for d in r["dimensions"]))
        for d in r["dimensions"]:
            self.assertIn(d["quote"], GOOD[d["page"] - 1])
            self.assertEqual(d["id"], "test")
            self.assertTrue(0 < d["points"] <= d["weight"])
            self.assertTrue(d["action"])
        json.dumps(r, allow_nan=False)

    def test_unavailable_and_numbers(self):
        for text in ["", "团队8人，2025年。总投资500万元，市场机会广阔。", "预计2028年完成中试3批。",
                     "尚未完成测试，目标截留率98%。无专利。没有订单。", "个人征信信用等级AAA。"]:
            r = run([text])
            self.assertEqual((r["score"], r["coverage"], r["grade"]), (None, 0, None))
            self.assertTrue(all(d["points"] is None for d in r["dimensions"]))

    def test_negative_overrides_positive(self):
        r = run(GOOD + ["客户取消订单。第三方复测失败。专利已失效。"])
        self.assertIsNone(r["grade"])
        for i in (2, 4, 5):
            self.assertEqual(r["dimensions"][i]["page"], 8)
            self.assertEqual(r["dimensions"][i]["points"], 0)
        self.assertTrue(r["blocked"])

    def test_no_unit_confusion(self):
        r = run(["报价2元/片，成本5元/平方米。"])
        self.assertEqual(r["dimensions"][7]["points"], 2)
        r = run(["单价2元/平方米，成本5元/平方米。"])
        self.assertEqual(r["dimensions"][7]["points"], 0)
        self.assertIn("成本", r["dimensions"][7]["risk"])

    def test_no_sampling_credit(self):
        r = run(["模拟核验，客户已复购，专利已授权CN112233445B。", "情景参数，年需求100万平方米。"])
        self.assertIsNone(r["score"])
        r = run(GOOD, "项目BP（模拟）.pdf")
        self.assertIsNone(r["grade"])
        self.assertIn("模拟", r["conclusion"])

    def test_market_needs_evidence(self):
        fake = dict(tam=1e9, sam=1e8, som=1e7, basis="未证实情景", steps=[])
        self.assertIsNone(diligence.evaluate([], fake)["dimensions"][6]["points"])
        self.assertIsNone(run(["全球市场年需求50亿平方米。"])["dimensions"][6]["points"])
        r = run(["国内年需求100万平方米。单价10元/平方米。"])
        self.assertEqual(r["dimensions"][6]["points"], 3)
        self.assertIn("未计分", r["dimensions"][6]["reason"])

    def test_partial_and_monotone(self):
        a = run(["截留率98%。"])
        b = run([GOOD[1]])
        self.assertIsNone(a["grade"])
        self.assertLess(a["dimensions"][1]["points"], b["dimensions"][1]["points"])
        self.assertIsNone(a["dimensions"][2]["points"])
        self.assertEqual(b["coverage"], run([GOOD[1]] * 3)["coverage"])
        self.assertIsNone(run(GOOD[:5])["grade"])

    def test_targets_and_negation(self):
        for text in ("目标截留率99%", "尚无授权专利", "第三方测试尚未通过", "客户未取消订单", "未发生客户退货"):
            self.assertIsNone(run([text])["score"])
        self.assertEqual(run(["预计市场份额5%，客户已复购。"])["dimensions"][5]["points"], 14)

    def test_bands(self):
        for r in [run([]), run(GOOD), run(["客户已试用。"]), run(["客户已退货。"])]:
            for d in r["dimensions"]:
                self.assertEqual(len(d["bands"]), 5)
                self.assertTrue(all(d["bands"]))
                level = d["level"]
                self.assertEqual(d["points"], None if level is None else (d["weight"] * level + 2)//4)

    def test_english(self):
        r = run(["The CTO led and completed 3 pilot batches for membranes.",
                 "An independent lab tested 3 batches at 25 °C and measured flux of 50 LMH vs 42 LMH.",
                 "The pilot line completed 3 batches with a yield of 96%.",
                 "Granted patent US12345678 assigned to the company.",
                 "Two customers placed repeat orders.",
                 "Annual demand of 2 million m², reachable annual demand of 10,000 m².",
                 "Transaction price USD 15/m², unit cost USD 10/m² including labor."])
        self.assertEqual([d["level"] for d in r["dimensions"]], [4,4,4,4,4,4,3,4])
        self.assertEqual(run(["A customer cancelled the purchase order."])["dimensions"][5]["level"], 0)
        self.assertIsNone(run(["We plan to sign contracts next year."])["score"])

    def test_experience_pmf(self):
        for line in ("CTO with 12 years of experience in membrane R&D", "技术负责人拥有12年膜研发经验"):
            self.assertEqual(run([line])["dimensions"][0]["level"], 1)
        for level, line in enumerate(["Customer returned the shipment", "Interviewed 3 customers", "Signed two LOIs",
                                      "Customers signed purchase contracts", "Customers reordered"]):
            self.assertEqual(run([line])["dimensions"][5]["level"], level, line)

    def test_not_personal_credit(self):
        self.assertIsNone(run(["个人信用等级AA，法人征信良好，税收400万元。"])["score"])
        self.assertNotIn("13800138000", str(run(["第三方复测截留率98%，电话13800138000。"])))


if __name__ == "__main__":
    unittest.main()
