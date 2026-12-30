/* A self-contained, fictional case. Never read a project ledger or invoke the API. */
(() => {
  'use strict';
  const tr = (cn, en) => '<span class="mc-zh">' + cn + '</span><span class="mc-en" lang="en">' + en + '</span>';
  const money = tr('万元','CNY 10k');
  const opening = 306;
  const rev = [12,18,23,20,28,36], receipts = [10,12,20,19,28,31], paid = [34,36,38,39,46,53];
  const sum = a => a.reduce((s,v)=>s+v,0);
  const net = paid.map((p,i)=>p-receipts[i]);
  const close = net.map((_,i)=>opening-sum(net.slice(0,i+1)));
  const cash = close[5], burn = sum(net.slice(-3))/3;
  const uses = [
    [tr('中试设备','Pilot equipment'),108,'#205ac0'],
    [tr('研发材料','R&D materials'),72,'#15978f'],
    [tr('团队支出','Payroll'),48,'#8370bc'],
    [tr('客户验证','Customer trials'),18,'#ce9340']
  ];
  const funds = [tr('材料基金 A','Materials fund A'),tr('产业资本 B','Strategic fund B'),tr('硬科技基金 C','Deep tech fund C')];
  const steps = [
    [tr('筛选','Screening'),tr('核实投资阶段与单笔投资规模','Check stage and ticket size')],
    [tr('初次接洽','Contacted'),tr('约谈投资经理，准备非保密版简介','Prepare a non-confidential brief for a first meeting')],
    [tr('项目会谈','Meeting'),tr('补齐客户验证与中试良率记录','Collect customer trials and pilot yield data')],
    [tr('尽职调查','Diligence'),tr('核对现金流与知识产权清单','Review cash flow and the IP register')],
    [tr('条款沟通','Terms'),tr('梳理估值、稀释比例和关键条款','Review valuation, dilution and key terms')],
    [tr('跟进结束','Closed'),tr('演练到此结束，未发生真实交易','Exercise complete. No transaction took place.')]
  ];
  function report(){
    const en = document.documentElement.lang.startsWith('en');
    const csv = [en?['Simulation only (CNY 10k)','Opening cash','Revenue','Receipts','Outflows','Net burn','Closing cash']:
      ['独立模拟财报（万元）','期初现金','营业收入','经营回款','现金支出','净消耗','期末现金']];
    rev.forEach((v,i)=>csv.push(['2026-0'+(i+1),i?close[i-1]:opening,v,receipts[i],paid[i],net[i],close[i]]));
    csv.push([en?'H1 2026 · Simulation':'2026 上半年 · 模拟',opening,sum(rev),sum(receipts),sum(paid),sum(net),cash]);
    const url=URL.createObjectURL(new Blob(['\uFEFF',csv.map(r=>r.join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
    const a=document.createElement('a');
    a.href=url;
    a.download=en?'Simulation-H1-2026.csv':'模拟财报-2026上半年.csv';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  function chart(series) {
    const top=Math.ceil(Math.max(...series)/10)*10;
    return '<div class="mc-columns">'+series.map((v,i)=>{
      const height=Math.round(96*v/top);
      return '<div><b>'+v+'</b><svg viewBox="0 0 26 '+height+'" height="'+height+'" preserveAspectRatio="none" aria-hidden="true"><rect width="26" height="'+height+'" rx="2"/></svg><small>'+tr((i+1)+'月',['Jan','Feb','Mar','Apr','May','Jun'][i])+'</small></div>';
    }).join('')+'</div>';
  }
  function allocation(){
    let offset=0;
    const bar=uses.map(([,v,c])=>{
      const x=offset; offset+=v;
      return '<rect x="'+x+'" width="'+v+'" height="12" fill="'+c+'"/>';
    }).join('');
    return '<svg class="mc-mix" viewBox="0 0 '+sum(paid)+' 12" preserveAspectRatio="none" aria-hidden="true">'+bar+'</svg>'+
      uses.map(([label,v,c])=>'<div class="mc-spend"><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="5" fill="'+c+'"/></svg>'+label+'<b>'+v+'</b><small>'+(v*100/sum(paid)).toFixed(1)+'%</small></div>').join('');
  }
  function mount(el,project,api) {
    if(!el)return;
    const initial=[2,1,0], stages=initial.slice();
    const card=document.createElement('section');
    card.className='mc-capital';
    const kpi=(label,value,unit)=>'<div><small>'+label+'</small><strong>'+value+'</strong>'+unit+'</div>';
    card.innerHTML=
      '<div class="mc-notice"><b>'+tr('投后与融资 · 独立模拟','Post-investment & fundraising · Simulation')+'</b><div>'+tr('以下为虚构案例，不能据此判断当前项目已获投。操作仅在本页演示，不保存或联系机构。','Fictional figures do not imply this project has raised capital. Nothing is saved or sent to investors.')+'</div></div>'+
      '<div class="mc-context">'+tr('当前项目','Project')+' · <span translate="no" data-name></span></div>'+
      '<div class="mc-line"><h3>'+tr('模拟财报 · 2026 上半年','Simulated financials · H1 2026')+'</h3><button type="button" data-export><svg width="16" height="16" viewBox="0 0 16 16" stroke="currentColor" stroke-width="1.5" fill="none" aria-hidden="true"><path d="M8 1v9M4 6l4 4 4-4M2 10v4h12v-4"/></svg>'+tr('导出 CSV','Export CSV')+'</button></div>'+
      '<div class="mc-kpis">'+kpi(tr('现金可用','Runway'),(cash/burn).toFixed(1),tr('个月','mo'))+kpi(tr('期末现金','Closing cash'),cash,money)+kpi(tr('月均净消耗','Net burn / mo'),burn,money)+'</div>'+
      '<small>'+tr('按 4–6 月平均净消耗估算，假设收支节奏不变。','Runway assumes the average net cash burn in April–June continues.')+'</small>'+
      '<div class="mc-grid"><div><div class="mc-line"><h3>'+tr('经营趋势','Operations')+'</h3><small>'+money+'</small></div>'+
      '<div class="mc-toggle">'+[tr('营收','Revenue'),tr('回款','Receipts'),tr('支出','Spend')].map((s,i)=>'<button type="button" data-metric="'+i+'" aria-pressed="'+(!i)+'">'+s+'</button>').join('')+'</div>'+
      '<div data-plot aria-live="polite">'+chart(rev)+'</div></div>'+
      '<div><div class="mc-line"><h3>'+tr('资金用途','Use of cash')+'</h3><small>'+sum(paid)+' '+money+'</small></div>'+allocation()+'</div></div>'+
      '<p class="mc-recap">'+tr('半年营收 137 万元，实际回款 120 万元。期初现金 306 万元，扣除净消耗 126 万元，期末剩余 180 万元。','Revenue was 137 and receipts were 120. Opening cash of 306 less net burn of 126 leaves 180 at June end. All values in CNY 10k.')+'</p>'+
      '<div class="mc-line"><h3>'+tr('下一轮融资 · FA 跟进','Next round · Investor outreach')+'</h3><button type="button" data-reset>'+tr('重置演练','Reset exercise')+'</button></div>'+
      '<div data-list></div>';
    card.querySelector('[data-name]').textContent=String(project?.title||'—');
    const list=card.querySelector('[data-list]');
    function contacts(){
      list.innerHTML=funds.map((name,i)=>{
        const s=stages[i], done=s===steps.length-1;
        return '<div class="mc-fund"><div><b>'+name+'</b><span class="mc-stage">'+steps[s][0]+'</span></div><div class="mc-follow" aria-live="polite">'+steps[s][1]+'</div>'+
          '<button type="button" data-move="'+i+'"'+(done?' aria-disabled="true"':'')+'>'+ (done?tr('已完成','Complete'):tr('推进至','Move to')+' '+steps[s+1][0]+' →')+'</button></div>';
      }).join('');
    }
    contacts();
    card.addEventListener('click',event=>{
      const b=event.target.closest('button');
      if(!b||!card.contains(b))return;
      if(b.hasAttribute('data-metric')){
        card.querySelectorAll('[data-metric]').forEach(node=>node.setAttribute('aria-pressed',String(node===b)));
        card.querySelector('[data-plot]').innerHTML=chart([rev,receipts,paid][Number(b.dataset.metric)]);
      } else if(b.hasAttribute('data-move')){
        const i=Number(b.dataset.move);
        if(stages[i]>=steps.length-1)return;
        stages[i]++;contacts();
        card.querySelectorAll('[data-move]')[i].focus({preventScroll:true});
      } else if(b.hasAttribute('data-reset')) {
        stages.splice(0,stages.length,...initial);contacts();
      } else if(b.hasAttribute('data-export'))report();
    });
    el.replaceChildren(card);
  }
  window.MoyanCapital={mount};
})();
