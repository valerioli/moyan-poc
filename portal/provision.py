"""One-time local provisioning, invoked only by 'python -B provision.py --create'.

The new account directory contains *usable plaintext login details*. Keep it
and all backups private. Nothing here starts a server or sends a network request.
A pre-existing destination is never merged with, repaired, or overwritten.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import closing
from datetime import datetime, timedelta, timezone
import html
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time

import identity
import server

ROOT = Path(__file__).resolve().parent.parent / ".private"
ORIGIN = "http://127.0.0.1:18579"
CST = timezone(timedelta(hours=8))
LABELS = {"applicant": "申报团队", "staff": "中心经办", "tech": "技术专家", "invest": "投资专家"}
START = {
    "applicant": "打开低压纳滤膜项目，按退补要求修改并重新提交。",
    "staff": "查看五阶段看板，受理耐折阻隔膜，或查看两份交付报告。",
    "tech": "复核抗污染超滤膜，核对清洗后的通量恢复率。",
    "invest": "复核电解槽隔膜，区分试用意向与实际采购。",
}


def member(name, role, bio, education, awards="尚未提供奖项材料"):
    return dict(name=name, role=role, bio=bio, education=education, awards=awards)


# Fictional organisations, people and measurements. No real submissions or links.
WATER = "澜栈水处理技术有限公司（模拟）"
W_LEAD = member("梁澄", "负责人 / 工艺放大", "负责两套 300 L 循环试验台搭建与运行。统筹进水采样、通量记录及客户试用。",
                "环境工程硕士，研究方向为膜分离", "团队内部工艺改善提案入选（自述）")
W_PROCESS = member("俞晨", "膜片制备", "负责界面聚合与涂布湿度控制。跟进三批膜片的厚度偏差与留样追踪。",
                   "高分子材料学士，参与复合膜中试")
W_CLIENT = member("岑以秋", "应用验证", "与试用方约定盲测取样，整理反洗用水与药剂成本。", "给排水科学与工程学士")

# stage, ownership, assignments and dates are applied through the normal project workflow.
CASES = [
    dict(title="冲洗水回用低压纳滤膜", org=WATER, field="分离膜 · 工业回用水", stage=1,
         maturity="TRL 4 · 台架验证",
         summary="在 0.45 MPa、25 ℃ 下测试 2 g/L 硫酸镁水样。第二批的通量记录为 23 L/(㎡·h)，截留率 96.2%。三批进水电导率尚未统一记录。",
         need="借用小试错流装置，统一跨膜压差和温度后重复取样。", marketPlan="首轮目标为清洗线末级漂洗水回用。按吨水耗电和产水电导率对照现用工艺。",
         team=[W_LEAD, W_PROCESS, W_CLIENT], days=2,
         node="待团队补交对照记录", next="补齐三批的进水电导率和采样时间，注明温度补偿方式。",
         request="第二批缺少进水电导率，三批原始表均未标明采样时间。请在同一温度基准下补充原始记录并说明异常点，再提交第 2 版。"),
    dict(title="果汁澄清抗污染超滤膜", org=WATER, field="分离膜 · 食品澄清", stage=1,
         maturity="TRL 4 · 实验室膜组件",
         summary="亲水涂层中空纤维用于澄清浓缩果汁。25 ℃、0.12 MPa 下清水初始通量为 120 L/(㎡·h)，首次清洗后为 108 L/(㎡·h)，第二次为 96 L/(㎡·h)。",
         need="校核十次循环的清洗恢复和涂层迁移风险。", marketPlan="拟与小型果汁厂比较滤芯替换周期。尚无食品接触材料合规结论。",
         team=[W_LEAD, W_PROCESS, W_CLIENT], days=1, expert="tech",
         node="清洗循环复核", next="按初始清水通量计算恢复率，补做 10 次循环并记录清洗废液。",
         note="第二次清洗后相对初始值恢复至 80%。先审查清洗衰减，不能凭一次恢复率推定寿命。"),
    dict(title="柔性包装耐折阻隔膜", org="折光包装材料课题组（模拟）", field="功能膜 · 包装", stage=1,
         maturity="TRL 3 · 小样验证",
         summary="复合阻隔层经 50 次折曲后，23 ℃、50% RH 条件下透氧量由 0.70 升至 1.18 cm³/(㎡·d)。拟复核折痕区微裂纹。",
         need="安排透氧仪与折曲夹具，对照三种基膜厚度。", marketPlan="以干燥剂包装为首个应用，收集折边与热封后的失效样片。",
         team=[member("凌立冬", "复合工艺负责人", "负责双层复合张力窗口和废边回收。", "包装工程学士"),
               member("于彤", "检测工程师", "负责透氧仪校准和微裂纹截面观察。", "分析化学硕士")],
         days=0, node="中心初筛", next="确定是否分派包装阻隔领域专家，核对湿度条件。"),
    dict(title="碱性电解槽复合隔膜", org="栖电隔膜工作室（模拟）", field="新能源膜 · 电解制氢", stage=2,
         maturity="TRL 5 · 单槽试验",
         summary="100 cm² 单槽于 80 ℃ 连续运行 360 小时，面积电阻由 0.28 增至 0.31 Ω·cm²。尚未验证大幅宽隔膜的边缘缺陷率。",
         need="评估 600 mm 幅宽中试投入、涂层损耗和单槽到整堆的验证成本。", marketPlan="两家设备方同意评估样品，共拟试用 40 片。未签采购合同，单片试制成本估算 145 元。",
         team=[member("许维舟", "项目负责人", "设计单槽夹具并制定电阻测量流程。", "电化学工程博士"),
               member("施安", "商务与成本", "拆分涂覆、裁切、检验和废品成本，管理试用台账。", "工业工程学士")],
         days=-1, expert="invest", grade="B", review="单槽记录可支撑下一轮评估，放大良率与订单依据待查。",
         node="试用意向与投入测算", next="取得试用方验收条件，分列一次性设备投入与单片变动成本。",
         note="试用的 40 片属于送样计划，按 145 元计预计支出 5,800 元。不得列作签约收入。"),
    dict(title="光学贴合低残胶保护膜", org="青镜光材实验组（模拟）", field="光学膜 · 表面保护", stage=3,
         maturity="TRL 5 · 小卷试制",
         summary="PET 载体配合低迁移丙烯酸压敏胶。85 ℃ 老化 72 小时后，卷首、卷中、卷尾剥离力为 8.1、8.7、9.4 gf/25 mm。",
         need="排定 300 mm 精密涂布机，比较两档烘箱温度和线速度。", marketPlan="拟向贴合线送三卷样品，质量对照项包括残胶、颗粒数和易剥离程度。",
         team=[member("白欣桐", "配方负责人", "开发低迁移体系并记录聚合批次。", "材料化学硕士"),
               member("唐跃", "涂布工艺", "负责张力日志与老化留样，核对样卷方向。", "自动化学士")],
         days=4, grade="service", review="先验证连续涂布窗口和老化后易剥离性，本轮只安排验证。",
         node="排定精密涂布机时", next="签认对照方案，锁定两档温度组和样卷编号。"),
    dict(title="锂电隔膜水系陶瓷涂层", org="白砾涂层研发组（模拟）", field="新能源膜 · 电池隔膜", stage=4,
         maturity="TRL 6 · 连续中试",
         summary="600 mm 连续试涂 220 m。150 ℃ 保持 30 分钟后，纵向热收缩率三批分别为 1.8%、2.1%、1.9%，内部试验目标为不高于 2.0%。",
         need="复测第二批样片，追溯涂层面密度与烘箱温差。", marketPlan="结合样卷可用长度与每平方米涂覆成本，比较两家试用方的来料要求。",
         team=[member("孟屿", "工艺放大", "负责分散、涂布与测厚设备的联动试验。", "材料工程硕士"),
               member("奚晗", "质量复核", "负责裁样规则、厚度量具核查和偏差调查。", "测控技术学士")],
         days=3, expert="tech", grade="B", review="单批偏高，需保留原记录并独立抽样复核。",
         node="第二批热收缩复测", next="补做同方向三次复测，结合涂层厚度分布分析偏差。",
         note="第二批高于目标 0.1 个百分点，勿用三批均值代替逐批判定。"),
    dict(title="印染漂洗水回用平板膜", org=WATER, field="分离膜 · 印染回用", stage=5,
         maturity="TRL 6 · 现场旁路试验",
         summary="连续处理末道漂洗水 72 小时，三周期平均通量分别为 32、31、30 L/(㎡·h)。实测单方产水综合变动成本为 1.22 元。",
         need="核对技术及市场报告，确认扩大试运行的边界条件。", marketPlan="目标为日回用 30 立方米的漂洗线。现用水成本按 1.60 元/立方米比较，设备改造投入另计。",
         team=[W_LEAD, W_PROCESS, W_CLIENT], days=5, grade="B",
         review="旁路记录可供对照。暂不外推膜寿命和用户采购意愿。",
         node="双方验收转化会签", next="逐项核对报告适用边界，确认 30 天试用安排。",
         reports={
             "tech": ("技术验证报告", "目的与口径\n核验末道漂洗水的旁路处理稳定性。仅作本批 72 小时试验评价。\n\n"
                      "试验记录\n25 ℃、跨膜压差 0.12 MPa。每 24 小时为一周期，平均通量依次为 32、31、30 L/(㎡·h)。三周期等时均值 31 L/(㎡·h)。\n\n"
                      "结果与限制\n末周期较首周期下降 6.25%，低于本轮 10% 观察阈值。未覆盖水温骤变、清洗恢复和长期污染累积。扩大试用前另行确认取样频率与停机条件。"),
             "market": ("市场验证报告", "场景与假设\n面向单条末道漂洗线，按每日回用 30 立方米、每年运行 300 天估算。尚无采购合同。\n\n"
                        "经济性试算\n电力 0.42、药剂 0.32、耗材 0.48 元/立方米，共 1.22 元/立方米。对照 1.60 元/立方米，单位差额 0.38 元。按每年 9,000 立方米估算，年变动支出减少 3,420 元。\n\n"
                        "转化条件\n未计设备改造、维修、折旧和停产损失。先开展 30 天试用，确认水质波动与成本边界，暂不测算投资回收期。"),
         }),
]


def _call(db, token, path, data):
    status, result, cookie = server.call(db, "/api/" + path, data, token, "127.0.0.1", True)
    if status != 200:
        raise RuntimeError(f"独立账套初始化失败，操作 {path}，返回 {status}")
    return result, cookie


def _issue_owner(db, name, account=None, password=None):
    # Only independent local fixtures may use this. Never creates a staff account.
    stamp = int(time.time())
    owner = identity._create(db, "a:" + (account or "seed_" + secrets.token_hex(9)), name,
                             "applicant", password or secrets.token_urlsafe(32), stamp)
    return identity._issue(db, owner, None, stamp)[2]


def _accounts(db, setup):
    logins = {}
    tokens = {}
    for key, name in (("staff", "何谨"), ("applicant", "梁澄"), ("tech", "苏闻"),
                      ("invest", "许遥")):
        account = key + "_" + secrets.token_hex(4)
        password = secrets.token_urlsafe(18)
        credentials = dict(account=account, password=password)
        if key == "staff":
            _, token = _call(db, "", "setup", dict(key=setup, name=name, **credentials))
        elif key == "applicant":
            token = _issue_owner(db, name, account, password)
        else:
            invite, _ = _call(db, tokens["staff"], "invite",
                              dict(specialty="技术专家" if key == "tech" else "投资复核", name=name))
            _, token = _call(db, "", "accept", dict(invite=invite["code"], **credentials))
        actor = identity.user(db, token)
        if not actor or actor["role"] != (key if key in ("staff", "applicant") else "expert"):
            raise RuntimeError("账号创建失败")
        logins[key] = dict(name=actor["name"], **credentials)
        tokens[key] = token
    return logins, tokens


def _project(db, tokens, case, today):
    staff = tokens["staff"]
    temporary = case["org"] != WATER
    owner = _issue_owner(db, case["team"][0]["name"]) if temporary else tokens["applicant"]
    fields = {k: case[k] for k in ("title", "org", "field", "summary", "need", "marketPlan", "maturity", "team")}
    fields["title"] += "（模拟）"
    # Only the seeded water group represents a registered entity. The other
    # research teams take the normal pre-incorporation path, with no company data.
    lead = case["team"][0]["name"]
    fields["registration"] = dict(
        channel="模拟项目路演推荐", filledDate=today.isoformat(),
        noCompany=temporary, contact=lead, phone="099-5550100",
        track="I" if case["stage"] < 3 else "II", scene=case["marketPlan"],
        division="；".join(f"{m['name']}负责{m['role']}" for m in case["team"]),
        patent="尚无授权专利", goal=case["next"],
        funding=f"模拟团队自筹 {case['stage'] * 2} 万元，拟用于样品制备与第三方检测。",
        attachments=f"{case['title']}-项目申报书（模拟）.txt", author=lead, confirmed=True,
    )
    if not temporary:
        fields["registration"].update(
            creditCode="DEMO00000000000001", founded="2022-05-18",
            address="模拟市概念验证园一期 01 号", registered="100 万元", paid="40 万元",
            legal=lead, insured="3")
    item = _call(db, owner, "projects/create", fields)[0]["project"]
    pid = item["id"]

    def current(token):
        return _call(db, token, "projects/get", {"id": pid})[0]["project"]

    def act(token, op, **args):
        values = dict(id=pid, version=current(token)["version"], **args)
        return _call(db, token, "projects/" + op, values)[0]["project"]

    def upload(token, kind, name, text):
        doc = f"{name}（模拟）\n{fields['title']}\n{case['org']}\n\n{text}\n\n仅供隔离账号体验，人员、机构与数据均为虚构。"
        values = dict(id=pid, version=current(token)["version"], kind=kind,
                      name=f"{case['title']}-{name}（模拟）.txt",
                      bytes=base64.b64encode(doc.encode()).decode("ascii"),
                      pages=[dict(page=1, text=doc)])
        _call(db, token, "files/add", values)

    staff_name = identity.user(db, staff)["name"]
    members = "\n".join(f"{m['name']} · {m['role']}\n{m['bio']}\n{m['education']}。{m['awards']}。"
                        for m in case["team"])
    upload(owner, "bp", "项目申报书", f"{case['field']}　{case['maturity']}\n\n技术与样品\n"
           f"{case['summary']}\n\n验证需求\n{case['need']}\n\n应用场景\n{case['marketPlan']}\n\n团队\n{members}")
    act(owner, "submit", text="随附本轮申报书，申请中心核对验证条件。")
    if case["stage"] > 1:
        act(staff, "review", grade=case["grade"], text="模拟初筛。"+case["review"])
    transitions = {2: "受理材料，评估技术和市场验证条件。", 3: "明确验证范围，编制试验方案。",
                   4: "确认试验安排并跟进双报告。", 5: "双报告已附卷，进入验收。"}
    for stage in range(2, case["stage"] + 1):
        if stage == 5:
            for kind, (name, text) in case["reports"].items():
                upload(staff, kind, name, text)
            act(staff, "update", tech="done", market="done")
        act(staff, "advance", text=transitions[stage])
        if stage == 4:
            act(staff, "update", tech="working", market="working")
    if "note" in case:
        act(staff, "note", text=case["note"])
    details = {k: case[k] for k in ("node", "next")}
    if "expert" in case:
        details["expertId"] = identity.user(db, tokens[case["expert"]])["id"]
    act(staff, "update", **details, manager=staff_name,
        due=(today + timedelta(days=case["days"])).isoformat())
    if "request" in case:
        act(staff, "request", text=case["request"])
    if temporary:
        uid = identity.user(db, owner)["id"]
        db.execute("UPDATE auth_users SET enabled=0 WHERE id=?", (uid,))
        if identity.user(db, owner):
            raise RuntimeError("模拟机构未停用")


def _private_page(logins):
    lines = []
    for key in LABELS:
        details = logins[key]
        lines.append(f'<details><summary>{LABELS[key]}　{html.escape(details["name"])}</summary>'
                     f'<p>{START[key]}</p><p>账号 <code>{html.escape(details["account"])}</code></p>'
                     f'<p>密码 <code>{html.escape(details["password"])}</code></p></details>')
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>中心体验账号 · 本机私密</title>
<style>
body{margin:5vh auto;padding:0 24px;max-width:690px;font:16px/1.65 system-ui,sans-serif;color:#17292d}
h1{font-size:27px}a{color:#075d71}details{padding:16px 0;border-top:1px solid #cadada}
summary{cursor:pointer;font-size:18px;font-weight:600}code{user-select:all;overflow-wrap:anywhere;
background:#edf6f6;padding:4px;font-size:16px}strong{color:#8c3213}p{margin:.6em 0}
</style></head><body><h1>中心体验账号</h1>
<p><strong>含真实可用密码，限本机保管。</strong>仅向每人单独交付本人账号，勿转发整页。项目、人员和测量数据均为模拟。</p>
<p>先启动体验中心，再<a rel="noopener noreferrer" target="_blank" href="http://127.0.0.1:18579/#experience">打开本机登录页</a>。同一浏览器中的标签页会共享登录状态。并行体验请使用不同的浏览器配置文件，或先退出再登录其他账号。</p>
""" + "".join(lines) + "</body></html>"


