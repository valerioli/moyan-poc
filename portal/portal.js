'use strict';
const $=(sel,el=document)=>el.querySelector(sel), $$=(s,el=document)=>Array.from(el.querySelectorAll(s)), main=$('main'), header=$('header'), dialog=$('dialog');
const stages=['申报与初筛','立项评估','方案与立项','实施与管控','验收转化'];
const roles={applicant:'申报人',staff:'验证中心',expert:'评审专家'};
const status={draft:'草稿',submitted:'待初筛',returned:'待补件',active:'验证中',completed:'已完结',stopped:'已终止'};
const reports={pending:'未开始',working:'编制中',done:'已交付'},grades={service:'只做验证',A:'A 类',B:'B 类',C:'C 类'};
const paths={add:'M12 5v14M5 12h14',arrow:'M4 12h15m-6-6 6 6-6 6',back:'M20 12H5m6-6-6 6 6 6',check:'m4 12 5 5L20 6',file:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4',ask:'M4 4h16v13H9l-5 4zM8 9h8m-8 4h5',down:'m6 9 6 6 6-6',exit:'M11 3H4v18h7m-1-9h11m-5-5 5 5-5 5',clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',close:'M6 6l12 12M6 18 18 6',team:'M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M3 20v-2a7 5 0 0 1 14 0v2M17 5a4 4 0 0 1 0 7m2 2q3 1 3 6',upload:'M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6',search:'M16 10a6 6 0 1 1-12 0 6 6 0 1 1 12 0m-2 5 6 6',download:'M12 3v13m-5-5 5 5 5-5M5 20h14',refresh:'M20 10a8 8 0 1 0-1 6M20 4v6h-6'};
const ico=k=>'<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[k]+'"/></svg>';
const h=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const field=(label,key,val='',type='text',extra='')=>`<label>${label}${type==='area'?`<textarea name="${key}" rows="3" ${extra}>${h(val)}</textarea>`:`<input type="${type}" name="${key}" value="${h(val)}" ${extra}>`}</label>`;
const button=(key,label,cls='',x='')=>`<button type="button" data-a="${key}" class="${cls}" ${x}>${label}</button>`;
const opts=(dict,val)=>Object.entries(dict).map(([k,v])=>`<option value="${h(k)}" ${k===val?'selected':''}>${h(v)}</option>`).join('');
const choose=(label,key,dict,val)=>`<label>${label}<select name="${key}">${opts(dict,val)}</select></label>`;
const brand='<div class="brand"><img width="35" alt="" src="/mark.svg"><b>膜研</b><span>先进膜材概念验证服务</span></div>';
const stamp=t=>new Date(typeof t==='number'?t*1000:t).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
function today(){return new Date(Date.now()+8*36e5).toISOString().slice(0,10)}
const late=x=>x.due&&x.due<today()&&!['completed','stopped'].includes(x.status);
const formData=f=>Object.fromEntries(new FormData(f));
let u,conf,p,files=[],permits=[],all=[],experts=[],sources=[],loaded='',turns=[],page='',search='',tab='',dirty=false,busy=0,changeKey='',temporaryURL,view=0,packet,topic='all',focused=0,reportKind='internal';
const staff=()=>u.role==='staff',owner=()=>u.role==='applicant',closed=()=>['stopped','completed'].includes(p.status),editable=()=>owner()&&['draft','returned'].includes(p.status);
const setup=location.hash.startsWith('#setup=')?location.hash.slice(7):'';
if(setup)history.replaceState(null,'','/');
let timer;
function say(s){let box=$('#toast');delete box.dataset.validation;box.textContent=s;box.classList.add('show');clearTimeout(timer);timer=setTimeout(()=>box.classList.remove('show'),4200)}
function error(ex){let el=dialog.open?$('.danger',dialog):$('.danger',main);if(el){el.textContent=ex.message;el.hidden=false}else say(ex.message)}
const identitySync=typeof BroadcastChannel==='function'?new BroadcastChannel('membrane.session'):null;
let invalidated=false;
function identityChanged(){
 if(invalidated)return;
 ResearchInbox.clear();invalidated=true; dirty=false;view++;clearFiles();dialog.close();
 document.body.style.visibility='hidden';location.replace('/');
}
if(identitySync)identitySync.onmessage=()=>identityChanged();
window.addEventListener('pageshow',e=>{if(e.persisted)identityChanged()});
async function api(path,data={},binary=false,retry=0){
 if(publicTrial&&path==='files/add'&&new Blob([JSON.stringify(data)]).size>4049900)throw Error('本次提取的文字过长，请拆分文档。');
 if(invalidated)throw Error('登录账号已变化，请重新登录');
 if(path!=='auth/me'||u)data={...data,_actor:u?.id||''};
 // Retry only idempotent reads. Never replay a write, login, notification or research launch.
 const researchRead=['projects/deepstatus','projects/deepreport','projects/deepfile'].includes(path)||
   (path==='projects/leads'&&['list','history'].includes(data.op));
 const repeat=publicTrial&&retry<(researchRead?2:1)&&(researchRead||['auth/me','portfolio/list','projects/list','projects/get','files/list','files/pages','permits/list','portfolio/get'].includes(path));
 const again=async()=>{
  await new Promise(resolve=>setTimeout(resolve,700*(retry+1)));
  if(invalidated||data._actor&&data._actor!==u?.id)throw Error('登录账号已变化，请重新登录');
  return api(path,data,binary,retry+1)
 };
 let r;try{r=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),cache:'no-store'})}catch{
  if(repeat)return again();
  throw Object.assign(Error('连接中断。请保留页面，网络恢复后重试。'),{transient:true})
 }
 if(repeat&&[502,503,504].includes(r.status))return again();
 if(r.ok&&binary)return r.blob();
 let o;try{o=await r.json()}catch{throw Error('服务暂时不可用，请稍后重试。')}
 if(!r.ok){if(r.status===503&&o.offline&&['auth/me','portfolio/list'].includes(path)&&!u)return {items:[],user:null,experience:true,registrationEnabled:true,offline:true};if(r.status===401&&(u||o.error==='登录账号已变化，请重新登录'))identityChanged();throw Object.assign(Error(o.error||'操作未完成'),{reason:o.reason||(o.offline?'relay':''),transient:[502,503,504].includes(r.status)})}return o
}
function reset(){identitySync?.postMessage('changed');identityChanged()}
function popup(title,html,docked=false){if(dialog.open)dialog.close();dialog.innerHTML=`<div class="row"><h2>${h(title)}</h2>${button('close',ico('close'),'bare','aria-label="关闭"')}</div><div class="danger" role="alert" hidden></div>`+html;if(docked)dialog.show();else dialog.showModal();dialog.scrollTop=0}
function clearFiles(){if(temporaryURL)URL.revokeObjectURL(temporaryURL);temporaryURL=null}
dialog.onclose=()=>{
 clearFiles();
 if(!dialog.open&&dialog.querySelector('#ask'))dialog.replaceChildren()
};
function language(){return button('language',I18n.en()?'中文':'EN','locale')}
const noticeVersion='trial-2026-12-v2';
function consentPanel(){
 return `<div class="consent-group">
 <div class="consent-line"><input id="useData" type="checkbox" aria-labelledby="policyRead policyLink" aria-describedby="consentProblem"><div><label for="useData" id="policyRead">我已阅读并同意</label>${button('privacy','《隐私政策》','inline','id="policyLink"')}</div></div>
 <div id="consentProblem" role="alert" hidden></div></div>`
}
function agreed(){
 const group=$('.consent-group');if(!group)return false;
 const unchecked=$$('input',group).filter(el=>!el.checked);
 const msg=$('#consentProblem');msg.hidden=!unchecked.length;
 if(!unchecked.length)return true;
 msg.textContent=I18n.en()?'Please accept the privacy policy first.':'请先勾选同意《隐私政策》。';
 unchecked[0].focus({preventScroll:true});group.scrollIntoView({block:'nearest'});
 for(const el of unchecked){
  el.setAttribute('aria-invalid','true');const row=el.closest('.consent-line');
  row.classList.add('missing');clearTimeout(row._flash);
  row._flash=setTimeout(()=>row.classList.remove('missing'),1100);
  if(!matchMedia('(prefers-reduced-motion: reduce)').matches)row.animate([0,-5,4,-3,2,0].map(n=>({transform:'translateX('+n+'px)'})),{duration:310,easing:'ease-out'})
 }
 if(!matchMedia('(prefers-reduced-motion: reduce)').matches)navigator.vibrate?.(32);
 return false
}
function approval(){
 return {consent:$('#useData')?.checked?noticeVersion:''}
}
function showPrivacy(){
 const t=(cn,en)=>I18n.en()?en:cn;
 const pairs=[
 [t('膜研项目','Membrane Project'),t('无需登录即可浏览公开项目。使用手机号登录、申报项目或联系中心时，我们按以下方式处理你的信息。','Public projects are open to everyone. This policy describes how we handle information when you sign in, apply or contact the center.')],
 [t('帐号与登录','Your account'),t('阿里云号码认证服务使用手机号发送和校验验证码，验证码 5 分钟内有效。点「注册」并验证成功后创建项目方账号。登录不会创建账号。我们保存手机号的不可直接还原标识，用于识别帐号和限制重复请求。','Alibaba Cloud sends and verifies a code valid for five minutes. Sign up and verify your number to create an applicant account. Signing in does not create one. We use a keyed identifier for account lookup and request limits.')],
 [t('项目与资料','Project information'),t('称呼、团队和职务均可选填，用于预填申报资料。提交的内容、文件及项目内消息由中心人员和获派专家按权限处理。公开展示前会另行确认。体验期间请使用模拟项目，不要上传证件、征信材料、他人信息或商业秘密。','Your optional name, team and role prefill applications. Authorized staff and assigned reviewers process submissions, files and project messages. Public display requires separate approval. Use sample projects only. Do not upload identity documents, credit reports, other people’s information or trade secrets.')],
 [t('智能助手','AI assistant'),t('启用在线助手时，通用问题和最近两轮在线对话会发送至在线问答服务。初筛只发送领域、指标类别和公开资料摘要，不发送 BP 原件。请勿在聊天中填写敏感信息。','When enabled, the online assistant processes general questions and up to two recent cloud turns. Screening sends a category, indicator labels and public reference notes, never the original BP. Keep sensitive data out of chat.')],
 [t('网站服务','Website services'),t('登录状态使用必要的 Cookie，语言偏好保存在浏览器。','We use a session cookie to keep you signed in. Language preferences stay in your browser.')+(publicTrial?t('网站由 Vercel Inc. 提供托管。其节点可能在中国香港、美国等地处理 IP 地址、浏览器信息及通过 HTTPS 提交的手机号、验证码、会话信息与项目内容。加密请求缓存约 35 秒，访问和安全日志可能另行留存。可向 privacy@vercel.com 咨询或申请行使相关权利。',' Vercel Inc. hosts the site. Its infrastructure may process your IP, browser details, phone number, code, session and project content in Hong Kong, the US or other locations. Requests use HTTPS. Encrypted relay entries expire after about 35 seconds. Access and security logs may persist. Contact privacy@vercel.com for privacy requests.'):'')],
 [t('保留与删除','Retention and deletion'),t('体验资料保存在中心电脑。手机帐号连续 30 天未登录，服务下次运行时会清理帐号和关联体验项目。已下载的副本、备份和服务商日志需另行处理。','The center stores trial records on its computer. After 30 days without a mobile sign-in, the service removes the account and related projects when it next runs. Downloaded copies, backups and provider logs are managed separately.')],
 [t('你的权利与联系方式','Your rights and contact options'),t('登录后，在「我的资料」可查看、更正信息或撤回同意并删除帐号。其他查阅、更正或删除申请请点「联系项目组」。','In My profile, you can review and edit information, withdraw consent and delete your account. For other access, correction or deletion requests, select Contact the team.')]];
 popup(t('隐私政策','Privacy policy'),'<div class="notice-body" data-no-i18n>'+pairs.map(([title,body])=>'<h3>'+title+'</h3><p>'+body+'</p>').join('')+'<small>2026.12 · v2</small></div>'+button('close',t('返回','Back'),'primary full'))
}

