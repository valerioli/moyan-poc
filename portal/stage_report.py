"""Read-only evidence extraction from follow-up ledgers and stage reports.

The caller must pass the visible pages for a single project. A workbook may
cover several projects; unrelated rows must never reach this project's view.
No recommendation is treated as a signed decision.
"""
import datetime as dt
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation


def _norm(value):
    return re.sub(r"\s+|[（(]模拟[）)]", "", str(value or "")).casefold()


def _date(value):
    raw=str(value or "").strip()
    m=re.fullmatch(r"(\d{4})[./年-](\d{1,2})[./月-](\d{1,2})日?",raw)
    try:
        if m:return dt.date(*map(int,m.groups())).isoformat()
        if re.fullmatch(r"[1-9]\d{4}(?:\.0+)?",raw):
            return (dt.date(1899,12,30)+dt.timedelta(days=int(float(raw)))).isoformat()
    except ValueError:
        pass
    return raw


def _scalar(text):
    match=re.fullmatch(r"([+-]?\d{1,14}(?:\.\d{1,14})?)(?:(?:[×x*]10\^?|[eE])([+-]?\d{1,2}))?([%％]?)",
                       re.sub(r"\s","",""+text.replace("−","-")))
    if match:
        try:
            return Decimal(match[1]).scaleb(int(match[2] or 0)),bool(match[3])
        except InvalidOperation:
            return None
    return None


def _compare(target,actual):
    # Only compare single quantities on a shared unit row. Qualifiers,
    # censored values, replicates and untested samples need human review.
    m=re.fullmatch(r"(≤|≥|<=|>=|<|>|不高于|不低于)\s*(.+)",target)
    if not m:return None
    a,b=_scalar(m[2]),_scalar(actual)
    if not a or not b or a[1]!=b[1]:return None
    if m[1] in ("≤","<=","不高于"):return b[0]<=a[0]
    if m[1] in ("≥",">=","不低于"):return b[0]>=a[0]
    return b[0]<a[0] if m[1]=="<" else b[0]>a[0]


def _entry(label,value,source,kind,quote=None,**extra):
    return dict(label=label,value=value,id=source.get("id",""),page=source.get("page",0),
                name=source.get("name",""),quote=(quote or value)[:480],kind=kind,**extra)


def _next_value(tokens,label):
    for i,(text,source) in enumerate(tokens):
        if text==label and i+1<len(tokens):return tokens[i+1]
        if text.startswith((label+"：",label+":")):
            return text[len(label)+1:].strip(),source
    return "",{}


def _records(pages):
    # library.js emits Word table cells as paragraph lines and XLSX cells as
    # "A3 value | B3 value". Keep page identity even when rows cross segments.
    for page in pages:
        for line in str(page.get("text") or "").splitlines():
            line=line.strip()
            if not line:continue
            cells={}
            for cell in line.split(" | "):
                m=re.match(r"^([A-Z]{1,3})(\d+)\s+(.+)$",cell.strip())
                if m:cells[m[1]]=m[3].strip()
            if len(cells)>=3:
                yield cells,page,line
            else:
                for field in re.split(r"\s*[|｜\t]\s*",line):
                    if field.strip():yield field.strip(),page,line


def _sections(tokens):
    simple={
        "1.1":"验证目标","1.2":"团队分工","1.3":"里程碑安排",
        "2.1":"技术进展","2.2":"市场进展","2.3":"转化条件",
        "3.3":"数据声明","4.1":"知识产权进展","4.2":"合规进展",
        "5.2":"设备使用","5.3":"创新券执行","8.1":"团队阶段意见",
        "8.2":"团队转化建议","8.3":"补充说明",
    }
    blanks=re.compile(r"^(?:[（(]|□|☐|填写说明|附件清单|项目编号|序号|[一二三四五六七八]、|\d\.\d\s)")
    for i,(text,source) in enumerate(tokens):
        h=re.match(r"^(\d\.\d)\s*[\u4e00-\u9fff]",text)
        if not h or h[1] not in simple:continue
        split=re.split(r"[：:]",text,maxsplit=1)
        if len(split)==2 and split[1].strip() and "（" not in split[0]:
            value=split[1].strip()
            if "☑" in value:
                value=value.split("☑",1)[-1].split("□",1)[0].strip()
        elif i+1<len(tokens):value,source=tokens[i+1]
        else:continue
        if not value or blanks.match(value) or "□" in value or value=="涉密":continue
        yield _entry(simple[h[1]],value[:360],source,"narrative",value)