def _write(path, body):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())


def provision(destination=ROOT):
    """Publish an all-or-nothing new directory. No credentials returned."""
    if sys.version_info < (3, 13):
        raise RuntimeError("需要 Python 3.13 或更新版本以保护本机目录")
    destination = Path(destination)
    if os.path.lexists(destination):
        return False
    if not destination.parent.is_dir():
        raise RuntimeError("目标父目录不存在")
    # Python 3.13 makes mkdir(0700) private to this account and Administrators on Windows.
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".local-enroll-") as temp:
        stage = Path(temp) / "private"
        stage.mkdir(mode=0o700)
        setup = server.init(stage / "data", [ORIGIN])
        if not setup:
            raise RuntimeError("请使用独立的空目录")
        with closing(server.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            logins, tokens = _accounts(db, setup)
            today = datetime.now(CST).date()
            for case in CASES:
                _project(db, tokens, case, today)
            for token in tokens.values():
                _call(db, token, "auth/logout", {})
            for key, expected in (("auth_sessions", 0), ("invites", 0), ("projects", len(CASES))):
                if db.execute("SELECT COUNT(*) FROM " + key).fetchone()[0] != expected:
                    raise RuntimeError("初始记录检查失败")
            if db.execute("SELECT COUNT(*) FROM auth_users WHERE enabled=1").fetchone()[0] != 4:
                raise RuntimeError("账号数量检查失败")
        _write(stage / "accounts.json", json.dumps(logins, ensure_ascii=False, indent=2) + "\n")
        _write(stage / "accounts.html", _private_page(logins))
        if os.path.lexists(destination):
            return False
        stage.rename(destination)
    return True


def main():
    parser = argparse.ArgumentParser(description="一次性创建独立体验账套，已有目录将保留")
    parser.add_argument("--create", action="store_true", required=True, help="明确同意在本机创建四个独立账号")
    parser.parse_args()
    try:
        created = provision()
    except Exception:
        parser.exit(1, "未完成创建。请检查 Python 版本、目录权限与服务模块。未输出账号或口令。\n")
    print("体验账套已生成，请仅在本机打开“.private”下的账号页面。" if created else
          "体验目录已存在，未覆盖或修改任何文件。")


if __name__ == "__main__":
    main()