async function contactPrivacy(){
 let r=await api('auth/support');
 if(staff()){
 const list=r.items.map(x=>'<form class="support-form" data-id="'+h(x.uid)+'"><h3>'+h(x.name)+' · '+stamp(x.sent)+'</h3>'+field('回复','reply',x.response||'','area','required maxlength="500"')+'<button class="primary">回复申请</button></form>').join('');
 popup('隐私申请',list||'<p>暂无申请</p>');return
 }
 popup('联系项目组','<p>申请查阅、更正或删除体验资料。中心收到后会在此回复。</p>'+
 (r.item?'<div class="notice">'+h(r.item.response||'已提交，请在此查看回复。')+'</div>':'')+
 (!r.item||r.item.response?button('privacyApply','提交隐私申请','primary'):''))
}
let smsCooldownUntil=0, smsTimer;
function updateSmsControl(){
 clearInterval(smsTimer);
 const send=$('#auth [data-a=send]');
 if(!send||!conf.smsEnabled)return;
 const show=()=>{
  const left=Math.ceil((smsCooldownUntil-Date.now())/1000);
  send.disabled=left>0;
  if(left>0){send.dataset.hold='1';send.textContent=I18n.en()?'Resend in '+left+'s':left+' 秒后重发'}
  else{clearInterval(smsTimer);delete send.dataset.hold;send.textContent=I18n.t('获取验证码')}
 };
 show();if(send.disabled)smsTimer=setInterval(show,1000)
}
function login(mode='phone'){
 hideChat();
 if(!['activate','staff','setup','experience','register'].includes(mode))mode='phone';
 const first=mode==='setup',register=mode==='register',phone=mode==='phone'||register,invited=mode==='activate',demo=mode==='experience'&&conf.experience;
 const minPassword=conf.experience?6:10;
 const title=first?'设置中心管理员':invited?'激活帐号':register?'注册':'登录',sms=conf.smsEnabled;
 const previous=page==='login'?$('#auth [name=phone]')?.value||$('#auth [name=account]')?.value||'':'';
 const mobile=/^([+]86 ?)?1[3-9][0-9]{9}$/.test(previous)?previous:'';
 page='login';
 document.body.className='login';header.innerHTML=brand+'<div class="account">'+(!first?button('showcase','项目集','link'):'')+language()+'</div>';
 main.innerHTML=`<section class="welcome"><div><div class="eyebrow">概念验证中心</div><h1>从第一份材料<br>到中试与转化</h1><p>申报项目，跟进验证节点，查阅技术与市场报告。</p></div>
 <svg aria-hidden="true" viewBox="0 0 640 350" class="film"><defs><linearGradient id="sheet" x1="0" y1="0" x2="0.65" y2="0.93"><stop stop-color="#f9fdff"/><stop offset=".31" stop-color="#70c9f7"/><stop offset=".59" stop-color="#2467c5"/><stop offset=".91" stop-color="#a3e6ff"/><stop offset="1" stop-color="#f9fcff"/></linearGradient></defs>
 ${Array.from({length:24},(_,i)=>`<path transform="translate(0 ${i*3.7})" d="M-70 220C230 -68 349 410 696 6L710 93C313 476 204 10 -70 302Z" stroke="#f6feff" stroke-width="1.4" fill="url(#sheet)" opacity="${i===23?.89:.45}"/>`).join('')}</svg></section>
 <section class="auth"><form id="auth" data-mode="${mode}" data-phone="${phone}">
 <h1>${title}</h1>
 ${first||invited||register?'':`<div class="auth-methods" role="group" aria-label="登录方式">${button('login','短信验证码','','aria-pressed="'+phone+'"')}${button('staff','账号密码','','aria-pressed="'+!phone+'"')}</div>`}
 ${conf.offline?'<small class="trial">中心当前离线，暂时不能登录或提交。</small>'+button('reconnect','恢复连接','link'):''}
 ${phone?`<p class="auth-hint">${register?'用手机号创建项目方账号。':'工作人员和专家请使用账号密码。'}</p>
 <div class="phone-no">${field('手机号','phone',mobile,'tel','autocomplete="tel-national" inputmode="tel" maxlength="15" required pattern="([+]86 ?)?1[3-9][0-9]{9}" placeholder="中国大陆手机号"')}<span>+86</span></div>
 <div class="code">${field('验证码','code','','text','maxlength="6" inputmode="numeric" pattern="[0-9]{6}" required autocomplete="one-time-code"')}${button('send','获取验证码','',sms?'':'disabled')}</div>
 ${sms?'<small>验证码 5 分钟内有效，请勿转发。</small>':!conf.offline?'<p class="notice">短信验证暂不可用，请稍后重试。</p>':''}
 ${sms?`<div class="auth-optional">${button('passwordOption',register?'设置登录密码（选填）':'设置或重置登录密码','inline','aria-expanded="false" aria-controls="newPasswordField"')}<div id="newPasswordField" hidden>${field('新密码','newPassword','','password','disabled required minlength="'+minPassword+'" maxlength="128" autocomplete="new-password" placeholder="至少 '+minPassword+' 位"')}<small>${register?'以后也能用手机号和密码登录。':'验证后将更新密码，其他设备需重新登录。'}</small></div></div>`:''}`:
 `${first?'<p>仅在这台电脑首次设置。</p>':''}
 ${invited?field("激活码","invite","","text","required"):first?field('姓名','name','','text','required maxlength="40" autocomplete="name"'):''}
 ${field(invited||first?'帐号':'账号或手机号','account',invited||first?'':mobile,'text','required autocomplete="username" maxlength="32" placeholder="'+(invited||first?'字母开头，4 至 32 位':'请输入账号或手机号')+'"')}
 ${field('密码','password','','password','required maxlength="128" '+(invited||first?'minlength="'+minPassword+'" autocomplete="new-password" placeholder="至少 '+minPassword+' 位"':'autocomplete="current-password" placeholder="请输入密码"'))}`}
 ${demo&&!publicTrial?'<label class="tick"><input type="checkbox" name="rememberDemo">在本机保持登录 7 天</label>':''}
 ${phone?consentPanel():''}<p class="danger" role="alert" hidden></p><button class="primary full"  ${conf.offline||phone&&!sms?'disabled':''}>${title}${ico('arrow')}</button>

 ${first?'':invited?button('staff','已有帐号','minor full'):register?button('login','已有账号，去登录','minor full'):button('register','还没有账号？去注册','minor full')}</form></section>`
 updateSmsControl();
}
function basicForm(){
 const f=u.profile||{};
 return `<form id="personal" class="profile-editor"><h2>基本信息</h2><p>选填。下次申报会自动带入，你可以随时修改。</p>
 <div class="person-grid">${field('如何称呼你','name',f.name||'','text','autocomplete="name" maxlength="40"')}
 ${field('团队或机构','org',f.org||'','text','autocomplete="organization" maxlength="200"')}
 ${field('职务或项目分工','job',f.job||'','text','autocomplete="organization-title" maxlength="100"')}</div>
 <div class="danger" role="alert" hidden></div><div class="row tools"><button class="primary">保存资料</button>${button('skip','稍后再填','link')}</div><div class="privacy-tools">${button('privacy','隐私政策','link')}${button('support','联系项目组','link')}${button('revoke','撤回同意并删除','link')}</div></form>`
}
function basics(){
 if(!owner()||!u.profile)return;
 const slot=$('#basics');
 if(slot){slot.innerHTML=basicForm();return}
 popup('我的资料',basicForm())
}
function hideBasics(){
 if(dialog.open)dialog.close();
 if($('#basics'))$('#basics').replaceChildren();
 try{sessionStorage.setItem('skipped-'+u.id,'1')}catch{}
}
function requestProfile(){
 if(!owner()||!u.profile||Object.values(u.profile).some(Boolean))return false;
 try{return !sessionStorage.getItem('skipped-'+u.id)}catch{return true}
}
function shell(){
 hideChat();
 document.body.className='desk-ui'+(staff()?' center-ui':'')+(p&&page==='detail'?' project-ui':'');header.innerHTML='<button type="button" class="brand public-link" data-a="publicHome" title="项目集">'+brand.slice(19,-6)+'</button>'+`<nav>${staff()?Workpaper.nav():button('home',owner()?'我的项目':'待我复核','selected')}${owner()&&u.profile?button('basics','我的资料'):''}${staff()&&!conf.experience?button('brief','内部知识库',page==='brief'?'selected':''):''}${staff()&&conf.local?button('packet','比赛资料',page==='packet'?'selected':''):''}</nav><div class="account">${language()}<span>${h(u.name)} <small>${roles[u.role]}</small></span>${button('logout',ico('exit'),'bare','aria-label="退出登录" title="退出登录"')}</div>`;
 if(staff())ResearchInbox.mount();else ResearchInbox.clear();
 header.querySelector('nav').insertAdjacentHTML('beforeend',button('helper',ico('ask')+' 项目助手','floating','id="assistant" aria-label="项目助手" title="项目助手"'));

}
function next(x){return ({draft:'补齐申报信息并提交',returned:x.request||'按退补意见补充材料',submitted:x.next||(owner()?'等待中心初筛':'安排初筛复核'),completed:'验证服务已办结',stopped:'验证服务已终止',active:x.next||x.node||(owner()?'等待中心安排下一节点':'安排下一节点')})[x.status]}
function progress(x){
 return `<ol class="steps" aria-label="五阶段验证进度">${stages.map((s,i)=>{
 let passed=x.status==='completed'||i+1<x.stage,active=i+1===x.stage&&!passed;
 return `<li class="${passed?'passed':active?'now':''}" ${active?'aria-current="step"':''}><span>${passed?ico('check'):i+1}</span><b>${s}</b></li>`}).join('')}</ol>`
}
function badge(x){return `<small class="badge ${x.status}">${status[x.status]}</small>`}
function due(x){return x.due?`<span class="${late(x)?'warn':''}">${late(x)?'已逾期 · ':''}${h(x.due)} 截止</span>`:''}
const hint=x=>`<div class="indicators">${['tech','market'].map(k=>`<span class="${x[k]}">${k==='tech'?'技术':'市场'} · ${reports[x[k]]}</span>`).join('')}</div>`;
function summary(x){return `<div class="row"><div class="mini">${badge(x)} <span>${h(x.field||'领域待补充')}</span></div>${due(x)}</div><h2>${h(x.title||'未命名项目')}</h2>${progress(x)}${MoyanNodes.badge(x)}<div class="next"><div><small>下一步</small><strong>${h(next(x))}</strong></div><div><small>中心负责人</small><strong>${h(x.manager||'待分配')}</strong></div></div>`}
function marker(list){return JSON.stringify(list.map(a=>[a.id,a.version]))}
function reviewer(){
 const type=u.name.split(' · ').at(-1);
 return ({技术专家:['技术评审','优先核对技术指标、验证方法和放大风险。'],投资复核:['投资评审','优先核对客户需求、单位成本和商业化条件。'],产业专家:['产业评审','优先核对应用场景、产线适配和供需条件。']})[type]||['专家评审','核对项目资料，向中心提交评审意见。']
}
function task(x){
 if(owner())return ['draft','returned'].includes(x.status);
 if(!['active','submitted'].includes(x.status))return false;
 if(x.advisory)return !x.advised;
 return staff()?(!x.expertId&&!x.grade||!!x.grade||late(x)||!x.next):!x.grade
}
const byTask=(a,b)=>Number(task(b))-Number(task(a))||Number(b.status==='returned')-Number(a.status==='returned')||(a.due||'9999').localeCompare(b.due||'9999');
async function home(){
 let r=await api('projects/list'); all=r.projects;experts=r.experts||[];changeKey=marker(all);
 if(pendingResearch){
   const ref=pendingResearch;pendingResearch=null;
   const item=staff()&&all.find(x=>x.id===ref.get('research')&&x.revision===Number(ref.get('revision')));
   if(item){
     await openProject(item.id,'overview');
     if(p?.id===item.id&&p.revision===item.revision&&ref.get('report')==='1')await ReviewDesk.pdf(p);
     return
   }
   say('无权查看此项目，或已有新版本')
 }
 Workpaper.clear();page='home';p=null;view++;dirty=false;sources=[];files=[];turns=[];permits=[];loaded='';shell();
 main.innerHTML=`<section class="${owner()?'wrap':'wide'}"><div class="title row"><h1>${owner()?'我的项目':staff()?'项目进度':reviewer()[0]}</h1><div class="tools">${staff()?'<details class="wp-more desk-manage"><summary>'+ico('team')+' 成员与权限 '+ico('down')+'</summary><div>'+button('support','隐私申请','link')+button('invite','邀请专家')+'</div></details>':''}${owner()?button('create',ico('add')+'申报项目','primary'):button('home',ico('refresh'),'','aria-label="刷新" title="刷新"')}</div></div>
 ${u.role==='expert'?'<p class="review-intro">'+reviewer()[1]+'</p>':''}
 <div id="basics">${requestProfile()?basicForm():''}</div><div class="row filters"><label class="search">${ico('search')}<input id="find" type="search" aria-label="搜索项目" placeholder="项目、机构或成员" value="${h(search)}"></label><select aria-label="筛选项目" id="topic">${opts({all:'全部项目',...(staff()?{submitted:'待初筛'}:{}),todo:'待处理',late:'已逾期',returned:'待补件',finished:'已结束'},topic)}</select><span id="total"></span></div>
 <div id="queue"></div><div id="list"></div></section>`;renderList()
}
function renderList(){
 let subset=all.filter(x=>[x.title,x.org,x.manager,x.field,x.owner,...x.team.map(t=>t.name)].join(' ').toLowerCase().includes(search.toLowerCase())&&({all:true,submitted:staff()&&x.status==='submitted',todo:task(x),late:late(x),returned:x.status==='returned',finished:['stopped','completed'].includes(x.status)})[topic]);
 if(staff()&&Workpaper.listing(subset))return;
 $('#total').textContent=subset.length+' 个项目';
 {
   if(!staff())subset.sort(byTask);
   const groups=staff()?[['all','全部项目',all.length],['submitted','待初筛',all.filter(x=>x.status==='submitted').length],['late','已逾期',all.filter(late).length]]:owner()?[['all','全部项目',all.length],['todo','待我处理',all.filter(task).length],['returned','待补件',all.filter(x=>x.status==='returned').length]]:[['all','已分配项目',all.length],['todo','待我处理',all.filter(task).length],['late','已逾期',all.filter(late).length]];
   $('#queue').innerHTML=groups.map(([k,title,num])=>button('filter','<span>'+title+'</span><b>'+num+'</b>',topic===k?'picked':'','aria-pressed="'+(topic===k)+'" data-id="'+k+'"')).join('')
 }
 if(u.role==='expert'){
   $('#list').innerHTML='<div class="board inbox">'+(subset.map(x=>`<button class="card" data-a="open" data-id="${x.id}">
    <div class="queue-main"><small>${h(x.org||x.owner)}</small><strong>${h(x.title)}</strong><span>${h(x.field)}</span></div>
    <div><span class="muted">${h(x.stageName||stages[x.stage-1])}</span><div class="work-label">${x.status==='returned'?'等待项目方补件':x.advised?'已提交专项意见':x.grade?'已提交复核':task(x)?'待提交复核':status[x.status]}</div>${due(x)}</div>
    <div class="work-next"><span class="muted">下一步</span><p>${h(next(x))}</p>${MoyanNodes.badge(x)}</div>
    <div class="action-link"><span>进入项目</span>${ico('arrow')}</div></button>`).join('')||'<p class="empty">没有匹配项目</p>')+'</div>';return
 }
 if(owner()){
 $('#list').innerHTML=subset.map(x=>`<article class="paper project">${summary(x)}<div class="row">${hint(x)}${button('open',(x.status==='draft'?'继续填写':x.status==='returned'?'查看补件':'查看项目')+ico('arrow'),'link','data-id="'+x.id+'"')}</div></article>`).join('')||`<div class="paper zero">${all.length?'没有匹配项目':'<h2>提交第一份入港申请</h2><p>填写入港登记表并上传相关材料，未填完可先存草稿。</p>'+button('create','开始填写'+ico('arrow'),'primary')}</div>`;return}
 $('#list').innerHTML=`<div class="board">${stages.map((s,i)=>{
 let arr=subset.filter(a=>a.stage===i+1).sort((a,b)=>{
   const intake=x=>x.status==='submitted'&&!x.manager&&!x.expertId&&!x.grade
   return Number(intake(b))-Number(intake(a))||(intake(a)?b.updatedAt.localeCompare(a.updatedAt):Number(late(b))-Number(late(a))||(a.due||'9999').localeCompare(b.due||'9999'))
 });
 return `<section class="stage-column"><div class="row coltitle"><h3><small>0${i+1}</small> ${s}</h3><b>${arr.length}</b></div>${arr.map(x=>`<button class="card" data-a="open" data-id="${x.id}"><span class="row"><strong>${h(x.title)}</strong></span><small>${h(x.org||x.owner+'团队')}</small><p>${h(next(x))}</p><div class="board-meta">${badge(x)}<small>${h(x.manager||'待分配')}</small>${due(x)}</div></button>`).join('')||'<p class="empty">暂无项目</p>'}</section>`}).join('')}</div>`
}

