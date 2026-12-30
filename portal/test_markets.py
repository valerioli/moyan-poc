"""Synthetic annual market sizing, provenance, exclusion and stress tests."""
from __future__ import annotations

import json
import unittest

import markets


def estimate(text, domain="other"):
    return markets.estimate(domain, [{"text": text, "id": "demo-1", "name": "private.pdf", "page": 7}])


def amounts(result):
    return tuple(result[k] for k in ("tam", "sam", "som", "low", "high"))


class MarketSizing(unittest.TestCase):
    def test_pdf_text_with_repeated_ocr(self):
        text="市场年需求量 1000 万平方米，产品单价 5 元/平方米。可达客户 20 家，单客户年采购量 10 万平方米，预计可获份额 15%，本项目可交付年产能\n25 万平方米。"
        self.assertEqual(amounts(estimate(text+"\n"+text.replace(" ", "   ")))[:3],(50000000,10000000,1250000))
        self.assertIsNone(estimate(text+"\n市场年需求量 1200 万平方米。")["tam"])

    def test_two_pages_and_cap(self):
        pages = [
            dict(id="BP-001", name="private.pdf", page=1,
                 text="锂电隔膜。国内目标细分市场年需求量 1000 万平方米，产品单价 5 元/平方米。"),
            dict(id="BP-001", name="private.pdf", page=2,
                 text="可达客户 20 家，单客户年采购量 10 万平方米，预计可获份额 15%，本项目可交付年产能 25 万平方米。"),
        ]
        r = markets.estimate("battery", pages)
        self.assertEqual(amounts(r), (50_000_000, 10_000_000, 1_250_000, 1_000_000, 1_500_000))
        self.assertEqual(r["unit"], "元/年")
        self.assertEqual({(s["id"], s["page"]) for s in r["steps"] if "id" in s}, {("BP-001", 1), ("BP-001", 2)})
        self.assertNotIn("private.pdf", json.dumps(r))
        self.assertNotIn("未证实情景", r["basis"])
        self.assertTrue(any(s.get("url", "").startswith("https://www.miit.gov.cn/") for s in r["steps"]))

    def test_fullwidth_labels_and_table(self):
        r = estimate("市场年需求量（万平方米）１００，单 价（元/㎡）３，份额（%）５，可服务比例３０％", "electronics")
        self.assertEqual(amounts(r), (3_000_000, 900_000, 45_000, 36_000, 54_000))

    def test_customer_volume(self):
        r = estimate("潜在客户 200 家，单家年需求量 100 平方米，可达客户 20 家，单价 50 元/平方米，预计可得份额 10%", "uf")
        self.assertEqual(amounts(r), (1_000_000, 100_000, 10_000, 8_000, 12_000))

    def test_customer_spend(self):
        r = estimate("潜在客户100家，可达客户20家，单客户年采购额30万元，可获份额12%。", "hydrogen")
        self.assertEqual(amounts(r), (30_000_000, 6_000_000, 720_000, 576_000, 864_000))

    def test_reachable_only(self):
        r = estimate("可达客户5家，每家年采购2000片，预计拿下15%的市场份额", "acoustic")
        self.assertEqual(amounts(r), (None, 10_000, 1_500, 1_200, 1_800))

    def test_qualified_annual_amounts(self):
        r = estimate("TAM 2亿元/年，SAM 6,000万元/年，SOM 300万元/年。TOM 4亿元。")
        self.assertEqual(amounts(r), (200_000_000, 60_000_000, 3_000_000, 2_400_000, 3_600_000))
        self.assertIn("BP提及TOM", r["caveat"])
        self.assertEqual(amounts(estimate("TOM 400亿元/年。TAM 5亿元。")), (None,) * 5)

    def test_weight_normalization(self):
        r = estimate("国内年需求 20万吨，单价20元/千克，可达客户10家，单客户年用量 50吨，可获份额20%，交付上限80吨/年", "packaging")
        self.assertEqual(amounts(r)[:3], (4_000_000_000, 10_000_000, 1_600_000))
        r = estimate("国内年需求 10,000 千克，售价 2 万元/吨，可服务年需求 3 吨，份额 10%", "packaging")
        self.assertEqual(amounts(r)[:3], (200_000, 60_000, 6_000))

    def test_unpriced_units_capped_stress(self):
        r = estimate("国内年需求5000支，渠道覆盖率50%，预计渗透率90%，年产能2000支", "nf")
        self.assertEqual(r["unit"], "支/年")
        self.assertEqual(amounts(r), (5_000, 2_500, 2_000, 1_800, 2_000))

    def test_incompatible(self):
        r = estimate("年需求10万吨，单价6元/平方米，年产能10万平方米", "packaging")
        self.assertEqual((r["unit"], r["tam"], r["som"]), ("千克/年", 100_000_000, None))
        self.assertIn("单位不一致", r["caveat"])
        r = estimate("年需求10万支，单价2元/平方米，可达客户5家，单个客户年采购200平方米，份额5%")
        self.assertIsNone(r["sam"])
        self.assertIsNone(r["som"])

    def test_mixed_geo(self):
        r = estimate("全球年需求500万件，国内年需求300万件，售价1元/件")
        self.assertEqual(r["tam"], 3_000_000)
        for text in ("海外市场年需求300万支。单价10元/支", "全球锂电隔膜市场年需求10万平方米，单价10元/平方米。",
                     "竞品年需求55万片。年产能8万片。", "世界年需求1亿美元。"):
            self.assertIsNone(estimate(text, "battery")["tam"])

    def test_guard_bound_time_and_ranges(self):
        for text in ("年需求量100-200平方米", "年需求量100万平方米至200万平方米", "年需求量超过300万平方米",
                     "年需求量不低于2万吨", "年需求500吨/日", "年需求100万片/月", "年需求2000美元", "月需求110万元",
                     "国内需求5万件", "年需求-1000片", "年需求1万元/平方米", "年需求1,000,000,000,000万件"):
            with self.subTest(text=text):
                self.assertIsNone(estimate(text)["tam"])

    def test_conflicts(self):
        for text in ("年需求1万片，年需求2万片", "年需求2万件，年需求3万元"):
            self.assertIsNone(estimate(text)["tam"])
        for text in ("年需求10万片，可服务年需求20万片", "年需求10万片，渠道覆盖率130%",
                     "年需求10万片，可服务年需求4万片，渠道覆盖率10%",
                     "潜在客户10家，可达客户12家，单户年需求100片",
                     "年需求1000片，潜在客户5家，每户年采购10片"):
            with self.subTest(text=text):
                r = estimate(text)
                self.assertIsNone(r["sam"])
                self.assertIsNone(r["som"])
        for text in ("年需求2万件，份额150%", "年需求2万件，份额10%，份额15%", "年需求1000片，SOM 1001片/年"):
            self.assertIsNone(estimate(text)["som"])

    def test_zero(self):
        for text in ("年需求100万平方米，可达客户0家", "年需求100万平方米，份额0%", "年需求100万平方米，年产能0平方米"):
            self.assertEqual(amounts(estimate(text))[2:], (0, 0, 0))

    def test_assumptions_visible(self):
        r = estimate("市场年需求10万平方米，售价8元/平方米。", "gas")
        self.assertEqual(amounts(r), (800_000, 80_000, 4_000, 3_200, 4_800))
        for label in ("basis", "caveat"):
            self.assertIn("未证实", r[label])
        self.assertEqual(len([step for step in r["steps"] if "未证实" in step["source"]]), 2)

    def test_supply_proxies_need_scope(self):
        r = estimate("国内锂离子电池隔膜。产品单价1.8元/平方米。", "battery")
        self.assertEqual(r["tam"], 37_800_000_000)
        self.assertIn("未证实", r["basis"])
        for text in ("国内液流电池隔膜。产品单价1.8元/平方米。", "锂电隔膜，单价1.8元/平方米。", "国内锂电隔膜，单价1.8元/片"):
            self.assertIsNone(estimate(text, "battery")["tam"])
        r = estimate("国内智能手机单机用膜面积0.025平方米，单价5元/㎡", "electronics")
        self.assertEqual(r["tam"], 158_750_000)
        r = estimate("中国海淡反渗透，设计产水通量20 L/(㎡·h)，换膜周期5年，单价5元/平方米", "water")
        self.assertAlmostEqual(r["tam"], 4_521_406.25)
        self.assertIsNone(estimate("国内污水超滤，设计产水通量20 LMH，换膜周期5年", "water")["tam"])

    def test_scientific_percent_is_not_a_market_share(self):
        r = estimate("年需求100万平方米，售价10元/平方米。膜渗透率99%，预计市场份额8%，可服务比例10%。", "nf")
        self.assertEqual(amounts(r)[:3], (10_000_000, 1_000_000, 80_000))
        self.assertNotIn("99%", str(r["steps"]))

    def test_ocr_line_breaks(self):
        r = estimate("年需求量：\n200\n万平方米\n单价\n3元/平方米\n可达客户数\n100家\n单户年采购量\n2000平方米\n目标份额\n15％")
        self.assertEqual(amounts(r), (6_000_000, 600_000, 90_000, 72_000, 108_000))

    def test_no_inputs(self):
        for domain in ("nf", "uf", "hydrogen", "gas", "packaging", "water", "battery", "acoustic", "electronics", "other"):
            r = markets.estimate(domain, [])
            self.assertEqual(amounts(r), (None,) * 5)
            self.assertIn("TOM", r["caveatEn"])
            if domain != "other":
                self.assertTrue(any(s["url"].startswith("https://") for s in r["steps"] if s.get("url")))
            json.dumps(r, allow_nan=False)

    def test_provenance_contains_no_raw_text(self):
        pages = [None, {"text": None}, {"text": "王小明 13900000000。年需求10万片。账号 abc@sample.invalid",
                                       "id": "13900000000", "page": 2, "name": "do-not-include.pdf"}]
        payload = json.dumps(markets.estimate("other", pages), ensure_ascii=False)
        for secret in ("13900000000", "王小明", "abc@", "do-not-include"):
            self.assertNotIn(secret, payload)


if __name__ == "__main__":
    unittest.main()