def _table(tokens,head,start_pattern="",end_pattern=""):
    for n,(text,_) in enumerate(tokens):
        if text!=head[0] or [x[0] for x in tokens[n:n+len(head)]]!=head:continue
        pos=n+len(head)
        while pos+len(head)<=len(tokens):
            key=tokens[pos][0]
            if re.match(r"^(?:[一二三四五六七八]、|\d\.\d\s*[\u4e00-\u9fff]|附件清单|需中心协调|资源需求|[（(])",key):break
            if start_pattern and not re.fullmatch(start_pattern,key):break
            cells=tokens[pos:pos+len(head)]
            values=[cell[0] for cell in cells]
            if end_pattern and not re.fullmatch(end_pattern,values[-1]):break
            if any(re.match(r"^[一二三四五六七八]、",v) for v in values):break
            yield values,cells
            pos+=len(head)
        return


def _word(tokens,rows,milestones,risks):
    for label in ("报告阶段","报告期","编制日期"):
        value,src=_next_value(tokens,label)
        if value and "□" not in value and value not in ("编制人","报告期","填写说明"):
            rows.append(_entry(label,value,src,"header"))
    rows.extend(_sections(tokens))
    head=["里程碑","计划完成日","实际完成日","达成标准","是否达成","说明"]
    for values,cells in _table(tokens,head,r"(?:里程碑\s*)?M\d+",r".+"):
        key,plan,actual,criteria,status,note=values
        plan,actual=_date(plan),_date(actual)
        if status not in ("是","否","待定","待复核","达成","未达成","部分达成","待确认","进行中","未完成"):continue
        value=f"{status} · 计划 {plan} · 实际 {actual} · {criteria}。{note}"
        milestones.append(_entry(key,value,cells[4][1],"checkpoint","\n".join(values),
                                 planned=plan,actual=actual,status=status))
        if status not in ("是","达成"):risks.append(f"{key} 达成状态为{status}，请核对门禁。")
        try:
            delay=(dt.date.fromisoformat(actual)-dt.date.fromisoformat(plan)).days
            if delay>0:risks.append(f"{key} 较计划推迟 {delay} 天。")
        except ValueError:
            pass
    head=["指标","单位","任务书目标","本阶段实测","测试方法／标准","是否达标"]
    for values,cells in _table(tokens,head,end_pattern=r"是|否|待复核|待定|未测|通过|未通过|待确认|达标|未达标|不适用|部分达标"):
        label,unit,goal,actual,method,status=values
        comparison=_compare(goal,actual)
        uncertain=any(k in actual for k in ("未测","待测","未完成","暂无","超量程"))
        if uncertain or status in ("未测","待定","待复核","待确认"):
            risks.append(f"{label} 尚未完成判定，不计为达标。")
        if comparison is False or status in ("否","未通过","未达标","部分达标"):
            risks.append(f"{label} 存在未达标记录，需说明偏差和补救措施。")
        if (comparison is False and status in ("是","通过","达标")) or (comparison is True and status in ("否","未通过","未达标")):
            risks.append(f"{label} 的目标比较与填报结论冲突。")
        value=f"目标 {goal} · 实测 {actual} · 单位 {unit} · {method} · 填报 {status}"
        measured=not uncertain and actual not in ("—","-","/","待定","待填") and status!="未测"
        caption=("实测 · " if measured else "待测 · ")+label
        rows.append(_entry(caption,value,cells[3][1],"metric","\n".join(values),target=goal,actual=actual,metric=label,
                           unit=unit,method=method,status=status,meetsTarget=comparison))
    head=["编号","样品名称","制备日期","测试项目","报告编号","存放位置"]
    for values,cells in _table(tokens,head):
        if not re.search(r"\d",values[0]):continue
        rows.append(_entry("测试记录 "+values[0]," · ".join(values[1:]),cells[4][1],"record","\n".join(values)))
    for n,(text,source) in enumerate(tokens):
        if text=="合计" and n+3<len(tokens):
            amounts=[tokens[n+i][0] for i in (1,2,3)]
            if all(re.fullmatch(r"-?[0-9]{1,14}(?:\.[0-9]{1,8})?",v) for v in amounts) and any("预算（万元）"==t for t,_ in tokens[max(0,n-45):n]):
                value="预算 {} · 已用 {} · 余额 {} 万元".format(*amounts)
                rows.append(_entry("经费执行",value,source,"budget","\n".join([text]+amounts)))
                if Decimal(amounts[0])-Decimal(amounts[1])!=Decimal(amounts[2]):
                    risks.append("经费合计的预算、支出与余额不一致。")
        if text.startswith(("需中心协调","资源需求")) and len(text)>6 and "（" not in text:
            rows.append(_entry("协调与资源",text,source,"resource"))
    head=["序号","风险／问题","影响","应对措施","责任人","截止时间"]
    for values,cells in _table(tokens,head,r"\d+"):
        rows.append(_entry("风险 "+values[0]," · ".join(values[1:]),cells[1][1],"risk","\n".join(values)))
        risks.append(values[1][:140])
    head=["序号","任务","交付物","责任人","开始时间","完成时间"]
    for values,cells in _table(tokens,head,r"\d+"):
        milestones.append(_entry(values[1]," · ".join(values[2:]),cells[1][1],"task","\n".join(values),
                                 owner=values[3],planned=_date(values[-1])))