const stagesNext=['核对申报材料','评估技术与市场可行性','确认试验方案与验收指标','安排小试与中试','核对双报告与成果移交'];
const kindName={internal:'中心内部原件',bp:'申报材料',tech:'技术报告',market:'市场报告'};
function member(t={}){return `<section class="member"><div class="row"><b>成员</b>${button('removeMember','移除','link')}</div><div class="grid">${field('姓名','name',t.name)}${field('项目分工','role',t.role)}</div><details ${t.bio||t.education||t.awards?'open':''}><summary>经历、教育与获奖</summary>${field('相关经历','bio',t.bio,'area')}${field('教育背景','education',t.education)}${field('奖项与成果','awards',t.awards)}</details></section>`}
function teamBlock(){
 if(!p.team.length)return '';
 return `<section class="team"><h3>项目团队 <small>${p.team.length} 人 · 申报自述</small></h3>${p.team.map(t=>`<div class="person"><span class="avatar">${h(t.name?.slice(-2))}</span><div><strong>${h(t.name)}</strong>　${h(t.role)}${t.bio||t.education||t.awards?`<details><summary>背景与成果</summary>${[t.bio,t.education,t.awards].filter(Boolean).map(a=>'<p>'+h(a)+'</p>').join('')}</details>`:''}</div></div>`).join('')}</section>`
}
function demoButton(){
 if(!conf.experience||!owner()||!files.some(f=>f.kind==='bp')||closed())return ''
 return '<div class="dd-grant"><span><b>'+(p.simulated?'已模拟授权 · 学历、征信与无犯罪记录证明':'学历、征信与无犯罪记录证明')+'</b><small>仅演示，未授权真实查询，也不会计入项目初筛分。</small></span>'+button('demoGrant',p.simulated?'撤回模拟授权':'模拟授权')+'</div>'
}
function edit(){
 return `<section class="paper"><div class="row"><h2>${p.revision?'补充入港登记表':'入港申请登记表'}</h2>${badge(p)}</div>${p.request?'<p class="notice">中心反馈　'+h(p.request)+'</p>':''}
 <div id="serviceNodes"></div><form id="edit" novalidate><div class="drop"><strong>申报材料</strong><p>上传 BP 或登记表，自动提取并预填。公开检索只用通用技术词，正式提交后中心才能查看。</p>${uploadBox()}<div id="fileList">${fileList()}</div><div id="prefill"></div></div>
 <div id="demo-grant">${demoButton()}</div><div id="screening"></div>
 ${MoyanRegistration.form(p)}
 <details class="fold"><summary>补充信息 · 团队成员与市场</summary>${field('技术领域','field',p.field,'text','maxlength="120"')}<div id="members">${p.team.map(member).join('')}</div>${button('addMember',ico('add')+'添加成员','link')}${field('应用场景与市场依据','marketPlan',p.marketPlan,'area','maxlength="4000"')}</details>
 <div class="row foot"><span id="saved">仅本人可见</span><div>${button('save','保存草稿')}<button class="primary">核对并提交 ${ico('arrow')}</button></div></div></form></section>`
}
const publicTrial=location.hostname==='membrane.cvunicorn.com';
function uploadBox(){return `<div class="tools">${staff()?'<select id="kind" aria-label="交付物类型">'+opts({internal:'仅中心 · 跟进表与内部材料',tech:'交付给项目方 · 技术报告',market:'交付给项目方 · 市场报告'},reportKind)+'</select>':''}
 ${button('upload',ico('upload')+(staff()?'上传材料':'上传登记表或附件'))}<input hidden id="upload" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.docx,.xlsx,.pptx,.csv,.txt,.zip,.html,.htm,.eml,.json,.tsv,.md,.xml,.log" multiple></div>
 <div id="progress" hidden></div>`}
