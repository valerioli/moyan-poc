"""Synthetic stage evidence only, no client documents or network calls."""
import unittest
from stage_report import build


def book(text):
    return dict(id="sheet",page=2,name="synthetic.xlsx",text=text)


def report(text,page=1):
    return dict(id="doc",page=page,name="synthetic.docx",text=text)


class StageChecks(unittest.TestCase):
    def test_empty_or_application_only_and_wrong_project(self):
        for sources in ([],[report("本项目准备申报。相关市场目标 1 万元。")],
                        [report("阶段报告\n项目编号\nMN-2040-003\n项目名称\n另一单\n8.1 阶段结论\n意见甲")]):
            out=build({"title":"模拟甲"},sources)
            self.assertFalse(out["rows"])
            self.assertNotIn("意见甲",str(out))

    def test_cross_page_metrics_and_non_declaration(self):
        sources=[
            report("项目阶段报告\n项目名称\n模拟项目\n报告阶段\nM2\n2.1 技术进展\n已完成验证步骤\n"
                   "指标 | 单位 | 任务书目标 | 本阶段实测 | 测试方法／标准 | 是否达标\n厚度\nmm\n≤0.1"),
            report("0.12\n模拟方法\n是\n强度 | MPa | ≥3 | 未测 | 模拟方法 | 待定\n"
                   "8.1 阶段结论\n团队建议通过\n8.2 转化建议\n继续验证",page=2)]
        out=build({"title":"模拟项目"},sources)
        rows=[r for r in out["rows"] if r["kind"]=="metric"]
        self.assertEqual([(x["meetsTarget"],x["page"]) for x in rows],[(False,2),(None,2)])
        self.assertTrue(any("冲突" in x for x in out["risks"]))
        self.assertIn("未见独立",out["summary"])
        self.assertNotIn("团队建议通过",out["summary"])

    def test_scientific_notation_and_qualifiers(self):
        doc=report("指标|单位|任务书目标|本阶段实测|测试方法／标准|是否达标\n"
                   "透过量|单位|≤1×10^-4|9×10^-5|方法一|是\n"
                   "强度|单位|≥12|15（待签字）|方法二|待复核\n"
                   "收率|%|≥95%|0.96|方法三|待定")
        rows=build({},[doc])["rows"]
        self.assertEqual([row["meetsTarget"] for row in rows],[True,None,None])

    def test_workbook_filters_and_status_boundaries(self):
        for days,color in ((0,"绿"),(14,"黄"),(15,"红")):
            lines=[
                f"A3 1 | B3 MN-2040-003 | C3 模拟甲 | E3 M1 | L3 {days} | O3 补检测依据 | P3 2040-01-01",
                "A4 2 | B4 MN-2040-999 | C4 模拟甲 | E4 无权内容 | L4 7 | P4 2040-01-02",
                "A5 3 | B5 2040-01-01 | C5 MN-2040-003 | D5 模拟甲 | E5 电话 | H5 等通知 | I5 交记录 | K5 2040-02-03 | L5 否",
                "A6 4 | B6 MN-2040-003 | C6 模拟甲 | D6 M1 | F6 2040-01-01 | G6 不通过 | H6 补证"]
            out=build({"id":"MN-2040-003","title":"模拟甲"},[book("\n".join(lines))])
            self.assertNotIn("无权内容",str(out))
            self.assertEqual(next(r["status"] for r in out["rows"] if r["kind"]=="schedule"),color)
            self.assertEqual(len(out["milestones"]),2)
            self.assertTrue(any("未闭环" in r for r in out["risks"]))
            self.assertIn("M1 不通过",out["summary"])

    def test_conflicting_codes_never_merge(self):
        sheet=book("A3 1 | B3 MN-2040-003 | C3 同名对象 | E3 M1 | L3 4 | P3 2040-04-02\n"
                   "A4 2 | B4 MN-2040-004 | C4 同名对象 | E4 M2 | L4 7 | P4 2040-04-02")
        out=build({"title":"同名对象"},[sheet])
        self.assertFalse(out["rows"])
        self.assertIn("多个台账编号",str(out["risks"]))

    def test_milestone_and_budget_conflict(self):
        doc=report("阶段报告\n里程碑|计划完成日|实际完成日|达成标准|是否达成|说明\n"
                   "M1|2040.01.01|2040.01.08|完成演示|否|延期\n"
                   "预算（万元）\n合计|10.0|8.0|1.0\n七、下一阶段计划\n"
                   "序号|任务|交付物|责任人|开始时间|完成时间\n1|复验|记录|模拟甲|2040.01.09|2040.01.11")
        out=build({},[doc])
        self.assertEqual([r["kind"] for r in out["milestones"]],["checkpoint","task"])
        self.assertIn("推迟 7 天",str(out["risks"]))
        self.assertIn("余额不一致",str(out["risks"]))


if __name__=="__main__":
    unittest.main()
