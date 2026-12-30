// Public references describe evidence boundaries only. Multipliers are illustrative and locally adjustable.
window.MoyanIndustry = [
  {
    "id": "business",
    "title": "企业登记与资质",
    "source": "市场监管总局 · 企业信息公示",
    "url": "https://www.samr.gov.cn/xyjgs/flfg/art/2023/art_0e35e498638344f28b9de934ccec7fab.html",
    "items": [
      {
        "id": "business_pass",
        "label": "模拟核验通过",
        "factor": 1,
        "editable": false,
        "note": "演示假定原始凭据与申报一致。未查询实际主体，不增加基准分。"
      },
      {
        "id": "business_unknown",
        "label": "待核或未知",
        "factor": 1,
        "editable": false,
        "note": "缺少有效证据、来源冲突或尚未授权均保留待核，不作负面判断。"
      },
      {
        "id": "business_identity",
        "label": "登记主体与申报单位冲突",
        "factor": 0.65,
        "editable": true,
        "note": "假设情景，非官方系数。强证据须比对统一社会信用代码，曾用名或同名不能直接认定冲突。"
      },
      {
        "id": "business_inactive",
        "label": "申报主体登记状态异常",
        "factor": 0.55,
        "editable": true,
        "note": "假设情景，非官方系数。以登记机关公示时间与最新状态为准。历史注销记录须先核继受关系。"
      },
      {
        "id": "business_scope",
        "label": "所需许可与公示范围不符",
        "factor": 0.75,
        "editable": true,
        "note": "假设情景，非官方系数。须查具体许可原件和主管部门公示，经营范围文字仅作线索。"
      },
      {
        "id": "business_abnormal",
        "label": "经营异常尚未移出",
        "factor": 0.85,
        "editable": true,
        "note": "假设情景，非官方系数。核对列入原因、决定日期和移出公示，不对自然人评级。"
      }
    ]
  },
  {
    "id": "qualification",
    "title": "检测机构资质",
    "source": "市场监管总局 · 检验检测机构资质认定管理办法",
    "url": "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/rkjcs/art/2024/art_d3ccd34c96e7467a8e3e2c2f3003f781.html",
    "items": [
      {
        "id": "qualification_pass",
        "label": "模拟核验通过",
        "factor": 1,
        "editable": false,
        "note": "演示假定原始凭据与申报一致。未查询实际主体，不增加基准分。"
      },
      {
        "id": "qualification_unknown",
        "label": "待核或未知",
        "factor": 1,
        "editable": false,
        "note": "缺少有效证据、来源冲突或尚未授权均保留待核，不作负面判断。"
      },
      {
        "id": "qualification_expired",
        "label": "出报告时资质已过期",
        "factor": 0.65,
        "editable": true,
        "note": "假设情景，非官方系数。查历史证书与续期决定，不能以今天的状态否定当年证书。"
      },
      {
        "id": "qualification_outside",
        "label": "送检项目超能力附表",
        "factor": 0.7,
        "editable": true,
        "note": "假设情景，非官方系数。核对证书附表中的对象和方法，机构持证不说明每项均获认定。"
      },
      {
        "id": "qualification_site",
        "label": "实际测试地点不在许可范围",
        "factor": 0.8,
        "editable": true,
        "note": "假设情景，非官方系数。核对场所变更与授权分支，单看通信地址不足下结论。"
      },
      {
        "id": "qualification_suspended",
        "label": "出具期间相关资质被暂停",
        "factor": 0.5,
        "editable": true,
        "note": "假设情景，非官方系数。须有适用时段与检测事项相符的主管部门决定。"
      }
    ]
  },
  {
    "id": "validation",
    "title": "技术报告与验证",
    "source": "市场监管总局 · 检验检测报告编号查询说明",
    "url": "https://www.samr.gov.cn/rkjcs/sjdt/gzdt/art/2021/art_fdf59b8eca0545acad3258a047dcec61.html",
    "items": [
      {
        "id": "validation_pass",
        "label": "模拟核验通过",
        "factor": 1,
        "editable": false,
        "note": "演示假定原始凭据与申报一致。未查询实际主体，不增加基准分。"
      },
      {
        "id": "validation_unknown",
        "label": "待核或未知",
        "factor": 1,
        "editable": false,
        "note": "缺少有效证据、来源冲突或尚未授权均保留待核，不作负面判断。"
      },
      {
        "id": "validation_issuer",
        "label": "报告编号对应另一机构",
        "factor": 0.55,
        "editable": true,
        "note": "假设情景，非官方系数。平台编号仅核验机构等基本信息，须向原机构复核。"
      },
      {
        "id": "validation_date",
        "label": "出具日期与报告版本冲突",
        "factor": 0.85,
        "editable": true,
        "note": "假设情景，非官方系数。查补发、修订版本和原件。只查不到编号应选待核。"
      },
      {
        "id": "validation_sample",
        "label": "报告样品与申报样品不同",
        "factor": 0.7,
        "editable": true,
        "note": "假设情景，非官方系数。需原始送样单与批号互证，公开编号不能证实送样身份。"
      },
      {
        "id": "validation_retest",
        "label": "同条件复测未达要求",
        "factor": 0.6,
        "editable": true,
        "note": "假设情景，非官方系数。对照双方原始记录、批次和阈值。平台不验证具体性能数值。"
      }
    ]
  },
  {
    "id": "finance",
    "title": "财务与经营凭据",
    "source": "上海市税务局 · 合规开具发票热点问答",
    "url": "https://shanghai.chinatax.gov.cn/zcfw/rdwd/202606/t480556.html",
    "items": [
      {
        "id": "finance_pass",
        "label": "模拟核验通过",
        "factor": 1,
        "editable": false,
        "note": "演示假定原始凭据与申报一致。未查询实际主体，不增加基准分。"
      },
      {
        "id": "finance_unknown",
        "label": "待核或未知",
        "factor": 1,
        "editable": false,
        "note": "缺少有效证据、来源冲突或尚未授权均保留待核，不作负面判断。"
      },
      {
        "id": "finance_amount",
        "label": "发票与申报金额不一致",
        "factor": 0.8,
        "editable": true,
        "note": "假设情景，非官方系数。须经合法持票方核对原票，先统一含税口径及币种。"
      },
      {
        "id": "finance_buyer",
        "label": "合同买方与发票购方冲突",
        "factor": 0.75,
        "editable": true,
        "note": "假设情景，非官方系数。须有合同与原票互证，代付或委托采购需先核协议。"
      },
      {
        "id": "finance_void",
        "label": "作废或冲红发票仍计收入",
        "factor": 0.65,
        "editable": true,
        "note": "假设情景，非官方系数。查验原票与后续红字凭证，并核对实际账务调整。"
      },
      {
        "id": "finance_payment",
        "label": "仅有开票却确认已回款",
        "factor": 0.7,
        "editable": true,
        "note": "假设情景，非官方系数。查验平台仅核票面，确认回款还需经授权的对账或收款凭据。"
      }
    ]
  },
  {
    "id": "ip",
    "title": "专利与实施权",
    "source": "国家知识产权局 · 案件状态与法律状态说明",
    "url": "https://www.cnipa.gov.cn/jact/front/mailpubdetail.do?sysid=16&transactId=520575",
    "items": [
      {
        "id": "ip_pass",
        "label": "模拟核验通过",
        "factor": 1,
        "editable": false,
        "note": "演示假定原始凭据与申报一致。未查询实际主体，不增加基准分。"
      },
      {
        "id": "ip_unknown",
        "label": "待核或未知",
        "factor": 1,
        "editable": false,
        "note": "缺少有效证据、来源冲突或尚未授权均保留待核，不作负面判断。"
      },
      {
        "id": "ip_filed",
        "label": "受理申请误写成已授权",
        "factor": 0.8,
        "editable": true,
        "note": "假设情景，非官方系数。以授权公告和公开号为准。只有受理通知不能证明授权。"
      },
      {
        "id": "ip_expired",
        "label": "核心专利已终止或失效",
        "factor": 0.65,
        "editable": true,
        "note": "假设情景，非官方系数。查法律状态与登记簿，案件状态和法律状态不一致时先待核。"
      },
      {
        "id": "ip_owner",
        "label": "权利主体与授权链冲突",
        "factor": 0.6,
        "editable": true,
        "note": "假设情景，非官方系数。比对专利权人变更及书面许可。未公示的许可须经权利人确认。"
      },
      {
        "id": "ip_scope",
        "label": "许可期限或地域不覆盖项目",
        "factor": 0.7,
        "editable": true,
        "note": "假设情景，非官方系数。须有授权合同和有效附件，公开法律状态不含完整合同约定。"
      }
    ]
  },
  {
    "id": "market",
    "title": "目标市场与产量",
    "source": "工信部 · 2024年全国锂电池行业运行情况",
    "url": "https://www.miit.gov.cn/gxsj/tjfx/dzxx/art/2025/art_f59c26cfa29d41e299f875c46f66aaff.html",
    "items": [
      {
        "id": "market_pass",
        "label": "模拟核验通过",
        "factor": 1,
        "editable": false,
        "note": "演示假定原始凭据与申报一致。未查询实际主体，不增加基准分。"
      },
      {
        "id": "market_unknown",
        "label": "待核或未知",
        "factor": 1,
        "editable": false,
        "note": "缺少有效证据、来源冲突或尚未授权均保留待核，不作负面判断。"
      },
      {
        "id": "market_area",
        "label": "把隔膜产量当可得订单",
        "factor": 0.65,
        "editable": true,
        "note": "假设情景，非官方系数。行业年度供给只是参考基数，须另查可服务客户和采购量。"
      },
      {
        "id": "market_period",
        "label": "半年与全年口径混算",
        "factor": 0.8,
        "editable": true,
        "note": "假设情景，非官方系数。限定同一地区和同期间，不能由半年数据直接外推。"
      },
      {
        "id": "market_units",
        "label": "电池能量与膜面积错配",
        "factor": 0.7,
        "editable": true,
        "note": "假设情景，非官方系数。GWh与平方米需要型号和单位膜耗才能换算，其他膜种不可直接套用。"
      },
      {
        "id": "market_reach",
        "label": "客户采购量重复计算",
        "factor": 0.75,
        "editable": true,
        "note": "假设情景，非官方系数。核对终端与经销层级，行业统计不能代替逐户去重。"
      }
    ]
  }
];