function fileList(){
 return files.map(f=>`<div class="file"><div>${ico('file')}<div><b>${h(f.name)}</b><small>${kindName[f.kind]} · ${f.rev>p.revision?'未提交':'第 '+f.rev+' 版'} · ${Math.ceil(f.size/1024)} KB</small></div></div><div>${button('source','阅读','link','data-id="'+f.id+'"')}${button('download',ico('download'),'bare','data-id="'+f.id+'" aria-label="下载原件"')}${f.rev>p.revision?button('removeFile','移除','link','data-id="'+f.id+'"'):''}</div></div>`).join('')
}
let publication=null;
async function openProject(id,section='',same=false){
 hideChat();
 const n=++view,card=!same&&all.find(x=>x.id===id);
 if(card){
   page='opening';p=null;dirty=false;sources=[];files=[];permits=[];turns=[];loaded='';
   main.innerHTML=`<section class="wrap" data-fast-open><div class="crumb">${button('home',ico('back')+(owner()?'我的项目':'返回项目'),'link')}</div><article class="paper project">${summary(card)}<div role="status" class="opening"><progress></progress> 正在同步最新记录</div></article></section>`;
   window.scrollTo(0,0)
 }
 let a;
 try{a=await api('projects/get',{id,workspace:true,analysis:!owner()})}catch(ex){
   if(n!==view)return;
   if(card){main.innerHTML='<div class="wrap"><p class="notice">'+h(ex.message)+'</p>'+button('home','返回项目')+'</div>'}
   else throw ex;
   return
 }
 if(n!==view)return;
 if(!a.files){
   const [b,v,g]=await Promise.all([api('files/list',{id}),...(a.project.revision&&u.role!=='expert'?[api('permits/list',{id}),api('portfolio/get',{id})]:[])]);
   if(n!==view)return;
   Object.assign(a,{files:b.files,permits:v?.items||[],publication:g?.item})
 }
 Workpaper.clear();p=a.project; if(a.paper)Workpaper.seed(p,a.paper); if(a.nodes)p.initialNodes=a.nodes; files=a.files;permits=a.permits;publication=a.publication;page='detail';loaded='';sources=[];dirty=false;
 if(!same){turns=[];window.scrollTo(0,0)}
 shell();tab=section||(editable()?'edit':'overview');draw()
}
function projectTabs(tabs,openPermit){
 const always=Object.keys(tabs).filter(key=>!owner()&&innerWidth>=1150||['edit','overview','archive','review','permit'].includes(key)||tab===key||key==='timeline'&&owner());
 const others=Object.keys(tabs).filter(key=>!always.includes(key));
 const row=k=>button('tab',h(tabs[k]),k===tab?'selected':'','data-key="'+k+'"');
 return '<nav class="tabs project-tabs">'+always.map(row).join('')+(others.length?'<details class="wp-more"><summary>更多 '+ico('down')+'</summary><div>'+others.map(row).join('')+'</div></details>':'')+'</nav>'
}
function markProjectUpdated(){
 if($('#new'))return;
 Workpaper.clear();
 const box=$('#paperwork')
 if(box)box.innerHTML='<p class="notice">资料或授权已更新。'+button('refreshDetail','查看最新版本','link')+'</p>';
 if(staff()&&$('[data-dd-panel]'))$('[data-dd-panel]').replaceChildren(document.createTextNode('项目已更新，请刷新后核对当前状态。'))
 $('.crumb')?.insertAdjacentHTML('beforeend','<button id="new" data-a="refreshDetail">有新记录 · 查看</button>')
}
function draw(){
 let openPermit=permits.some(a=>pendingCheck(a)&&a.state===(owner()?'requested':'granted'));
 let tabs={...(editable()?{edit:'填报材料'}:{overview:'项目进度'}),archive:'智能资料库',...(p.revision?{timeline:'沟通与记录'}:{}),...(!owner()?{review:'内部审核',report:'阶段报表'}:{}),...(staff()||(u.role==='expert'&&u.name.endsWith(' · 投资复核'))?{capital:'投后与 FA'}:{}),...(p.revision&&u.role!=='expert'?{permit:(owner()?'本人核验':'团队核验')+(openPermit?' · 待处理':''),public:'对外展示'}:{})};
 if(!tabs[tab])tab=Object.keys(tabs)[0];
 main.innerHTML=`<div class="wrap"><div class="row crumb">${button('home',ico('back')+(owner()?'我的项目':'返回看板'),'link')}<small>${p.revision?'第 '+p.revision+' 版 · ':''}${stamp(p.updatedAt)} 更新</small></div>
 ${tab!=='edit'?'<div class="project-heading"><h1 class="subject">'+h(p.title||'申报草稿')+'</h1>'+badge(p)+'</div>':''}
 ${projectTabs(tabs,openPermit)}<div id="section"></div></div>`;
 $('#section').innerHTML=({edit,overview,archive,timeline,review,permit,public:publish,report:()=>'<div id="paperwork"></div>',capital:()=>'<div id="paperwork"></div><div id="capital"></div>'})[tab]();
 if($('#paperwork'))Workpaper.mount();
 if(tab==='permit')syncPermits();
 if(tab==='capital')MoyanCapital.mount($('#capital'),p,api)
 if($('#serviceNodes')&&p.revision)MoyanNodes.mount($('#serviceNodes'),p,staff()&&!closed(),api);
 if($('#leads')&&!owner())MoyanLeads.mount($('#leads'),p,staff()&&!closed(),api,staff());
 if($('#screening')&&files.some(x=>x.kind==='bp'))MoyanScreen.load(p,false);
 if(tab==='archive')prepare().then(showProfile).catch(error)
 if(tab==='edit')MoyanRegistration.update($('#edit'));
 if(tab==='edit'&&files.length){const target=p;prepare().then(()=>{if(p===target&&tab==='edit'&&!busy&&!dirty)return fillDraft(false)}).catch(error)}
}
function compactProject(){
 return `<section class="project-path">${progress(p)}<div class="route-meta"><span>${h(p.org||p.owner)}</span><span>中心负责人　${h(p.manager||'待分配')}</span>${due(p)}${staff()&&!closed()?button('assign','安排工作','link'):''}</div></section>`
}
function overview(){
 let latest=[...p.events].reverse().find(e=>!e.internal&&(e.kind==='message'||(e.kind==='request'&&p.status==='returned')));
 return `${compactProject()}
 ${owner()?'<section class="paper wp-sheet"><div class="row"><h2>'+h(next(p))+'</h2>'+(!closed()?button('msg','联系中心','primary'):'')+'</div>'+hint(p)+'</section>':''}
 ${latest?'<p class="notice">'+h(latest.actor)+'　'+h(latest.text)+'</p>':''}
 <div id="demo-grant">${demoButton()}</div>${owner()?'':'<div id="paperwork"></div>'}<div id="serviceNodes"></div>${owner()?'<div id="screening"></div>':''}<section class="paper">${MoyanRegistration.summary(p)}<details class="fold"><summary>项目团队 · ${p.team.length} 人${u.role==='expert'?'':'　学历、征信与无犯罪记录证明'}</summary>${teamBlock()}<div id="teamRelations"></div>${Workpaper.teamChecks()}${u.role==='expert'?'':button('tab','查看核验进度','link','data-key="permit"')}</details><details class="fold"><summary>项目简介与验证需求</summary>${['org','summary','maturity','need','marketPlan'].map((k,i)=>p[k]?'<small>'+['申报机构','技术简介','技术阶段','验证需求','市场应用'][i]+'</small><p>'+h(p[k])+'</p>':'').join('')}</details>
 <details class="fold"><summary>报告与原件 · ${files.length}</summary>${fileList()||'暂未提交附件'}</details></section>`
}
function timeline(){
 return `<section class="paper"><div class="row"><h2>项目记录</h2><div>${button('history','历次申报')}${!closed()&&u.role!=='expert'?button('msg','发送消息','primary'):''}</div></div><ol class="history">${p.events.slice().reverse().map(e=>`<li><small>${stamp(e.at)}　${h(e.actor)} · ${roles[e.role]||'中心'}${e.internal?' · 内部':''}</small><p>${h(e.text)}</p></li>`).join('')}</ol></section>`
}
function review(){
 let active=!closed()&&p.status!=='returned',who=staff()?experts.find(x=>x.id===p.expertId)?.name:u.name;
 return `<div id="paperwork"></div><section class="paper"><div class="row"><h2>内部审核</h2><small>申请人不可见</small></div>
 <div class="lane">${['中心受理',who?who+' 复核':'中心复核','中心跟进'].map((x,i)=>'<span class="'+(i===(p.grade?2:1)?'on':'')+'">'+h(x)+'</span>').join(ico('arrow'))}</div>
 <h3>${h(p.advisory?(p.advised?'专项意见已送中心':'协审 · 请提交专项意见'):grades[p.grade]||'等待人工复核')}</h3><p>${p.grade?h(p.reviewer+' · '+p.review):p.status==='returned'?'等待补件后再复核':'请结合团队、技术和市场依据判断。服务跟进与投资决定分开。'}</p>
 <div id="leads"></div><div class="tools">${staff()&&!closed()?button('assign','设置经办与专家'):''}${active&&!p.advisory&&(!staff()||!p.expertId)?button('decide','编辑复核意见'):''}${active&&staff()&&p.grade?'':''}${active&&staff()?button('request','退回补件'):''}${!closed()?button('note',p.advisory?'记录补充意见':'内部意见'):''}${staff()&&!closed()?button('stop','终止服务','link warn'):''}</div>
 <details class="fold"><summary>内部流转记录</summary>${p.events.filter(e=>e.internal).reverse().map(e=>`<p><small>${stamp(e.at)} · ${h(e.actor)}</small><br>${h(e.text)}</p>`).join('')||'<p>尚无内部意见</p>'}</details></section>`
}
const categoryLabel={education:'学历零散查询',credit:'个人征信',criminal:'无犯罪记录'};
const permitStates={requested:'待本人确认',granted:'已同意 · 待核对',declined:'未同意',withdrawn:'已撤回',expired:'已到期',closed:'本轮已结束',seen:'人工核对一致',unverified:'暂未核实',mismatch:'有出入 · 待复核'};
const pendingCheck=a=>a.rev===p.revision&&['requested','granted','unverified'].includes(a.state)&&a.until*1000>Date.now();
let permitReading=false;
async function syncPermits(){
 if(permitReading||page!=='detail'||tab!=='permit'||!p?.revision||u.role==='expert'||document.hidden||dialog.matches(':modal'))return;
 const target=p;
 permitReading=true;
 try{
   const next=(await api('permits/list',{id:target.id})).items;
   if(p!==target||tab!=='permit'||dialog.matches(':modal')||JSON.stringify(next)===JSON.stringify(permits))return;
   permits=next;
   const label=owner()?'本人核验':'团队核验';
   const el=$('.project-tabs [data-key="permit"]');
   if(el)el.textContent=label+(permits.some(a=>pendingCheck(a)&&a.state===(owner()?'requested':'granted'))?' · 待处理':'');
   $('#section').innerHTML=permit()
 }catch(ex){if(p===target&&tab==='permit')say('未能同步核验状态，请稍后重试')}
 finally{permitReading=false}
}
window.addEventListener('focus',syncPermits);
function permit(){
 const active=['submitted','active'].includes(p.status)
 const request=staff()&&active&&!permits.some(t=>pendingCheck(t)&&t.category==='education')
 return `<section class="paper"><div class="row"><h2>${owner()?'本人核验':'团队核验'}</h2>${request?button('askPermit','申请核对学历','primary'):''}</div>
 <p>${owner()?'你只能授权核对本人的学历。':'申报人本人同意后，可到学信网逐份核对学历。'}授权限本版，有效期 7 天。证书编号和验证码只在学信网填写。</p>${Workpaper.teamChecks()}
 ${permits.map(a=>{
  const chsi=a.method==='chsi',arg='data-id="'+a.ticket+'"',can=active&&pendingCheck(a),name=chsi?'学信网 · 学历零散查询':categoryLabel[a.category]+' · 当面核对'
  return `<section class="ticket"><div class="row"><strong>${name} · ${h(a.person)}</strong><span>${permitStates[a.state]}</span></div>
 <p>${h(a.why)}</p><small>第 ${a.rev} 版 · 授权截至 ${stamp(a.until)}${a.checked?' · 记录于 '+stamp(a.checked):''}</small>
 ${a.state==='unverified'?'<p>材料可以继续评审。本项待核实，不推断学历有误。</p>':''}
 <div class="tools">${owner()&&can&&a.state==='requested'?button('grant','本人授权','primary',arg)+button('decline','不同意','',arg):''}
 ${staff()&&can&&a.state!=='requested'?(chsi?button('lookup','学信网零散查询 ↗','primary',arg):'')+button('confirm',chsi?'记录查询结果':'记录当面核对','',arg):''}
 ${owner()&&['granted','unverified','seen','mismatch'].includes(a.state)?button('withdraw','撤回授权','',arg):''}</div></section>`}).join('')}
 <details class="fold"><summary>核对方法</summary><p>由持证人现场提供姓名与学历证书编号，在学信网完成图片验证码等校验。无结果时可核对输入后再查。此入口仅核对学历，不核验学位。征信和无犯罪记录仅作模拟。</p>${staff()?DD.registry(true):''}</details></section>`
}
function publish(){
 if(p.stage!==5||p.status!=='completed')return '<section class="paper"><h2>尚未开放展示</h2><p>完成第五阶段验收后，由项目方提交授权公开稿，经中心审核后才会出现在项目集。验证资料和内部意见不公开。</p></section>';
 let v=publication||{},copy=v.state==='pending'||v.state==='live',items=copy?v.team:p.team;
 return `<section class="paper"><h2>对外展示</h2><p>${({live:'项目已在项目集中展示。',pending:'等待中心审核公开稿。',withdrawn:'项目已撤下。'})[v.state]||'本项目尚未公开。'}</p>
 ${owner()&&!copy?`<form id="publish">${field('展示名称','title',p.title,'text','required')}${field('领域','field',p.field,'text','required')}${field('公开简介','summary',p.summary.slice(0,200),'area','required')}<details class="fold"><summary>English · 英文版（选填）</summary>${field('Project','titleEn')}${field('Field','fieldEn')}${field('Summary','summaryEn','','area')}</details><strong>选择已获同意的团队成员</strong>${items.map((t,i)=>`<label class="tick"><input type="checkbox" name="person" value="${i}">${h(t.name)} · ${h(t.role)}</label>`).join('')}<label class="tick"><input type="checkbox" required>已核对公开稿并获所列成员同意，申请在项目集展示以上文字和勾选的姓名、分工。</label><button class="primary">提交公开稿</button></form>`:copy?`<h3>${h(v.title)}</h3><small>${h(v.field)}</small><p>${h(v.summary)}</p><p>${h([v.titleEn,v.fieldEn,v.summaryEn].filter(Boolean).join(" · "))}</p>${items.map(t=>'<p>'+h(t.name)+' · '+h(t.role)+'</p>').join('')}${staff()&&v.state==='pending'?button('release','审核并发布','primary'):''}${button('unpublish',v.state==='pending'?'撤回公开稿':'撤下展示')}`:''}</section>`
}