def _sheet(cells,source,line,rows,milestones,risks):
    get=lambda k: cells.get(k,"").strip()
    def append(label,value,kind="ledger",**extra):
        if value not in ("","-","—","/"):
            rows.append(_entry(label,value,source,kind,line,**extra))
    if "M" in cells or "O" in cells or "P" in cells:
        for col,label in (("D","项目经理"),("E","在库阶段"),("F","计划完成日"),("H","本阶段任务"),
                          ("I","本周进展"),("J","关键指标对照"),("K","里程碑门禁"),
                          ("M","风险与卡点"),("N","待协调"),("P","台账更新日")):
            append(label,_date(get(col)) if col in ("P","F") else get(col))
        days=get("L")
        flag=get("G").split("[=")[0].strip()
        blocker=bool(re.search(r"未解|阻塞|卡住|拟中止|拟终止|无法继续",get("M")))
        pending=get("N") not in ("","-","—","无","无须协调","暂无","/")
        if re.fullmatch(r"-?\d+(?:\.0+)?",days):
            lag=int(float(days))
            color="红" if lag>14 or blocker else "黄" if lag>0 or pending else "绿"
            append("进度复核",f"{color} · 台账偏差 {lag} 天","schedule",days=lag,status=color)
            if color!="绿":risks.append(f"跟进台账提示{color}灯，偏差 {lag} 天。")
            if flag and flag[0] in "红黄绿" and flag[0]!=color:
                risks.append("填报状态与进度复算不一致，需确认卡点和待协调事项。")
        if flag:append("台账状态",flag)
        if get("O"):
            milestones.append(_entry("下一步",get("O"),source,"action",line,updated=_date(get("P"))))
    elif "K" in cells or "L" in cells:
        when=_date(get("B"))
        append("跟进 "+when," · ".join(filter(None,(get("E"),get("G"),get("H"),get("L")))),
               "log",date=when,status=get("L"))
        if get("I") not in ("","无","—","-","/"):
            milestones.append(_entry("跟进事项"," · ".join((get("I"),get("J"),_date(get("K")),get("L"))),
                                     source,"followup",line,owner=get("J"),planned=_date(get("K")),status=get("L")))
        if get("L") in ("否","待闭环","未闭环","未完成"):risks.append(when+" 有未闭环的跟进事项。")
    elif get("G") and get("D"):
        when=_date(get("F"))
        value=" · ".join(filter(None,(get("D"),when,get("G"),get("H"),get("J"))))
        final=any(w in get("D") for w in ("结题","验收")) and get("G") in ("通过","有条件通过","不通过","终止")
        append("验收结论" if final else "阶段评审",value,"review",date=when,status=get("G"),stage=get("D"))
        if get("I"):
            milestones.append(_entry("整改截止",_date(get("I"))+" · "+get("J"),source,"correction",line,
                                     planned=_date(get("I")),status=get("J")))
        if re.search("有条件|不通过|整改|暂缓|终止",get("G")):
            risks.append(get("D")+" 评审记录为"+get("G")+"，请核对后续处置。")


