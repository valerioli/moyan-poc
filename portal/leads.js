/* Private, project-scoped follow-up. The server decides access on every call. */
(() => {
  'use strict';
  const text = (zh, en) => (document.documentElement.lang || '').startsWith('en') ? en : zh;
  const escape = x => String(x ?? '').replace(/[&<>"']/g, c =>
    ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const labels = {
    team: ['向团队补证', 'Ask the project team'],
    internal: ['请教技术同事', 'Consult a colleague'],
    expert: ['请教外部专家', 'Consult an expert'],
    linkedin: ['LinkedIn 公开履历与关系','LinkedIn public profiles'],
    university: ['国内高校官网','University websites'],
    institute: ['科研机构主页','Institute directories'],
    orcid: ['ORCID 研究者标识','ORCID'],
    openalex: ['OpenAlex 学术索引','OpenAlex'],
    nsfc: ['国家自然科学基金','NSFC'],
    wanfang: ['万方数据','Wanfang'],
    cn_lit: ['知网 · 国内技术文献', 'CNKI · Chinese literature'],
    world_lit: ['国际技术文献', 'Global literature'],
    cn_pat: ['国内专利', 'Chinese patents'],
    world_pat: ['国际专利', 'Global patents']
  };
  const topics = {team: ['团队', 'Team'], technology: ['技术', 'Technology']};
  const verdicts = {
    pending: ['待核', 'Unverified'], support: ['支持', 'Supporting evidence'], conflict: ['冲突', 'Conflicting evidence']
  };
  // Fixed destinations only. Opening the search service never carries project terms.
  const catalog = {
    linkedin:['LinkedIn','LinkedIn','https://www.linkedin.com/'],
    university:['阳光高考 · 院校库','University directory','https://gaokao.chsi.com.cn/sch/'],
    institute:['中国科学院 · 机构目录','CAS institutes','https://www.cas.cn/zz/'],
    orcid:['ORCID','ORCID','https://orcid.org/'],
    openalex:['OpenAlex','OpenAlex','https://openalex.org/'],
    nsfc:['国家自然科学基金委','NSFC','https://www.nsfc.gov.cn/'],
    wanfang:['万方数据','Wanfang','https://www.wanfangdata.com.cn/'],
    cn_lit: ['中国知网', 'CNKI', 'https://www.cnki.net/'],
    world_lit: ['Crossref', 'Crossref', 'https://search.crossref.org/'],
    cn_pat: ['国家知识产权局', 'CNIPA', 'https://pss-system.cponline.cnipa.gov.cn/'],
    world_pat: ['WIPO · PATENTSCOPE', 'WIPO · PATENTSCOPE', 'https://www.wipo.int/en/web/patentscope']
  };
  const personChannels=['linkedin','university','institute','orcid'];
  const checks={
    org:['所属机构','Affiliation'],period:['任职时间','Dates'],subject:['研究方向','Field'],
    work:['成果或共同作者','Works or coauthors'],identifier:['研究者标识','Researcher ID']
  };
  const attribution={
    unresolved:['归属未明','Unresolved'], same:['已交叉核对','Cross-checked'],other:['同名他人','Namesake']
  };
  const prompts = {
    linkedin:['自述履历和连接关系仅作弱线索，不提分。连接不代表合作或背书。','Self-reported experience and connections are weak leads. A connection is not an endorsement and adds no points.'],
    university:['通过院校库定位学校，去院系官网核对公开任职、院系及任期。','Find the institution, then verify roles and dates on the faculty website.'],
    institute:['查机构主页或课题组名单，对照学科、任职时间和公开成果。','Compare departmental rosters with research fields, dates and listed works.'],
    orcid:['按公开研究者标识对照署名、机构和成果，留意本人自填条目。','Compare public identifiers, affiliations and works. Some entries are self-reported.'],
    openalex:['核对作者条目、机构与论文，留意同名作者被索引合并。','Check the author, institution and publications. Namesakes may share an index entry.'],
    nsfc:['仅核公开项目、依托单位与年份，不推断个人承担项目总数。','Compare public project notices, host institutions and years. Do not infer a grant count.'],
    wanfang:['按题名或成果编号交叉核对作者单位、年份和技术路线。','Cross-check affiliations, dates and processes using a title or publication number.'],
    team: ['谁交付过同类样品？请核对本人分工和可投入时间。', 'Who delivered similar samples? Confirm their actual role and availability.'],
    internal: ['关键指标按什么工况测得？中心现有设备能否独立复测？', 'Under which conditions were the metrics measured? Can our equipment reproduce the test?'],
    expert: ['请判断技术瓶颈和最小验证方案。对外咨询前先脱敏。', 'Identify the bottleneck and the smallest useful test. Remove confidential details before contacting anyone.'],
    literature: ['对照膜材、工艺和测试条件，记录论文题名、DOI 或公开报告页码。', 'Compare the material, process and test conditions. Record a title, DOI or page.'],
    patents: ['对照独立权利要求和工艺边界，记录公开号、日期及相关条款。', 'Compare the independent claims with the process. Record the publication number, date and relevant claims.']
  };
  const hint = channel => text(...(prompts[channel] || (channel.endsWith('_pat') ? prompts.patents : prompts.literature)));
  const options = (items, selected) => Object.entries(items).map(([key, names]) =>
    '<option value="'+key+'"'+(key===selected?' selected':'')+'>'+text(...names)+'</option>').join('');
  const action = (key, title, extra='') =>
    '<button type="button" data-ml="'+key+'" '+extra+'>'+title+'</button>';
  const titleFor = (items, key) => text(...items[key]);
  const dates = {
    today: ['今天跟进','Due today'], late: ['已过期','Overdue'], open: ['跟进中','Open'], closed: ['已关闭','Closed']
  };
  const translateError = e => {
    const zh = String(e?.message || '请稍后重试');
    if (/Select two matches/.test(zh))return zh;
    if (/敏感信息|原件内容/.test(zh)) return text(zh,'Remove personal data, full URLs and report contents. Use only a reference number and summary.');
    if (/重新|变更|换版/.test(zh)) return text(zh,'The record changed. Reopen the project before continuing.');
    if (/权限|授权/.test(zh)) return text(zh,'Access is no longer available. Reopen the project.');
    return text(zh,'Unable to complete this action. Check the fields and try again.');
  };
  function renderReference(channel) {
    const source = catalog[channel];
    if (!source) return '<div class="ml-hint">'+hint(channel)+'</div>';
    return '<div class="ml-hint">'+hint(channel)+'<p>'+
      text('只打开服务首页。请手动输入通用技术词，别填客户、姓名或项目机密。',
           'Only the search homepage opens. Enter generic technical terms manually, without names or confidential information.')+
      '</p><a target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer" href="'+source[2]+'">'+
      text(source[0],source[1])+' ↗</a></div>';
  }

  // Keep the current editor and its unsaved text when switching the global language.
  let active = null;
  new MutationObserver(()=>{
    if (active?.el.isConnected) active.languageChanged();
    else active = null;
  }).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});

  // Forget detached records as soon as the parent replaces the project view.
  new MutationObserver(()=>{
    if (active && !active.el.isConnected) {
      active.abort.abort();
      active=null;
    }
  }).observe(document.documentElement,{childList:true,subtree:true});

  function mount(el, project, canEdit, api, showPublic=false) {
    if (!el || !project?.id) return;
    if (active) active.abort.abort();
    const abort = new AbortController();
    let state, editor, running = false, notice = '', errorMessage = '', opened = new Set();
    const history = new Map();
    const here = () => el.isConnected && !abort.signal.aborted;
    const query = (selector) => el.querySelector(selector);
    const call = (op, args={}) => api('projects/leads', {...args, op, id:project.id});
    const writable = () => !!(canEdit && state?.write && state.revision===project.revision);
    el.classList.add('ml');
    el.setAttribute('data-no-i18n','');
    active = {el, abort, languageChanged() {
      snapshot();
      notice = '';
      render();
    }};

    function snapshot() {
      const f = query('form');
      if (editor && f) Object.assign(editor, Object.fromEntries(new FormData(f)), {closed:f.elements.closed.checked,checks:new FormData(f).getAll('checks')});
      opened = new Set([...el.querySelectorAll('details[open]')].map(d=>d.dataset.mlItem));
    }
    function showError(e) {
      if (!here())return;
      const denied=/权限|授权|无权|登录/.test(e.message||'');
      if (denied) {
        state=null;editor=null;research=null;history.clear();opened.clear();
        el.innerHTML='<p role="alert">'+escape(translateError(e))+'</p>'+action('refresh',text('重新核对','Check access'));
      } else {
        errorMessage=translateError(e);
        const node=query('.ml-error');
        if (node) {node.textContent=errorMessage;node.focus();}
      }
    }
    function rowInfo(item) {
      const status = item.closed?'closed':item.due<state.today?'late':item.due===state.today?'today':'open';
      const old = item.revision!==state.revision;
      const parts = [
        '<span class="ml-tag ml-'+item.verdict+'">'+titleFor(verdicts,item.verdict)+'</span>',
        '<span>'+titleFor(topics,item.topic)+' · '+titleFor(labels,item.channel)+'</span>',
        '<span class="ml-date ml-'+status+'">'+titleFor(dates,status)+(item.closed?'':' '+escape(item.due))+'</span>'
      ];
      if (item.channel==='linkedin')parts.push('<span>'+text('弱线索 · 不计分','Weak lead · no points')+'</span>');
      if (attribution[item.attribution])parts.push('<span>'+titleFor(attribution,item.attribution)+'</span>');
      if (old) parts.push('<span class="ml-old">'+text('对应旧申报版次','Earlier submission')+' V'+item.revision+'</span>');
      return '<div class="ml-tags">'+parts.join('')+'</div>';
    }
    function record(item, full=false) {
      const values=[
        [text('出处','Reference'),item.source],
        [text('归属依据','Matched on'),(item.checks||[]).map(k=>titleFor(checks,k)).join(' · ')],
        [text('核对结果','Finding'),item.finding],
        [text('下一步','Next step'),item.followup],
        [text('记录说明','Reason'),item.reason]
      ];
      return (full?rowInfo(item)+'<b>'+escape(item.question)+'</b>':'')+
        '<dl>'+values.filter(([,v])=>v).map(([k,v])=>'<dt>'+k+'</dt><dd>'+escape(v)+'</dd>').join('')+'</dl>'+
        '<small>'+escape(item.author)+' · '+escape(item.at.replace('T',' ').slice(0,16))+
        ' · '+text('申报','Submission')+' V'+item.revision+' · '+text('记录','Entry')+' '+item.version+'</small>';
    }
    function row(item) {
      const attr=' data-id="'+escape(item.lead)+'"';
      const log=history.get(item.lead);
      const earlier=log?'<div class="ml-log">'+log.map(e=>'<div>'+record(e,true)+'</div>').join('')+'</div>':'';
      const edit=writable()&&['team','internal','expert'].includes(item.channel)?action('edit',item.closed?text('重开或改判','Reopen or reassess'):text('补充、改判或关闭','Update or close'),attr):'';
      let follow='';
      if(writable()&&!item.closed) {
        if(item.channel==='team')follow='<button type="button" data-a="msg">'+text('起草补证消息','Draft evidence request')+'</button>';
        if(item.channel==='expert')follow='<button type="button" data-a="assign">'+text('安排评审专家','Assign reviewer')+'</button>';
      }
      return '<details data-ml-item="'+escape(item.lead)+'"'+(opened.has(item.lead)?' open':'')+'>'+
        '<summary>'+rowInfo(item)+'<span class="ml-q">'+escape(item.question)+'</span></summary>'+
        record(item)+'<div class="ml-buttons">'+edit+follow+
        (item.version>1?action('history',log?text('收起历史','Hide history'):text('查看历史','View history'),attr):'')+'</div>'+earlier+'</details>';
    }

    function editForm() {
      const x=editor;
      const field=(key,label,max,required=false,area=false)=>
        '<label>'+label+(area?'<textarea rows="2"':'<input type="text"')+
        ' name="'+key+'" maxlength="'+max+'"'+(required?' required':'')+
        (area?'>'+escape(x[key])+'</textarea>':' value="'+escape(x[key])+'">')+'</label>';
      const select=(key,label,items)=>'<label>'+label+'<select name="'+key+'">'+options(items,x[key])+'</select></label>';
      return '<form autocomplete="off"><h3>'+(x.lead?text('更新核对记录','Update follow-up'):text('记录下一步','Plan follow-up'))+'</h3>'+
        '<div class="ml-grid">'+select('topic',text('核对方向','Focus'),topics)+select('channel',text('核对方式','Method'),{team:labels.team,internal:labels.internal,expert:labels.expert})+'</div>'+
        '<div data-help>'+renderReference(x.channel)+'</div>'+
        field('question',text('要核对的具体问题','Question to verify'),220,true)+
        '<fieldset class="ml-checks" data-match><legend>'+text('同名归属核对','Disambiguate names')+'</legend><select name="attribution" aria-label="'+text('归属','Attribution')+'">'+options(attribution,x.attribution)+'</select>'+
        '<div class="ml-buttons">'+Object.keys(checks).map(k=>'<label class="ml-check"><input type="checkbox" name="checks" value="'+k+'"'+(x.checks?.includes(k)?' checked':'')+'>'+titleFor(checks,k)+'</label>').join('')+
        '</div><small>'+text('确认归属至少核对两项，含机构、成果或研究者标识之一。同名不作为反证。','Confirm two or more matches including an affiliation, work or researcher ID. A namesake is not adverse evidence.')+'</small></fieldset>'+
        '<div class="ml-grid">'+select('verdict',text('现有证据','Current evidence'),verdicts)+
        field('source',text('出处 · 文件页码、文献编号或咨询日期','Source · page, document ID or consultation date'),240,x.verdict!=='pending')+'</div>'+
        field('finding',text('核对结果与限制','Findings and limits'),720,x.verdict!=='pending',true)+
        '<small>'+text('支持或冲突必须有出处和核对结果。不要填写手机号、证件号、网址或个人报告内容。',
          'Supporting or conflicting evidence requires a source and a finding. Omit personal data, full URLs and private reports.')+'</small>'+
        '<label class="ml-check"><input type="checkbox" name="closed"'+(x.closed?' checked':'')+'>'+text('关闭这条跟进','Close this follow-up')+'</label>'+
        '<div class="ml-grid" data-next'+(x.closed?' hidden':'')+'>'+field('followup',text('接下来做什么','Next step'),280,!x.closed)+
        '<label>'+text('跟进日期','Follow-up date')+'<input type="date" name="due" value="'+escape(x.due)+'"'+(x.closed?'':' required')+'></label></div>'+
        '<div data-reason'+(x.closed||x.lead?'':' hidden')+'>'+field('reason',text('修改或关闭的原因','Reason for change or closure'),300,!!(x.closed||x.lead))+'</div>'+
        '<small>'+text('仅保存内部记录。不会发送消息或改变评级。','Saved internally. No message is sent and no grade changes.')+'</small>'+
        '<div class="ml-buttons"><button class="primary" type="submit">'+text('保存记录','Save follow-up')+'</button>'+
        action('cancel',text('取消','Cancel'))+'</div></form>';
    }
    function suggestions(){
      const details=(project.team||[]).filter(x=>x.bio||x.education||x.awards).length;
      const tech=(project.summary||'').trim();
      const metrics=/\d\s*(?:[%％]|微米|毫米|兆帕|小时|分钟|(?:m|k)?pa|[μµu]?m\b|L\/|℃|次|批)/i.test(tech);
      const teamHint=details?
        text('确认成员的实际分工和可投入时间。','Check each person’s role, prior work and availability.'):
        text('成员背景待补。可先了解谁做过同类产品、能投入多少时间。','Member backgrounds are missing. Ask who built similar products and how much time they can commit.');
      const technologyHint=metrics?
        text('区分目标和实测，核实测试工况、样本批次与可复现性。','Separate targets from measured results. Check conditions, batches and repeatability.'):
        text('摘要中未识别出明确量值。可先约定一项可复测指标和工况。','No clear measurement was detected in the abstract. Agree on one repeatable test and its conditions.');
      return '<div class="ml-grid ml-prompt">'+
        '<div><b>'+text('团队','Team')+'</b><p>'+teamHint+'</p></div>'+
        '<div><b>'+text('技术','Technology')+'</b><p>'+technologyHint+'</p></div></div>';
    }
    let research;
    function checks(){
      if(!showPublic)return '';
      const v=research?.analysis?.publicReview;
      const line=v?text('文献 '+v.papers+' 份　专利 '+v.patents+' 份　署名与机构相符 '+v.matchedPeople+' 人',
                         v.papers+' papers · '+v.patents+' patents · '+v.matchedPeople+' affiliation matches'):
                   text(({failed:'本次自动检索中断',idle:'本版尚无检索记录',unavailable:'无法读取本版结果',ready:'已归档',partial:'已取得部分资料'})[research?.phase]||'正在读取检索进度','Research status · '+(research?.phase||'loading'));
      const jump=(i,label)=>'<button type="button" class="link" data-a="tab" data-key="overview" data-research="'+i+'">'+label+'</button>';
      return '<div class="ml-heading"><b>'+text('公开资料 · 自动核对','Public records · automated')+'</b></div><p>'+escape(line)+'</p>'+
        (v?jump(4,text('查看论文与履历','Papers and profiles'))+jump(3,text('查看专利原件','Patent records')):jump(5,text('查看取证记录','Research log')));
    }
    async function showChecks(){
      if(!showPublic||!here())return;
      try{research=await api('projects/deepstatus',{id:project.id,version:project.version})}
      catch{research={phase:'unavailable'}}
      if(!here())return;
      const node=query('[data-public-checks]');
      if(node)node.innerHTML=checks();
      if(['queued','running'].includes(research.phase))setTimeout(showChecks,6000);
    }
    function render(){
      if (!here())return;
      const refresh=action('refresh',text('刷新','Refresh'),'class="link"');
      const heading='<div class="ml-heading"><h3>'+text('需人工跟进','Follow-up')+'</h3>'+
        (editor?'':refresh)+'</div>';
      const error='<div class="ml-error" role="alert" tabindex="-1">'+escape(errorMessage)+'</div>';
      if(!state){el.innerHTML='<div data-public-checks>'+checks()+'</div>'+heading+error;return;}
      const old=state.revision!==project.revision;
      const open=state.items.filter(x=>!x.closed),closed=state.items.filter(x=>x.closed);
      const can=writable();
      const actions=can?
        '<div class="ml-buttons">'+
         action('new-team',text('向团队补证','Request team evidence'))+
         action('new-internal',text('请教技术同事','Consult a colleague'))+
         action('new-expert',text('请教外部专家','Consult an expert'))+'</div>':'';
      const credit=can&&state.credit?
        '<div class="ml-authorized">'+text('已获本人本轮授权，仅限人工核验。','Current consent is on file for an in-person check only.')+
        action('credit',text('个人信用报告当面核验','In-person credit review'),'class="link"')+'</div>':'';
      const list=open.map(row).join('')+(closed.length?
        '<details data-ml-item="closed"'+(opened.has('closed')?' open':'')+'><summary>'+
        text('已关闭','Closed')+' · '+closed.length+'</summary>'+closed.map(row).join('')+'</details>':'');
      el.innerHTML=(!editor?'<div data-public-checks>'+checks()+'</div>':'')+heading+'<small>'+text('仅跟进实测条件、团队投入等公开资料无法回答的问题。','Follow up on test conditions, availability and other gaps in public records.')+'</small>'+
        (old?'<p>'+text('申报已换版，请重新打开项目。','The submission changed. Reopen the project.')+'</p>':'')+
        (!can?'<small> · '+text('只读','Read only')+'</small>':'')+
        '<div class="ml-status" role="status">'+escape(notice)+'</div>'+
        (editor?editForm()+error:error+(!open.length?suggestions():'')+actions+list+credit);
      if (editor) syncForm(query('form'));
    }
    function editItem(item) {
      snapshot();
      editor={...item,reason:''};
      notice=errorMessage='';
      render();
      query('input[name="question"]')?.focus();
    }

    async function run(fn) {
      if(running||!here())return;
      running=true;
      el.setAttribute('aria-busy','true');
      const buttons=el.querySelectorAll('button:not([data-research])');
      buttons.forEach(b=>{b.disabled=true});
      try {await fn();}
      catch(e){showError(e);}
      finally{
        running=false;
        el.removeAttribute('aria-busy');
        buttons.forEach(b=>{b.disabled=false});
      }
    }
    async function load() {
      const fresh=await call('list');
      if(!here())return;
      state=fresh;editor=null;errorMessage='';notice='';history.clear();
      render();
    }
    function syncForm(f) {
      const channel=f.elements.channel.value;
      const personal=personChannels.includes(channel);
      if(personal)f.elements.topic.value='team';
      f.elements.topic.querySelector('option[value="technology"]').disabled=personal;
      const relevant=Boolean(catalog[channel])&&f.elements.topic.value==='team';
      query('[data-match]').hidden=!relevant;
      const matched=f.elements.attribution.value==='same';
      const weak=channel==='linkedin'||(relevant&&!matched);
      if(weak) f.elements.verdict.value='pending';
      for(const o of f.elements.verdict.options)o.disabled=weak&&o.value!=='pending';
      const c=f.elements.closed.checked,required=f.elements.verdict.value!=='pending';
      f.elements.finding.required=required;
      f.elements.source.required=required||(relevant&&f.elements.attribution.value!=='unresolved');
      f.elements.due.required=f.elements.followup.required=!c;
      query('[data-next]').hidden=c;
      query('[data-reason]').hidden=!(c||editor.lead);
      f.elements.reason.required=!!(c||editor.lead);
    }
    el.addEventListener('change', e=>{
      const f=e.target.form;
      if(!f||!editor)return;
      if(e.target.name==='channel'||e.target.name==='topic') {
        query('[data-help]').innerHTML=renderReference(f.elements.channel.value);
        f.elements.attribution.value='unresolved';
        f.querySelectorAll('input[name="checks"]').forEach(i=>i.checked=false);
        f.elements.verdict.value='pending';
      }
      syncForm(f);
    },{signal:abort.signal});
    el.addEventListener('click',e=>{
      const b=e.target.closest('[data-ml]');
      if(!b||!el.contains(b))return;
      e.preventDefault();
      e.stopPropagation();
      const op=b.dataset.ml, key=b.dataset.id;
      run(async()=>{
        if(op==='refresh'){snapshot();if(research?.phase==='unavailable')showChecks();await load();return;}
        if(op==='cancel'){editor=null;notice=errorMessage='';render();return;}
        if(op==='history'){
          snapshot();
          if(history.has(key))history.delete(key);
          else {
            const r=await call('history',{lead:key});
            if(!here())return;
            history.set(key,r.items.slice(1));
          }
          render();return;
        }
        if(!writable())return;
        if(op==='credit'){
          const r=await call('credit');
          if(here()&&r.credit)document.querySelector('button[data-a="tab"][data-key="permit"]')?.click();
          return;
        }
        if(op==='edit'){
          const item=state.items.find(x=>x.lead===key);
          if(item)editItem(item);return;
        }
        if(op.startsWith('new-')){
          const channel=op.slice(4);
          if(!['team','internal','expert'].includes(channel))return;
          editItem({channel,topic:channel==='team'?'team':'technology',verdict:'pending',
            question:'',source:'',finding:'',closed:false,due:'',followup:''});
        }
      });
    },{signal:abort.signal});
    el.addEventListener('submit',e=>{
      e.preventDefault();e.stopPropagation();
      if(!editor||!writable())return;
      run(async()=>{
        const fields=Object.fromEntries(new FormData(e.target));
        fields.closed=e.target.elements.closed.checked;
        fields.checks=new FormData(e.target).getAll('checks');
        if(query('[data-match]').hidden){fields.checks=[];fields.attribution='na';}
        if(fields.attribution==='same'&&(fields.checks.length<2||!fields.checks.some(k=>['org','work','identifier'].includes(k)))){
          throw Error(text('请核对至少两项，其中包括机构、成果或研究者标识。','Select two matches, including an affiliation, work or ID.'));
        }
        if(fields.closed)fields.due=fields.followup='';
        if(!fields.closed&&!editor.lead)fields.reason='';
        const extra=editor.lead?{lead:editor.lead,version:editor.version}:{};
        const fresh=await call(editor.lead?'update':'create',{...fields,...extra,revision:project.revision});
        if(!here())return;
        state=fresh;editor=null;errorMessage='';history.clear();
        opened=new Set([fresh.saved,'closed']);
        notice=text('记录已保存。','Follow-up saved.');
        render();
        query('details[data-ml-item="'+fresh.saved+'"] > summary')?.focus();
      });
    },{signal:abort.signal});
    render();
    showChecks();
    return run(load);
  }
  window.MoyanLeads=Object.freeze({mount});
})();