function archive(){
 return `<section class="paper"><div class="row"><h2>项目资料库</h2>${button('helper',ico('ask')+'问资料','primary')}</div>
 ${(editable()||(staff()&&!closed()))?uploadBox():''}<div id="fileList">${fileList()||'<p>还没有附件，可先就申报内容提问。</p>'}</div>
 <div id="profile"></div></section>${owner()?'':'<div id="paperwork"></div>'}`
}
async function indexFile(f){
 let cached=sources.find(x=>x.id===f.id);if(cached)return cached;
 const pid=p.id;let pages=(await api('files/pages',{id:pid,fid:f.id})).pages;
 if(p?.id!==pid)throw Error('项目已切换');let item={id:f.id,name:f.name,pages};
 if(!sources.some(a=>a.id===f.id))sources.push(item);return item
}
const labels={title:'项目名称',org:'申报机构',field:'领域',summary:'技术简介',need:'验证需求',marketPlan:'市场应用',maturity:'成熟度',team:'团队',trl:'成熟度',risks:'待核实项',equipment:'设备',metrics:'技术指标'};
async function prepare(){
 if(page==='brief'||!p)return;
 if(loaded===p.id)return;
 let pid=p.id;
 for(let i=0;i<files.length;i+=3){if(p?.id!==pid)return;await Promise.all(files.slice(i,i+3).map(indexFile))}if(p?.id!==pid)return;
 let lines=Object.keys(labels).filter(k=>k!=='team'&&p[k]).map(k=>labels[k]+'：'+p[k]);
 lines.push(...p.team.map(t=>'团队成员：'+t.name+'，分工：'+t.role+'，'+[t.bio,t.education,t.awards].filter(Boolean).join('，')));
 lines.push('当前阶段：'+p.stageName+'，'+status[p.status]+'。下一步：'+next(p)+'。负责人：'+(p.manager||'待分配')+'。'+(p.due?'截止日：'+p.due:''));
 sources=sources.filter(a=>a.id!=='project');sources.push({id:'project',name:'申报与进度',pages:lines.map((text,i)=>({page:i+1,text}))});
 loaded=pid
}
function cite(c,i){
 const file=sources.find(s=>s.id===c.id);
 return `<button type="button" class="citation" data-a="source" data-id="${h(c.id)}" data-num="${Number(c.page)||1}"><b>${i===undefined?'':'['+(i+1)+'] '}${h(file?.name)} · ${/\.pdf$/i.test(file?.name)?'第 '+c.page+' 页':'片段 '+c.page}</b><span>${h(c.quote)}</span></button>`
}
function docSources(){return sources.filter(a=>a.id!=='project')}
function showProfile(){
 if(!$('#profile'))return;let facts=Library.profile(docSources());
 $('#profile').innerHTML=MoyanGuide.projectHTML(p)+Object.entries(facts).filter(([k,v])=>v.length).map(([k,v])=>`<details class="fold"><summary>${labels[k]||h(k)} · ${v.length} 处线索</summary>${v.map(x=>cite(x)).join('')}</details>`).join('')
 MoyanGuide.bind()
}
async function fillDraft(auto){
 if(!$('#edit')||!files.length||!Library.prefill)return;
 let r=Library.prefill(docSources()),f=$('#edit'),filled=[];
 const reg=Library.registration(docSources());
 const explicit=Object.keys(reg.values);
 const extra=['field','marketPlan','team','org','title','maturity','summary','need'];r.values={...Object.fromEntries(Object.entries(r.values).filter(([k])=>extra.includes(k))),...reg.values};
 r.evidence=[...reg.evidence,...r.evidence.filter(x=>extra.includes(x.field)&&!explicit.includes(x.field))];
 if(auto){
  for(let [k,v] of Object.entries(r.values)){
    if(!v||k==='team'||MoyanRegistration.isExempt(f,k))continue;
    let inp=f.elements.namedItem(k);
      const inherited=k==='org'&&!p.revision&&inp?.value===u.profile?.org&&p.org===u.profile.org&&explicit.includes(k)&&!dirty;
      if(inp&&(!inp.value.trim()||inherited)){inp.value=v;filled.push(MoyanRegistration.names[k]||labels[k])}
  }
  let members=readDraft().team;
  if(r.values.team?.length&&(!members.length||(members.length===1&&members[0].name===(u.profile?.name??u.name)&&members[0].role===(u.profile?.job||'申报联系人')&&!members[0].education&&!members[0].bio&&!members[0].awards))){
   $('#members').innerHTML=r.values.team.map(member).join('');filled.push('团队')
  }
  if(filled.length)dirty=true
 }
 $('#prefill').innerHTML=(filled.length?'<p class="notice">已根据原件起草 '+filled.join('、')+'。请核对后提交。</p>':'')+(r.evidence.length?`<details class="fold"><summary>填表依据 · ${r.evidence.length} 处</summary>${r.evidence.map(a=>'<small>'+h(MoyanRegistration.names[a.field]||labels[a.field])+'</small>'+cite(a)).join('')}</details>`:'')+button('fill','根据原件补全空白项','link');
 MoyanRegistration.update(f);
 if(auto&&!filled.length&&r.evidence.length)say('已保留已有内容，没有可直接补全的新字段')
}
function readDraft(){
 const f=$('#edit'),d={};for(let k of ['title','org','summary','field','maturity','marketPlan','need'])d[k]=f.elements.namedItem(k).value.trim();
 d.registration=MoyanRegistration.read(f);if(d.registration.noCompany)d.org='';
 d.team=$$('.member',f).map(m=>Object.fromEntries($$('input,textarea',m).map(v=>[v.name,v.value.trim()])));return d
}
async function save(confirmed=false){
 const draft=readDraft();draft.registration.confirmed=confirmed;
 let r=await api('projects/save',{...draft,id:p.id,version:p.version});p=r.project;dirty=false;loaded='';
 $('#saved').textContent='草稿已保存 · '+stamp(p.updatedAt)
}
async function upload(input){
 const list=Array.from(input.files), prog=$('#progress');input.value='';if(!list.length)return;
 let kind=$('#kind')?.value||'bp';
 if(staff()&&kind!=='internal'&&!I18n.confirm('这份'+kindName[kind]+'将直接提供给申报人。确认上传已审核的版本？'))return;
 let bad=[],lastProgress,analyze=false,discovery=false,uploadedFiles;reportKind=kind;busy++;
 try{
 for(let [i,file] of list.entries())try{
 const {r,res,set}=await MoyanTransfer.upload(prog,file,i,list.length,{id:p.id,version:p.version,kind});
 uploadedFiles=res.files;lastProgress=set;discovery=discovery||res.discovery;
 if(staff()){if(res.version)p.version=res.version;Workpaper.clear()}
 if(!sources.some(a=>a.id===res.id))sources.push({id:res.id,name:file.name,pages:r.pages});
 if(res.duplicate)bad.push(file.name+' 已存在，未重复保存');
 let check=r.pages.filter(x=>!x.text.trim()||/低|未识别|空白/.test(x.status));
 if(check.length)bad.push(file.name+' 第 '+check.map(x=>x.page).join('、')+' 页需要核对原件');
 }catch(e){bad.push(file.name+' · '+e.message)}
 files=(!bad.length&&uploadedFiles)||(await api('files/list',{id:p.id})).files;$('#fileList').innerHTML=fileList();loaded='';await prepare();
 if(tab==='edit'){await fillDraft(true);if(dirty)await save();else p=(await api('projects/get',{id:p.id})).project;if($('#demo-grant'))$('#demo-grant').innerHTML=demoButton();analyze=files.some(x=>x.kind==='bp')}else{showProfile();if(staff())Workpaper.mount()}
 if(lastProgress){lastProgress(3,1,ct('保存完成','Saved'));await new Promise(resolve=>setTimeout(resolve,500))}
 if(bad.length)popup('请核对以下附件',bad.map(x=>'<p>'+h(x)+'</p>').join('')+button('close','返回项目','primary'));
 else say('已保存 '+list.length+' 件材料'+(discovery?' · 已安排后台深研，可离开本页':''))
 }finally{busy--;prog.hidden=true}
 if(analyze)MoyanScreen.load(p,true)
}
async function rawFile(f){return MoyanTransfer.download(p.id,f)}
async function readSource(id,num){
 let f=files.find(a=>a.id===id),src=f?await indexFile(f):sources.find(a=>a.id===id);
 if(!src)return;if(dialog.open)dialog.close();
 let pg=src.pages.find(a=>a.page===num)||src.pages[0];if(!pg)return;
 popup(src.name,`<div class="row"><select id="pages" aria-label="选择页面" data-id="${h(id)}">${src.pages.map(a=>'<option value="'+a.page+'" '+(pg===a?'selected':'')+'>'+(/\.pdf$/i.test(src.name)?'第 '+a.page+' 页':'片段 '+a.page)+'</option>').join('')}</select>${f?button('download','原件'+ico('download'),'','data-id="'+id+'"'):''}</div><small>${h(pg.status||'检索文本')}</small><div id="original"></div><p class="pre">${h(pg.text||'本页未识别到文字，请查看原件。')}</p>${turns.length?button('helper','回到对话','link'):''}`);
 let dest=$('#original');
 if(f&&/\.pdf$/i.test(src.name)){
  let pdfjs=await import('/pdf.min.mjs');pdfjs.GlobalWorkerOptions.workerSrc='/pdf.worker.min.mjs';
  let pdf=await pdfjs.getDocument({data:await (await rawFile(f)).arrayBuffer(),isEvalSupported:false,maxImageSize:32000000}).promise;
  try{let doc=await pdf.getPage(pg.page),v=doc.getViewport({scale:1}),vp=doc.getViewport({scale:Math.min(1240/v.width,1900/v.height)}),can=document.createElement('canvas');can.width=vp.width;can.height=vp.height;await doc.render({canvasContext:can.getContext('2d'),viewport:vp}).promise;dest.appendChild(can)}finally{await pdf.destroy()}
 }else if(f&&/\.(png|jpeg|jpg|webp)$/i.test(f.name)){
  let blob=await rawFile(f);if(dest.isConnected){let img=new Image();img.src=temporaryURL=URL.createObjectURL(blob);img.alt=f.name;dest.appendChild(img)}
 }
}
function hideChat(){
 if(dialog.open&&dialog.querySelector('#ask'))dialog.close()
}
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&dialog.open&&dialog.querySelector('#ask')){
   e.preventDefault();hideChat()
 }
});
function resizeChat(){
 if(!dialog.open||!$('#ask'))return;
 dialog.style.setProperty('--chat-height',(window.visualViewport?.height||window.innerHeight)+'px');
 dialog.style.setProperty('--chat-top',(window.visualViewport?.offsetTop||0)+'px');
}
window.visualViewport?.addEventListener('resize',resizeChat);
window.visualViewport?.addEventListener('scroll',resizeChat);
const ct=(zh,en)=>I18n.en()?en:zh;
function canChat(){return !!(u?conf.cloud:conf.guestCloud)}
async function helper(){
 if(dialog.open&&$('#ask')){hideChat();return}
 if(dialog.open)dialog.close();
 if(p)await prepare();else if(page!=='brief'&&page!=='packet')sources=[];
 if((p||page==='brief'||page==='packet')&&!turns.length)turns=(await api('recall',{id:p?.id||(page==='packet'?'packet':'internal')})).turns;
 const connected=canChat(),internal=page==='brief'||page==='packet';
 const prompts=p?[ct('团队有哪些成员？','Who is on the team?'),ct('如何设计对照实验？','How should we design a control?'),ct('下一步是什么？','What is next?')]:[ct('怎么申报项目？','How do I apply?'),ct('纳滤和超滤有什么区别？','How do NF and UF differ?')];
 const choice=p||internal?'<select id="qaScope" aria-label="'+ct('问答范围','Question scope')+'">'+(p?'<option value="auto">'+ct('自动选择','Auto')+'</option>':'')+'<option value="local">'+ct('只查资料','Local only')+'</option><option value="general">'+ct('开放问答','General')+'</option></select>':'';
 popup(ct('膜研助手','Moyan'),'<div class="chat-meta">'+choice+'<span>'+(connected?ct('在线问答','Online Q&A'):ct('本地问答','Offline Q&A'))+'</span>'+button('clearChat',ct('清空','Clear'),'link')+'</div><div id="chat" role="log" aria-live="polite"></div><div class="tools prompts">'+prompts.map(s=>button('prompt',h(s),'link')).join('')+(tab==='edit'&&p?button('fill',ct('帮我填表','Autofill'),'link'):'')+'</div><form id="ask" class="chatbar"><input name="question" aria-label="'+ct('提问','Ask')+'" required maxlength="600" autocomplete="off" placeholder="'+ct('问点什么…','Ask anything…')+'"><button class="primary">'+ct('发送','Send')+'</button></form>',true);
 renderChat();resizeChat();if(innerWidth>620)$('#ask input').focus();
}
function renderChat(){
 const chat=$('#chat');if(!chat)return;
 const rich=s=>h(s).replace(/\b(?:deep[ -]?seek(?:[- ](?:v|r)\d[\w.-]*)?|gonka[ -]?router)\b/gi,ct('膜研助手','Moyan')).replace(/\*\*([^*\n]{1,160})\*\*/g,'<strong>$1</strong>').replace(/^#{1,4}\s+(.+)$/gm,'<strong>$1</strong>');
 chat.innerHTML=turns.map(t=>'<p class="asked">'+h(t.q)+'</p><div class="qa-response"><small>'+h(t.cloud?ct('膜研助手','Moyan'):t.label||ct('本机资料','Local materials'))+'</small><p class="pre">'+rich(t.a)+'</p>'+
    (t.ref?MoyanGuide.ref(MoyanGuide.find(t.q)):'')+(t.c?.length?'<details><summary>'+ct('查看原页','Source pages')+' · '+t.c.length+'</summary>'+t.c.map(cite).join('')+'</details>':'')+'</div>').join('')||
    '<div class="m-welcome"><b>'+h(p?.title||ct('想先了解什么？','What would you like to explore?'))+'</b><p>'+(canChat()?ct('可以问申报、技术或其他话题。开放问答只发送问题和最近两轮在线对话，请别输入隐私或商业秘密。','Ask about the application, technology or any other topic. Only the question and two recent online exchanges are shared. Keep sensitive details out of chat.'):ct('当前为离线问答，可查看下方指南。','Offline mode. Browse the guides below.'))+'</p>'+MoyanGuide.shelf()+'</div>';
 if(!turns.length)MoyanGuide.bind();
 chat.scrollTop=turns.length?chat.scrollHeight:0;
}
function chatFailure(ex){
 const labels={
  slow:['在线回答等待超时','Answer timed out'],
  connection:['中心暂时连不上问答服务','The center could not reach the assistant'],
  config:['在线问答授权需检查','Assistant access needs attention'],
  credit:['在线问答额度不足','Online credit exhausted'],
  busy:['在线问答服务繁忙','The assistant is busy'],
  empty:['在线服务没有返回正文','No answer was returned'],
  provider:['在线服务未能完成回答','Could not complete the answer'],
  format:['在线回复暂时无法读取','The response could not be read'],
  limit:['问答次数达到上限','Usage limit reached'],
  gone:['回答已过期或未送达','Request expired or not delivered'],
  relay:['与中心的连接中断','Connection to the center interrupted']
 };
 const key=ex.reason||(/429|上限/.test(ex.message)?'limit':ex.transient?'relay':'');
 return labels[key]?ct(...labels[key]):ct('在线问答暂不可用','Online assistant unavailable')
}
async function onlineAnswer(payload,current,turn){
 if(!conf.chatJobs)return api('ask',payload);
 const chatId=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
 const read={id:payload.id,engine:'cloud',chatId,poll:true};
 const started=Date.now();
 let failures=0;
 // Only the first post contains a question. Never resubmit it after a lost response.
 let data={...payload,chatId};
 while(current()){
  let status;
  try{
   const r=await api('ask',data);
   if(!r.pending)return r;
   failures=0;
   status=ct('正在生成回答，请稍候…','Preparing your answer…');
  }catch(ex){
   if(!ex.transient||ex.reason&&ex.reason!=='relay'||++failures>2)throw ex;
   status=ct('正在重新连接，取回这次回答…','Reconnecting to retrieve your answer…');
  }
  if(!current())return;
  if(Date.now()-started>85000)throw Object.assign(Error('timeout'),{reason:'slow'});
  if(turn.a!==status){turn.a=status;renderChat()}
  data=read;
  await new Promise(resolve=>setTimeout(resolve,failures?1100:550));
 }
}
async function ask(q){
 q=q.trim();if(!q)return;
 const mine=p?.id, subject=u?.id, session=turns;
 const local=MoyanGuide.local(q,$('#qaScope')?.value||'auto');
 const history=session.filter(x=>x.cloud).slice(-2).flatMap(x=>[{role:'user',content:x.q},{role:'assistant',content:x.a.slice(0,440)}]);
 const t={q,a:ct('正在回答…','Thinking…'),label:ct('正在处理','Working'),c:[]};
 session.push(t);renderChat();
 if(local)Object.assign(t,local,{label:ct('项目资料 · 本机','Project · Local')})
 else {
   const ready=MoyanGuide.ready()
   try{
     if(!canChat()){
       if(conf.offline){
         const fresh=await api('auth/me')
         if(!fresh.user&&!fresh.offline)conf=fresh
       }
       if(!canChat())throw Error(ct('在线助手暂不可用','Online assistant unavailable'))
     }
     const current=()=>!invalidated&&session===turns&&mine===p?.id&&subject===u?.id;
     const res=await onlineAnswer({id:mine||'general',question:q,engine:'cloud',history},current,t);
     if(!current())return;
     if(!res.answer?.trim()||res.engine!=='cloud')throw Error(ct('在线模型没有返回正文','No model answer received'))
     t.a=res.answer;t.cloud=true;t.ref=true
   }catch(ex){
     await ready
     const row=MoyanGuide.find(q)
     const cause=chatFailure(ex)
     t.label=cause+(row?ct(' · 本机问答',' · Local Q&A'):'')
     t.a=row?ct(row.answer,row.english):ct('暂时无法取得在线回复。请稍后重试，或清空对话后浏览常见问答。','Please try again later, or clear the conversation and browse the questions.')
     t.ref=!!row
   }
 }
 if(session!==turns||mine!==p?.id||subject!==u?.id)return;
 renderChat();
 if(mine)await api('remember',{id:mine,turns:turns.slice(-12)});
}
async function brief(){
 let res=await api('brief');page='brief';p=null;tab='';files=[];turns=[];sources=res.sources;shell();
 main.innerHTML=`<div class="wrap"><div class="row title"><h1>内部知识库</h1>${button('helper',ico('ask')+'提问','primary')}</div><p>中心内部工作依据。以下为对话与会议摘编，保留时间定位。</p>${sources.map(s=>`<section class="paper"><h2>${h(s.name)}</h2>${s.pages.map(pg=>'<p>'+h(pg.text)+'</p>').join('')}</section>`).join('')}</div>`
}

function formPopup(title,action,fields,label='确认',extra=''){
 popup(title,`<form data-op="${action}" id="action" ${extra}>${fields}<div class="end">${button('close','取消')}<button class="primary">${label}</button></div></form>`)
}
function arrange(advance){
 const stage=p.stage+(advance?1:0),inSeven=new Date(Date.now()+7*864e5+8*36e5).toISOString().slice(0,10);
 const draft=Workpaper.current()?.drafts;
 let fields=stage>5?'':`<small>以下安排会同步给申请人，内容和建议日期均可修改。</small><div class="grid">${field('中心负责人','manager',p.manager||u.name)}${field('计划完成日','due',advance?inSeven:p.due||inSeven,'date')}</div>${field('当前节点','node',(!advance&&p.node)||stages[stage-1])}${field('下一步','next',(!advance&&p.next)||(advance?draft?.advance:draft?.next)||stagesNext[stage-1],'area')}`;
 if(advance)fields+=field('给团队的说明（选填）','text',stage>5?'本次验证服务已完成，报告可在项目资料库查看。':draft?.advance||stagesNext[stage-1],'area');
 else fields+='<div class="grid">'+choose('技术报告','tech',reports,p.tech)+choose('市场报告','market',reports,p.market)+'</div><hr>'+choose('主审人 · 负责评级','expertId',{'':'中心自行复核',...Object.fromEntries(experts.map(a=>[a.id,a.name]))},p.expertId)+choose('协审人 · 仅提交专项意见','coExpertId',{'':'暂不安排',...Object.fromEntries(experts.map(a=>[a.id,a.name]))},p.coExpertId||'')+'<small>改派将收回旧专家的访问权限，并要求重新复核。交付前请在资料库上传报告。</small>';
 formPopup(!advance?'安排工作':stage===6?'确认服务办结':'进入'+stages[stage-1],advance?'advance':'update',fields,advance?'确认推进':'保存并通知')
}
function safeLeave(){if(!MoyanNodes.canLeave())return false;return !dirty||I18n.confirm('有尚未保存的内容。确认放弃这些修改？')}
async function run(a,b){
 const id=b.dataset.id;
 if(a==='privacy')return showPrivacy();
 if(a==='support')return contactPrivacy();
 if(a==='privacyApply'){await api('auth/support',{request:true});return contactPrivacy()}
 if(a==='revoke'){
  if(!I18n.confirm('撤回后将删除本人的手机账号、体验项目和附件，并立即退出。确认删除？'))return;
  await api('auth/withdraw',{confirm:true});reset();return
 }
 if(a==='basics')return basics();
 if(a==='skip')return hideBasics();
 if(a==='publicHome'&&safeLeave())return showcase();
 if(a==='desk'&&staff()){
  if(page==='home'&&b.classList.contains('selected'))return;
  if(!safeLeave())return;
  if(page!=='home'){view++;await home()}
  Workpaper.switchDesk(id);return
 }
 if(a==='retryPaper')return Workpaper.mount();
 if(a==='evidence')return Workpaper.evidence(id);
 if(a==='ballot')return Workpaper.ballot(await Workpaper.load());
 if(a==='paperExport'){
  if(staff())return ReviewDesk.pdf(p);
  const project=p,x=await Workpaper.load();
  const blob=await ScreenPDF.create({title:p.title,subtitle:'阶段报表 · 第 '+p.revision+' 版 · 内部复核稿',visual:Exhibits.report(x),sections:Workpaper.exportRows(x)});
  if(p!==project||$('#new'))return;
  const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='Review-'+project.id+'.pdf';link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);return
 }
 if(a==='financeMemo')return formPopup('资金与市场意见','note',field('内部意见','text',(await Workpaper.load()).drafts.finance,'area','required maxlength="4000"'),'提交意见');
 if(a==='filter'){topic=id;$('#topic').value=id;return renderList()}
 if(a==='reconnect'){location.hash=$('#auth').dataset.mode;location.reload();return}
 if(a==='language')return I18n.toggle();
 if(a==='close'){dialog.close();return}
 if(a==='helper')return helper();if(a==='clearChat'){turns=[];if(p||page==='brief'||page==='packet')await api('remember',{id:p?.id||(page==='packet'?'packet':'internal'),turns:[]});return renderChat()}
 if(a==='prompt'){const f=$('#ask');f.elements.question.value=b.textContent;f.requestSubmit();return}
 if(a==='demoGrant'&&owner()){
   const selected=p.id,grant=!p.simulated
   const result=await api('projects/simulate',{id:selected,version:p.version,grant})
   if(p?.id!==selected)return
   p.simulated=result.simulated
   if($('#demo-grant'))$('#demo-grant').innerHTML=demoButton()
   say(p.simulated?'模拟授权完成。没有发起真实查询。':'已撤回模拟授权。')
   return
 }
 if(a==='source')return readSource(id,Number(b.dataset.num));
 if(a==='download'){let f=files.find(x=>x.id===id),link=document.createElement('a');link.href=URL.createObjectURL(await rawFile(f));link.download=f.name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);return}
 if(page==='login'){
  let mode=$('#auth').dataset.mode;
  if(b.getAttribute('aria-pressed')==='true')return;
  if(a==='passwordOption'){
   const box=$('#newPasswordField'), pass=$('input',box);
   box.hidden=!box.hidden;pass.disabled=box.hidden;b.setAttribute('aria-expanded',String(!box.hidden));
   if(box.hidden)pass.value='';else pass.focus();
   return
  }
  if(a==='send'){
  if(!agreed())return;
  let input=$('#auth input[name=phone]');input.value=input.value.trim().replace(/^[+]86 ?/,'');
  if(!input.reportValidity())return;
  const r=await api('auth/send',{phone:input.value,purpose:mode==='register'?'register':'login',...approval()});
  smsCooldownUntil=Date.now()+(r.retryAfter||60)*1000;updateSmsControl();say('请查看手机验证码');$('#auth [name=code]')?.focus();return}
  if(a==='showcase')return showcase();
  return login(a)
 }
 if(['home','logout','tab','brief','refreshDetail','reviewTab'].includes(a)&&!safeLeave())return;
 if(a==='packet'&&safeLeave()){filterDocs=null;return contest()}
 if(a==='caseDocs'){$('#qDocs').value='';packetRows(packet.cases.find(c=>c.id===id)||null);$('#packetList').scrollIntoView();return}
 if(a==='home'){view++;return home()}
 if(a==='brief')return brief();
 if(a==='create'){let d=await api('projects/create',u.profile?.org?{org:u.profile.org}:{});return openProject(d.project.id)}
 if(a==='logout'){await api('auth/logout');reset();return}
 if(a==='open'){openProject(id,b.dataset.tab).catch(error);return}
 if(a==='refreshDetail')return openProject(p.id,tab,true);
 if(a==='tab'||a==='reviewTab'){
  if(a==='tab'&&b.dataset.research&&staff())ReviewDesk.focus(p,Number(b.dataset.research));
  if(dirty||$('#new'))await openProject(p.id,a==='tab'?b.dataset.key:'review',true);
  else{tab=a==='tab'?b.dataset.key:'review';draw()}return
 }
 if(a==='addMember'){$('#members').insertAdjacentHTML('beforeend',member());$$('.member input').at(-5)?.focus();dirty=true;return}
 if(a==='removeMember'){b.closest('.member').remove();dirty=true;return}
 if(a==='save'){await save();say('已保存，只对你可见');return}
 if(a==='fill'){if(dialog.open)dialog.close();if(!files.length){$('#upload').click();return}await prepare();return fillDraft(true)}
 if(a==='upload'){$('#upload').click();return}
 if(a==='removeFile'){if(!I18n.confirm('从本次草稿移除此附件？已填写的内容将保留。'))return;await api('files/remove',{id:p.id,fid:id});MoyanScreen.clear();files=files.filter(x=>x.id!==id);loaded='';sources=[];turns=[];$('#fileList').innerHTML=fileList();p.simulated=false;if($('#demo-grant'))$('#demo-grant').innerHTML=demoButton();if($('#prefill'))$('#prefill').innerHTML='';return}
 if(!owner()&&['assign','advance','note','decide','request'].includes(a)&&!Workpaper.current())await Workpaper.load();
 if(a==='assign'||a==='advance')return arrange(a==='advance');
 const draft=Workpaper.current()?.drafts;
 if(a==='decide')return formPopup('人工复核 · 第 '+p.revision+' 版','review',choose('复核建议','grade',{'':'请选择结论',...grades},p.grade||draft?.grade)+field('请说明依据与待确认项','text',p.review||draft?.review||'','area','required')+'<small>仅中心和获派复核人可见，投资和扶持须另行决策。</small>','提交中心');
 if(['msg','request','note','stop'].includes(a)){
  let label={msg:owner()?'发给验证中心':'发给 '+p.owner,request:'请团队补充什么？',note:'记录内部意见',stop:'终止原因'}[a];
  return formPopup(label,a==='msg'?'message':a,field(a==='note'?'申请人不可见':'申请人和中心均可见','text',draft?.[a]||'','area','required maxlength="4000"'),a==='stop'?'终止服务':a==='request'?'确认退回':'提交')
 }
 if(a==='history'){
  let d=await api('projects/revisions',{id:p.id});popup('历次申报',d.revisions.map(r=>`<details class="fold"><summary>第 ${r.revision} 版 · ${stamp(r.at)}</summary><h3>${h(r.title)}</h3><p>${h(r.team.map(x=>x.name+' · '+x.role).join('、'))}</p>${['org','field','summary','need','maturity','marketPlan'].map(k=>r[k]?'<p>'+h(r[k])+'</p>':'').join('')}</details>`).join(''));return
 }
 if(a==='askPermit')return formPopup('申请学信网学历零散查询','permit-request','<input type="hidden" name="category" value="education"><input type="hidden" name="method" value="chsi">'+field('用途','why','核对申报人本人所述学历与学信网记录是否一致。','area','required maxlength="200"')+'<small>仅向项目申报人本人发出。核对结果不自动改变评分。</small>','发送申请');
 if(a==='lookup'){
   const target=window.open('about:blank','_blank')
   if(target)target.opener=null
   try{
     const r=await api('permits/lookup',{id:p.id,ticket:id})
     if(r.url!=='https://www.chsi.com.cn/xlcx/lscx/query.do')throw Error('请稍后重试')
     if(target&&!target.closed){
       target.document.head.innerHTML='<meta name="referrer" content="no-referrer">'
       target.location.replace(r.url)
     }else popup('学历零散查询','<p>请在学信网输入姓名、学历证书编号并完成验证码。</p><a href="'+r.url+'" target="_blank" rel="noopener noreferrer">打开学信网 ↗</a>')
   }catch(ex){target?.close();throw ex}
   return
 }
 if(a==='grant'||a==='confirm'){
   const v=permits.find(x=>x.ticket===id),grant=a==='grant',chsi=v.method==='chsi'
   const statement=chsi?'我为持证人本人，同意中心经办人在上述期限和用途内，使用本人当面提供的姓名、学历证书编号在学信网进行学历零散查询。':'我为申请人本人，同意按上述用途当面出示并核对。'
   const consent=field('输入本人姓名','person','','text','required')+'<label class="tick"><input required name="own" type="checkbox">'+statement+'</label>'
   const record='<label>核对结果<select required name="result"><option value="">请选择实际结果</option>'+(chsi?'<option value="unverified">暂未核实，继续评审</option>':'')+'<option value="seen">核对一致</option><option value="mismatch">有出入，需复核</option></select></label><label class="tick"><input required name="manual" type="checkbox">我确认已按实际情况记录，未取得结果时不判定一致或有出入。</label>'
   formPopup(grant?'本人单项授权':'记录人工核对','permit-'+a,`<p>${h(v.person)} · ${chsi?'学信网学历零散查询':categoryLabel[v.category]+' · 当面核对'}</p><p>${h(v.why)}</p><p>授权截至 ${stamp(v.until)}，可随时撤回。膜研只留核对记录。</p>`+(chsi?'<input type="hidden" name="method" value="chsi">':'')+(grant?consent:record),grant?'本人同意':'保存记录','data-ticket="'+id+'"');return
 }
 if(a==='decline'||a==='withdraw'){
 if(I18n.confirm('确认'+I18n.original(b)+'？')){await api('permits/'+a,{id:p.id,ticket:id});await openProject(p.id,tab,true)}return
 }
 if(a==='unpublish'||a==='release'){
 if(I18n.confirm(a==='release'?'已确认内容适宜公开，并核对授权范围？':'确定撤下这份公开稿？')){await api('portfolio/'+(a==='release'?'publish':'withdraw'),{id:p.id,version:publication.version});await openProject(p.id,tab,true)}return
 }
 if(a==='invite')formPopup('邀请内部人员','invite',choose('岗位','specialty',{技术专家:'技术专家',产业专家:'产业专家',投资复核:'投资复核'})+field('姓名','name','','text','required maxlength="30"')+'<small>仅限指定账号。邀请码单次有效，24 小时内交给本人自行设置密码。</small>','创建邀请')
}
async function submit(f){
 let data=formData(f);
 if(f.matches('.support-form')){await api('auth/support',{uid:f.dataset.id,reply:data.reply});dialog.close();say('已保存');return}
 if(f.id==='personal'){
  const r=await api('auth/profile',data);u=r.user;hideBasics();shell();say('已保存');return
 }
 if(f.id==='auth'){
 let mode=f.dataset.mode,op=mode==='setup'?'setup':f.dataset.phone==='true'?'auth/phone':'auth/login';
 if(mode==='experience'){data.experienceAccess=true;data.rememberDemo=data.rememberDemo==='on'}
 if(op==='auth/phone'){
  if(!agreed())return;
  data.intent=mode==='register'?'register':'login';
  data.phone=data.phone.trim().replace(/^[+]86 ?/,'');
  Object.assign(data,approval())
 }
 if(mode==='setup')data.key=setup;
 if(data.invite){op='accept'}
 let r=await api(op,data);u=r.user;identitySync?.postMessage('changed');turns=[];sources=[];shell();return home()
 }
 if(f.id==='ask'){f.reset();return ask(data.question)}
 if(f.id==='edit'){
 if(!MoyanRegistration.validate(f)){$('#toast').dataset.validation='1';return}
 if(!files.some(x=>x.kind==='bp')){say('请上传登记表所列的申报材料。');$('[data-a=upload]',f).focus();return}
 if(dirty)await save();
 formPopup('核对并提交','submit',`<p><b>${h(p.title)}</b></p><p>${h(p.registration.noCompany?'暂无设立公司':p.org)} · ${h(p.registration.author)}</p><p>${files.filter(x=>x.kind==='bp').length} 件申报附件。提交后中心和获派专家可查看申报内容，访客不可见。</p>`+(p.revision?field('本次补充内容','text','','area'):'')+'<label class="tick"><input type="checkbox" required>我确认填报内容真实、完整，随附材料与清单相符，同意中心就本项目开展资料核验。</label>','确认提交');return
 }
 if(f.id==='publish'){
 data.team=$$('input[name=person]:checked',f).map(x=>({name:p.team[+x.value].name,role:p.team[+x.value].role}));delete data.person;
 await api('portfolio/propose',{...data,consent:true,id:p.id});return openProject(p.id,tab,true)
 }
 if(f.id==='action'){
 let op=f.dataset.op;
 if(op==='ballot'){
   const x=Workpaper.current();if(!x)return;
   data={scores:Object.fromEntries(x.rubric.items.map(i=>[i.key,Number(data[i.key])])),note:data.note,independent:data.independent==='on'}
 }
 if(op==='submit'){if(!$('input[type=checkbox]',f)?.checked)return;data.confirmSaved=true}
 if(op==='invite'){let r=await api('invite',data);popup('请私下交给受邀人','<p>请私下发送激活地址和一次性激活码。</p><p>'+h(location.origin+'/#activate')+'</p><code>'+h(r.code)+'</code>');return}
 if(op.startsWith('permit-')){
 for(let k of ['manual','investment','own','basis'])data[k]=!!data[k];
 await api('permits/'+op.slice(7),{id:p.id,ticket:f.dataset.ticket,...data})
 }else await api('projects/'+op,{id:p.id,version:p.version,...data});
 dialog.close();await openProject(p.id,op==='submit'?'overview':op==='request'?'timeline':op==='message'?'timeline':op==='update'?'overview':tab,true);
 say(({submit:'已提交至验证中心',review:'复核意见已送达中心',request:'补件要求已送达项目方',message:'消息已发送'})[op]||'已保存')
 }
}
async function withBusy(b,fn){
 if(busy){
  if(b?.dataset?.a==='helper'){
   const old=view;for(let i=0;busy&&i<50;i++)await new Promise(r=>setTimeout(r,60));
   if(busy||dialog.open||!b.isConnected||old!==view)return
  }else return
 }
 busy++;let btn=b?.matches('button')?b:$('button:not([type=button])',b||document);
 if(btn)btn.disabled=true;
 try{await fn()}catch(ex){error(ex)}finally{busy--;if(btn&&!btn.dataset.hold)btn.disabled=false}
}
document.addEventListener('click',e=>{if(!e.target.closest('.wp-more'))$('.wp-more[open]')?.removeAttribute('open');let b=e.target.closest('[data-a]');if(b){e.preventDefault();withBusy(b,()=>run(b.dataset.a,b))}});
document.addEventListener('click',e=>{
 if(e.target.closest('#auth[data-phone=true] .primary')&&!agreed())e.preventDefault()
},true);
document.addEventListener('submit',async e=>{
 e.preventDefault();
 const f=e.target;
 if(f.id!=='ask')return withBusy(f,()=>submit(f));
 const send=f.querySelector('button');
 if(send.disabled)return;
 send.disabled=true;
 try{await submit(f)}catch(ex){if(f.isConnected)error(ex)}finally{send.disabled=false}
});
document.addEventListener('input',e=>{
 if(e.target.id==='qDocs')packetRows();
 if(e.target.id==='find'){search=e.target.value;renderList()}
 if(e.target.closest('#edit')){if($('#toast')?.dataset.validation){$('#toast').classList.remove('show');delete $('#toast').dataset.validation}if(e.target.name==='creditCode')e.target.value=e.target.value.toUpperCase();MoyanRegistration.update($('#edit'));dirty=true;$('#saved').textContent='尚未保存'}
});
document.addEventListener('change',e=>{
 let el=e.target;
 if(el.closest('.consent-group')){
   el.removeAttribute('aria-invalid');el.closest('.consent-line').classList.remove('missing');$('#consentProblem').hidden=true
 }
 if(el.id==='pages')readSource(el.dataset.id,Number(el.value)).catch(error);
 if(el.id==='topic'){topic=el.value;renderList()}
 if(el.id==='upload'&&!busy)upload(el).catch(error);
});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
async function showcase(){
 ResearchInbox.clear();
 hideChat();

 page='public';p=null;tab='';turns=[];sources=[];dirty=false;view++;$('#assistant')?.remove();
 const r=await api('portfolio/list');window.showPortfolio({items:r.items,signed:!!u,login:()=>u?home().catch(error):login(),register:()=>login('register'),staffAccess:()=>login('staff'),help:()=>helper().catch(error)})
}
async function contest(){
 if(!staff()||!conf.local)return;
 if(!packet){say('正在核验本机比赛原包…');packet=await api('packet')}
 page='packet';tab='';p=null;files=[];turns=[];shell();view++;
 sources=packet.docs.map((d,i)=>({id:'c'+i,name:d.file,pages:d.text.split(/\n(?=第[0-9]+页)/).map((text,j)=>({page:j+1,text}))}));
 main.innerHTML=`<div class="wrap"><div class="row title"><h1>比赛资料</h1><a href="/contest/" target="_blank" rel="noopener">进入双轨盲评与五阶段跟进 ↗</a></div><p>赛事模拟 · 已按原包校验，和实际申报分开保存。</p><section class="paper"><h2>${packet.cases.length} 个新申报项目</h2><p>联合报送的三家主体已分开建档。另有 ${packet.board.length} 个在库项目、${packet.resources} 个工位、${packet.trials} 组评分测试。</p>
 ${packet.cases.map(c=>`<details class="fold"><summary>${h(c.id)}　${h(c.title)}</summary><p>${h(c.subject)} · ${h(c.track)} 轨建议 · ${c.trl?'自报 TRL '+h(c.trl):'成熟度待核'}</p><p>团队　${h(c.team)}</p><h3>交叉核对</h3>${c.facts.map(f=>`<p>${h(f.title)} · ${h(f.detail)} ${button('source',h(f.loc||'查依据'),'link','data-id="c'+f.doc+'"')}</p>`).join('')}${button('caseDocs','只看相关材料 · '+c.docs.length+' 份','', 'data-id="'+c.id+'"')}</details>`).join('')}</section>
 <section class="paper" id="packetList"><div class="row"><h2>原始资料 <span id="number"></span></h2>${button('caseDocs','全部文件','link')}</div><label>搜索名称或原文<input id="qDocs" type="search" placeholder="例如，评分规则、工位、专利"></label><div id="docs"></div></section></div>`;packetRows()
}
let filterDocs=null;
function packetRows(c){
 if(c!==undefined)filterDocs=c;
 let query=$('#qDocs').value.toLowerCase().trim(),rows=[];
 packet.docs.forEach((d,i)=>{if(filterDocs&&!filterDocs.docs.includes(i)||query&&!(d.path+' '+d.text).toLowerCase().includes(query))return;
 rows.push(`<div class="file"><div><b>${h(d.file)}</b></div><div>${button('source','检索文本','link','data-id="c'+i+'"')}<a target="_blank" rel="noopener" href="/contest/proof/${i}">PDF · ${d.count} 页</a><a href="/contest/asset/${i}" download>原件</a></div></div>`)});
 $('#number').textContent=(filterDocs?filterDocs.id+' · ':'')+rows.length+' 份';$('#docs').innerHTML=rows.join('')||'<p>未找到匹配文件。</p>'
}
window.addEventListener('focus',()=>{if(u&&!busy&&!invalidated&&!publicTrial)api('auth/me').catch(()=>{})});
let pendingResearch=location.hash.startsWith('#research=')?new URLSearchParams(location.hash.slice(1)):null;
async function begin(){
 if(pendingResearch)history.replaceState(null,'','/');
 conf=await api('auth/me');u=conf.user;
 if(u)return location.hash==='#portfolio'?showcase():home();
 if(pendingResearch)return login('staff');
 if(setup)return login('setup');
 if(location.hash==='#login-en'||location.hash==='#register-en'){
  if(!I18n.en())I18n.toggle();history.replaceState(null,'','/'+location.hash.replace('-en',''))
 }
 if(['#login','#register','#staff','#activate','#experience','#phone'].includes(location.hash)){let mode=location.hash.slice(1);history.replaceState(null,'','/');return login(mode==='experience'&&!conf.experience?'phone':mode)}
 return showcase()
}
setInterval(async()=>{
 if(!u||document.hidden||busy||invalidated||page==='public'||(dialog.open&&page!=='detail'))return;
 let n=view;
 try{
 let r=await api('projects/list');if(view!==n||busy)return;
 let list=r.projects;
 if(page==='detail'&&p&&!list.find(a=>a.id===p.id)){
 dialog.close();dirty=false;await home();say('已无此项目的访问权限');return}
 if(page==='home'&&!dialog.open&&changeKey!==marker(list)){
   const previous=new Map(all.map(x=>[x.id,x]))
   const incoming=staff()&&list.some(x=>x.status==='submitted'&&x.revision!==(previous.get(x.id)?.revision??-1))
   all=list;experts=r.experts||[];changeKey=marker(list);renderList()
   say(incoming?'收到新申请，可在「待初筛」查看':'收到项目更新')
 }
 if(page==='detail'&&tab==='permit')syncPermits();
 if(page==='detail'&&p&&list.some(x=>x.id===p.id&&x.version!==p.version)&&!$('#new')){
 markProjectUpdated();
 }
 }catch{}
},publicTrial?20000:5000);
begin().catch(ex=>{main.innerHTML='<p class="notice">'+h(ex.message)+'</p>'+button('retry','重新连接');$('[data-a=retry]').onclick=()=>location.reload()})