def build(project,pages):
    """Summarize only the supplied project's traceable stage records."""
    docs=defaultdict(list)
    for source in pages or []:
        if isinstance(source,dict) and source.get("text"):
            docs[source.get("id") or source.get("name")].append(source)
    rows,milestones,risks,sheets=[],[],[],[]
    code=next((_norm(project.get(k)) for k in ("projectNo","projectCode","number","code") if project.get(k)),"")
    if not code and re.fullmatch(r"MN-\d{4}-\d+",str(project.get("id","")),re.I):
        code=_norm(project["id"])
    title=_norm(project.get("title"))
    def matches(number,name):
        if code and number:return code==_norm(number)
        return bool(title and title==_norm(name))
    for doc in docs.values():
        tokens=[]
        for field,src,line in _records(sorted(doc,key=lambda p:p.get("page") or 0)):
            if isinstance(field,dict):
                if re.fullmatch(r"\d+",field.get("A","")):sheets.append((field,src,line))
            else:tokens.append((field,src))
        if not tokens:continue
        text="\n".join(t for t,_ in tokens)
        if not re.search(r"阶段报告|本阶段实测|阶段结论|里程碑门禁|任务书目标|本阶段工作进展",text):continue
        number=_next_value(tokens,"项目编号")[0]
        name=_next_value(tokens,"项目名称")[0]
        if name=="承担单位／团队" or number=="项目名称":continue
        if (name or number) and (code or title) and not matches(number,name):
            risks.append("有阶段报告的编号或项目名与当前项目不符，已排除。")
            continue
        start=len(rows)
        _word(tokens,rows,milestones,risks)
        if len(rows)==start:continue
        if not code and re.fullmatch(r"MN-\d{4}-\d+",number,re.I):code=_norm(number)
    candidates=[]
    for cells,source,line in sheets:
        is_log=bool(re.fullmatch(r"MN-\d{4}-\d+",cells.get("C",""),re.I)) or (
            ("K" in cells or "L" in cells) and not any(k in cells for k in ("M","N","O","P"))
            and bool(re.fullmatch(r"\d{4}-\d\d-\d\d",_date(cells.get("B","")))))
        number,name=(cells.get("C"),cells.get("D")) if is_log else (cells.get("B"),cells.get("C"))
        if not matches(number,name):continue
        candidates.append((_norm(number),cells,source,line))
    if not code and len({k for k,*_ in candidates if k})>1:
        risks.append("相同项目名对应多个台账编号，待确认编号后再取数。")
    else:
        for _,cells,source,line in candidates:
            _sheet(cells,source,line,rows,milestones,risks)
    metrics=[row for row in rows if row["kind"]=="metric"]
    reviews=[row for row in rows if row["kind"]=="review"]
    if not rows and not milestones:
        summary="尚未识别到本项目的跟进台账或阶段报告。"
    else:
        parts=[]
        if metrics:
            parts.append(f"提取 {len(metrics)} 项指标，其中 {sum(row['status'] in ('待复核','待定','未测','待确认') for row in metrics)} 项待核。")
        if milestones:parts.append(f"核对 {len(milestones)} 条节点与跟进记录。")
        if reviews:
            recent=max(reviews,key=lambda row:row["date"])
            parts.append("最近评审记录："+recent["stage"]+" "+recent["status"]+"。")
        else:parts.append("未见独立阶段评审记录，团队建议不等于评审结论。")
        summary="".join(parts)
    return dict(rows=rows,milestones=milestones,risks=list(dict.fromkeys(risks)),summary=summary)
