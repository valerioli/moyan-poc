'use strict';
// Run with node tests/intake-extract.cjs. Set MOYAN_INTAKE_DOCX to check an
// approved local Word form against its XML. Never persist quotes or values.
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('@playwright/test');

async function main() {
  const root=path.resolve(__dirname,'..');
  const executablePath=[process.env.BROWSER_EXE,chromium.executablePath(),
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'].find(f=>f&&fs.existsSync(f));
  const browser=await chromium.launch({headless:true,executablePath});
  let stage='setup';
  try {
    const context=await browser.newContext({offline:true,serviceWorkers:'block'});
    const page=await context.newPage();
    // Mock a blank document locally so the library has a base URL. All real
    // requests stay blocked, including when the private fixture is enabled.
    const assets=['pdf.min.mjs','pdf.worker.min.mjs','worker.min.js','tesseract-core-lstm.wasm.js','chi_sim.traineddata.gz','eng.traineddata.gz'];
    let unexpected=0;
    await context.route('**/*',r=>{
      const u=new URL(r.request().url()), asset=u.pathname.slice(1);
      if(u.origin==='https://intake.invalid'){
        if(!asset)return r.fulfill({contentType:'text/html',body:'<!doctype html><meta charset=utf-8>'});
        if(assets.includes(asset))return r.fulfill({path:path.join(root,'web',asset),contentType:asset.endsWith('.gz')?'application/octet-stream':'text/javascript'});
      }
      unexpected++;
      return r.abort();
    });
    await page.goto('https://intake.invalid/');
    await page.addScriptTag({path:path.join(root,'web','jszip.min.js')});
    if(process.env.MOYAN_TEXT_ONLY!=='1')await page.addScriptTag({path:path.join(root,'web','tesseract.min.js')});
    await page.addScriptTag({path:path.join(root,'portal','library.js')});
    stage='synthetic';
    const summary=await page.evaluate(async()=>{
      const failures=[];
      let n=0;
      const check=(code,ok)=>{n++;if(!ok)failures.push(code);};
      const src=(text,id='sample',name='notes.txt')=>({id,name,pages:[{text,page:1}]});
      const run=(...sources)=>Library.registration(sources);
      const simple=text=>run(src(text)).values;
      const noTrack=text=>!Object.hasOwn(simple('申请轨道：'+text),'track');
      check('unchecked',noTrack('□ I 类 □ II 类'));
      check('noMark',noTrack('II 类'));
      check('doubleMark',noTrack('☑ I 类 ☑ II 类'));
      check('markI',simple('申请轨道：☑ Ⅰ 类   □ Ⅱ 类').track==='I');
      check('markII',simple('申请轨道：□ I 类 [x] II 类').track==='II');
      check('otherBox',noTrack('□ I 类 □ II 类 ☑ 已确认'));
      check('invalidDate',!simple('填报日期：2026-02-29').filledDate);
      check('iso',simple('成立日期 2024 年 2 月 29 日').founded==='2024-02-29');
      check('zero',simple('参保人数：0 人').insured==='0');
      check('unknown',!simple('参保人数：预计8人').insured);
      check('noConsent',Object.keys(simple('申报单位：暂未设立公司\n☑ 本人已确认全部材料\n负责人：匿名\n授权同意')).length===0);
      check('unlabelledBP',Object.keys(simple('我们正在开发一种新材料，技术成熟度约为3级。团队已有中试经历。')).length===0);
      const bp=src('项目名称：合成项目\n技术成熟度：TRL 3（自评）\n项目简介：样例\n申报单位：样本机构');
      const mapped=run(bp);
      check('rawMaturity',mapped.values.maturity==='TRL 3（自评）');
      check('labelOnly',Object.keys(mapped.values).length===3);
      const form=src('入港申请登记表\n项目名称：样本甲\n团队分工：工艺与检测\n申报渠道    公开招募      填报日期   2024 年 2 月 1 日\n填报人    测试甲        单位盖章（测试）','form');
      const picked=run(bp,form);
      check('preferForm',picked.values.title==='样本甲' && !picked.values.org && picked.evidence.every(e=>e.id==='form'));
      check('headerFooter',picked.values.channel==='公开招募' && picked.values.author==='测试甲' && picked.values.filledDate==='2024-02-01');
      check('twoForms',!run(form,src('入港申请登记表\n项目名称：样本乙')).evidence.length);
      check('twoBP',!run(bp,src('项目信息\n项目名称：样本乙')).evidence.length);
      check('sameFileConflict',!run(src('项目名称：甲\n项目名称：乙\n申报单位：未知单位')).evidence.length);
      check('archived',!run({id:'zip',name:'upload.zip',pages:[
        {text:'〔A.docx · 第 1 页〕\n项目名称：样本甲',page:1},
        {text:'〔B.docx · 第 1 页〕\n项目名称：样本乙',page:2}
      ]}).evidence.length);
      check('oldWord',simple('项目名称\n合成测试\n申报单位\n合成组织\n技术成熟度\nTRL 4（自评）').title==='合成测试');
      check('spreadsheet',simple('A1 项目名称 | B1 示例 | C1 参保人数 | D1 18 人').insured==='18');
      const doc=new JSZip();
      const p=t=>'<w:p><w:r><w:t>'+t+'</w:t></w:r></w:p>';
      const cell=t=>'<w:tc>'+p(t)+'</w:tc>';
      const box=(checked,text)=>'<w:sdt><w:sdtPr><w14:checkbox><w14:checked w14:val="'+checked+'"/></w14:checkbox></w:sdtPr>'+
        '<w:sdtContent><w:r><w:t>'+text+'</w:t></w:r></w:sdtContent></w:sdt>';
      doc.file('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"><w:body>'+
        p('入港申请登记表')+'<w:tbl><w:tr>'+cell('项目名称')+cell('样本甲')+cell('项目联系人')+cell('')+'</w:tr>'+
        '<w:tr>'+cell('申请轨道')+'<w:tc><w:p>'+box(0,'☑')+'<w:r><w:t>I类</w:t></w:r>'+box(1,'□')+'<w:r><w:t>II类</w:t></w:r></w:p></w:tc></w:tr>'+
        '<w:tr>'+cell('前期基础')+'<w:tc>'+p('第一段')+p('第二段')+'</w:tc></w:tr></w:tbl></w:body></w:document>');
      const result=await Library.extract(new File([await doc.generateAsync({type:'uint8array'})],'sample.docx'));
      const structured=run({id:'word',name:'sample.docx',pages:result.pages});
      check('emptyCell',!structured.values.contact);
      check('contentControl',structured.values.track==='II');
      check('multiParagraph',structured.values.summary==='第一段 第二段');
      check('source',structured.evidence.every(r=>result.pages.some(p=>p.page===r.page&&p.text.includes(r.quote))));
      const base=src('入港登记表\n项目全称：样本甲\n单位全称：示例主体\n联系人：模拟甲\n注册地址：登记表地址','form');
      const supplement=src('项目名称：样本甲\n申报单位：示例主体\n注册地址：旧地址\n前期基础：已完成首轮中试\n技术成熟度：TRL 5（自评）','bp','pitch.pdf');
      const merged=run(base,supplement);
      check('supplement',merged.values.summary==='已完成首轮中试' && merged.values.address==='登记表地址');
      check('supplementSource',merged.evidence.some(e=>e.field==='summary'&&e.id==='bp'&&e.mode==='direct'));
      check('reverse',run(supplement,base).values.address==='登记表地址');
      check('differentOrg',!run(base,src('项目名称：样本甲\n申报单位：别的主体\n验证目标：甲')).values.goal);
      check('sameOrgDifferentProject',!run(base,src('项目名称：样本乙\n申报单位：示例主体\n验证目标：乙')).values.goal);
      check('titleOnly',!run(base,src('项目名称：样本甲\n申请支持：不应跨单位混入')).values.need);
      const collision=run(base,...['A','B'].map((a,i)=>src('项目名称：样本甲\n申报单位：示例主体\n信用代码：'+a.repeat(18)+'\n'+(i?'申请支持：场地':'验证目标：中试'))));
      check('conflictingCodes',!collision.values.goal&&!collision.values.need&&!collision.values.creditCode);
      const conflicting=[1,2].map(i=>src('项目名称：样本甲\n申报单位：示例主体\n建设资金：'+i+'万元'));
      check('conflictingSupplements',!run(base,...conflicting).values.funding);
      const legacy=s=>Library.prefill([base,s]).values;
      check('legacyIsolation',!legacy(src('项目名称：样本乙\n申报单位：示例主体\n市场计划：已获意向客户')).marketPlan);
      const collective=run(src('项目申请登记表\n单位全称：示例公司\n成立日期及资本：2020 年 9 月 2 日成立，注册资本 123 万元，实缴 0 万元\n来源及申报日期：渠道甲　2026 年 1 月 2 日\n法定代表人：合成人，持股 30%，负责工艺\n项目联络人：协作人，负责排期\n成熟度自评：TRL 4　已有样品\n自测结果：已复测\n前期样品：两批\n成层试验：试验甲\n成果交付：样卷及报告\n中心机时：申请8小时\n概念验证经费：试验费7万元\n☑ 本人声明材料真实\n法定代表人签章　某人'));
      const cv=collective.values;
      check('compoundDate',cv.founded==='2020-09-02'&&cv.filledDate==='2026-01-02'&&cv.channel==='渠道甲');
      check('compoundMoney',cv.registered==='123 万元'&&cv.paid==='0 万元');
      check('splitPeople',cv.legal==='合成人'&&cv.contact==='协作人'&&cv.division.includes('工艺')&&cv.division.includes('排期')&&!cv.division.includes('持股'));
      check('untouchedMaturity',cv.maturity==='TRL 4　已有样品');
      check('multipleSources',cv.goal.includes('试验甲')&&cv.goal.includes('样卷')&&cv.summary.includes('两批')&&collective.evidence.filter(e=>e.field==='goal').length===2);
      check('noSignature',!cv.author&&!cv.track&&!cv.insured);
      check('legacyInvestment',simple('投资计划：计划投入20万元\n权属声明：申请团队自述').funding==='计划投入20万元');
      const table='A1 收件时间 | B1 申报单位自述名称 | C1 联系人 | D1 座机 | E1 邮箱\nA2 昨天 | B2 示例主体 | C2 模拟乙 | D2 000-0000000\nA3 今天 | B3 示例主体 | C3 模拟甲 | D3 000-1234567';
      const inbox=src(table,'ledger','log.xlsx');
      check('noDefaultRow',!run(inbox).evidence.length);
      const linked=run(base,inbox);
      check('selectLedger',linked.values.phone==='000-1234567'&&linked.evidence.some(e=>e.field==='phone'&&e.kind==='ledger'&&e.quote.includes('D3')));
      check('unrelatedContact',!run(base,src(table.replace('模拟甲','模拟丙'))).values.phone);
      check('ambiguousContact',!run(base,src(table.replace('模拟乙','模拟甲'))).values.phone);
      check('noMailboxMix',!run(base,src(table.replace('C3 模拟甲 | ',''))).values.phone);
      async function read(name,text) {
        const data=await Library.extract(new File([text],name));
        return {name,pages:data.pages,id:'doc'};
      }
      const docjson=await read('data.json',JSON.stringify({project:{title:'样本甲',org:'示例主体',registration:{phone:'000-1234567',noCompany:true,track:'II'}}}));
      check('json',run(base,docjson).values.phone==='000-1234567' && !run(docjson).values.track&&!run(docjson).values.noCompany);
      const docxml=await read('data.xml','<project><title>样本甲</title><org>示例主体</org><goal>连续运行</goal></project>');
      check('xml',run(base,docxml).values.goal==='连续运行');
      const xmlZh=await read('data.xml','<记录><项目名称>样本甲</项目名称><单位全称>示例主体</单位全称><申请支持>试验场地</申请支持></记录>');
      check('xmlZh',run(base,xmlZh).values.need==='试验场地');
      const plain=await read('data.txt','项目名称：样本甲\n单位全称：示例主体\n预算总额：20万元');
      check('text',run(base,plain).values.funding==='20万元');
      const doccsv=await read('data.csv','申报单位,联系人,座机,备注\n示例主体,模拟甲,000-1234567,"甲,乙"\n示例主体,模拟乙,000-2222222,无');
      check('csv',run(base,doccsv).values.phone==='000-1234567');
      const tsv=await read('data.tsv','项目名称\t申报单位\t办公电话\n样本甲\t示例主体\t000-4567891\n样本乙\t示例主体\t000-9999999');
      check('tsv',run(base,tsv).values.phone==='000-4567891');
      check('absence',run(base,src('项目名称：样本甲\n申报单位：示例主体\n法定代表人签名：未核实\n本单位确认所填信息准确')).values.author===undefined);
      const doch=await read('data.html','<script>项目名称：禁止</script><img src="https://never.invalid/image"><table><tr><td>单位全称</td><td>示例主体</td></tr><tr><td>项目名称</td><td>样本甲</td></tr><tr><td>验证目标</td><td>性能&amp;成本</td></tr></table>');
      check('html',run(base,doch).values.goal==='性能&成本');
      const payload='项目名称：样本甲\n单位全称：示例主体\n前期基础：原始邮件正文';
      const eml=await read('note.eml','Content-Type: multipart/mixed; boundary="xyz"\r\n\r\n--xyz\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: base64\r\n\r\n'+btoa(String.fromCharCode(...new TextEncoder().encode(payload)))+'\r\n--xyz\r\nContent-Type: text/plain; name="file.txt"\r\nContent-Disposition: attachment\r\n\r\n建设资金：不得纳入\r\n--xyz--\r\n');
      check('eml',run(base,eml).values.summary==='原始邮件正文'&&!run(base,eml).values.funding);
      const card=await read('letter.eml','Content-Type: text/plain; charset=UTF-8\r\n\r\n合成单位有限公司　例甲　000-1111111　demo@example.invalid');
      check('mailCard',run(src('入港登记表\n单位全称：合成单位有限公司\n项目联络人：例甲'),card).values.phone==='000-1111111');
      const slide=src('商业计划书\n试验膜材料有限公司\n测试用材料项目\n已完成两批样品试制。\n拟申请中心设备。','deck','BP.pdf');
      check('narrative',run(slide).values.summary==='已完成两批样品试制。'&&run(slide).evidence.some(e=>e.kind==='bp'&&e.mode==='excerpt'));
      return {checks:n,failures};
    });
    console.log('Synthetic checks',summary.checks,'failed labels',summary.failures.join(',')||'none');
    if(summary.failures.length)process.exitCode=1;
    if(process.env.MOYAN_INTAKE_DOCX) {
      stage='local fixture';
      const bytes=fs.readFileSync(process.env.MOYAN_INTAKE_DOCX);
      const result=await page.evaluate(async data=>{
        const bytes=Uint8Array.from(atob(data),x=>x.charCodeAt(0));
        const file=new File([bytes],'input.docx');
        const {pages}=await Library.extract(file);
        const registration=Library.registration([{id:'input',name:file.name,pages}]);
        // Independent reference: read fixed cell coordinates from the original
        // template, with no production label lookup or fixture values in code.
        const doc=await JSZip.loadAsync(bytes);
        const xml=new DOMParser().parseFromString(await doc.file('word/document.xml').async('string'),'application/xml');
        const list=(e,tag)=>Array.from(e.getElementsByTagNameNS('*',tag));
        const text=e=>list(e,'t').map(x=>x.textContent).join('').trim();
        const body=list(xml,'body')[0],rows=list(body,'tr');
        const cell=(i,j=1)=>text(list(rows[i],'tc')[j]);
        const para=Array.from(body.children).filter(x=>x.localName==='p').map(text);
        const meta=para.find(s=>s.includes('申报渠道')&&s.includes('填报日期')).split(/申报渠道|填报日期/);
        const iso=v=>v.match(/\d+/g).map(x=>x.padStart(2,'0')).join('-');
        const marked=cell(7).match(/☑\s*(I{1,2})/);
        const expected={
          channel:meta[1].trim(),filledDate:iso(meta[2]),title:cell(0),org:cell(1),creditCode:cell(2),
          founded:iso(cell(2,3)),address:cell(3),registered:cell(4),paid:cell(4,3),legal:cell(5),
          insured:cell(5,3).replace(/\D/g,''),contact:cell(6),phone:cell(6,3),track:marked?.[1],
          maturity:cell(8),scene:cell(8,3),division:cell(9),summary:cell(10),patent:cell(11),
          goal:cell(12),need:cell(13),funding:cell(14),attachments:cell(15),
          author:para.find(s=>s.startsWith('填报人')).split(/\s+/)[1]
        };
        const wrong=Object.keys(expected).filter(k=>!expected[k]||registration.values[k]!==expected[k]);
        const missing=Object.keys(expected).filter(k=>{
          const e=registration.evidence.find(r=>r.field===k);
          return !e||!e.quote||e.id!=='input'||!pages.some(p=>p.page===e.page&&p.text.includes(e.quote));
        });
        return {count:Object.keys(registration.values).length,evidence:registration.evidence.length,wrong,missing};
      },bytes.toString('base64'));
      console.log('Local fixture',JSON.stringify(result));
      if(result.count!==24||result.evidence!==24||result.wrong.length||result.missing.length)process.exitCode=1;
    }
    if(process.env.MOYAN_INTAKE_CASES){
      stage='offline case suite';
      const base=path.resolve(process.env.MOYAN_INTAKE_CASES);
      const folders=fs.readdirSync(base,{withFileTypes:true}).filter(x=>x.isDirectory()).map(x=>x.name).sort();
      const list=dir=>fs.readdirSync(path.join(base,dir),{withFileTypes:true}).filter(f=>f.isFile()&&!f.name.startsWith('~$')).map(x=>x.name);
      // Optional folder run reports only mapped field counts and mismatch keys.
      const sets=folders.filter(d=>list(d).some(n=>/登记表.*\.docx$/i.test(n)));
      const intake=folders.filter(d=>list(d).some(n=>/受理.*\.xlsx$/i.test(n)));
      if(!sets.length)throw Error('no forms');
      const collect=async (dir,name,group)=>{
        const payload=fs.readFileSync(path.join(base,dir,name)).toString('base64');
        return page.evaluate(async ({payload,name,group})=>{
          try {
            const file=new File([Uint8Array.from(atob(payload),c=>c.charCodeAt(0))],name);
            const result=await Library.extract(file);
            const store=window.localCases ||= {};
            const docs=store[group] ||= [];
            const src={id:'group'+group+'-'+docs.length,name,pages:result.pages};
            docs.push(src);
            const values=Library.registration([src]).values;
            const errors=[];
            if(/登记表.*\.docx$/i.test(name)) {
              const zip=await JSZip.loadAsync(await file.arrayBuffer());
              const xml=new DOMParser().parseFromString(await zip.file('word/document.xml').async('string'),'application/xml');
              const nodes=(root,key)=>Array.from(root.getElementsByTagNameNS('*',key));
              const facts=Object.fromEntries(nodes(xml,'tr').flatMap(row=>{
                const cells=nodes(row,'tc').map(c=>nodes(c,'t').map(t=>t.textContent).join('').trim());
                return cells.flatMap((v,j)=>j%2?[[cells[j-1],v]]:[]);
              }));
              const verify=(key,value)=>{if(value&&values[key]!==value)errors.push(key);};
              const iso=v=>v.match(/\d+/g).slice(0,3).map(x=>x.padStart(2,'0')).join('-');
              for(const [label,key] of Object.entries({
                '项目全称':'title','项目名称':'title','申报单位':'org','单位全称':'org','信用代码':'creditCode',
                '统一社会信用代码':'creditCode','注册地址':'address','技术成熟度':'maturity','成熟度自评':'maturity',
                '投资计划':'funding','概念验证经费':'funding','建设资金':'funding','中心机时':'need','申请支持':'need',
                '前期基础':'summary','团队分工':'division','核心授权专利':'patent','随附材料':'attachments','验证目标':'goal'
              }))verify(key,facts[label]);
              for(const [label,key] of [['法定代表人','legal'],['项目联络人','contact'],['项目联系人','contact']]){
                if(facts[label])verify(key,facts[label].split('，')[0]);
              }
              if(facts['成立日期及资本']){
                const [found,capital,paid]=facts['成立日期及资本'].split('，');
                verify('founded',iso(found));
                verify('registered',capital.replace(/^注册资本/,'').trim());
                verify('paid',paid.replace(/^实缴/,'').trim());
              }
              if(facts['来源及申报日期']){
                verify('channel',facts['来源及申报日期'].split(/\d{4}/)[0].trim());
                verify('filledDate',iso(facts['来源及申报日期']));
              }
              for(const [key,labels] of Object.entries({summary:['前期样品','自测结果'],goal:['成层试验','循环验证','气体渗透','成果交付']})){
                if(labels.some(label=>facts[label]&&!values[key]?.includes(facts[label])))errors.push(key);
              }
            }
            return {pageCount:result.pages.length,fields:Object.keys(values).length,errors,
              textPages:result.pages.filter(p=>p.text.trim()).length};
          }catch{return {error:true};}
        },{payload,name,group});
      };
      for(const d of intake){
        for(const n of list(d).filter(n=>/受理.*\.xlsx$/i.test(n))){
          const ledger=await collect(d,n,'shared');
          if(ledger.error)throw Error('ledger');
        }
      }
      for(const [i,d] of sets.entries()){
        const stats=[];
        for(const n of list(d).filter(n=>/\.(?:docx|pdf|pptx|csv|xlsx|html?|eml)$/i.test(n))) {
          const result=await collect(d,n,i);
          const ext=path.extname(n).toLowerCase();
          stats.push({ext,...result});
          if(result.error || result.errors?.length || result.textPages!==result.pageCount)process.exitCode=1;
        }
        const score=await page.evaluate(i=>{
          const docs=window.localCases[i];
          const form=docs.find(x=>/登记表.*\.docx$/i.test(x.name));
          const single=Library.registration([form]);
          const partial=Library.registration(docs);
          const sources=[...docs,...(window.localCases.shared||[])];
          const all=Library.registration(sources);
          const reverse=Library.registration([...sources].reverse());
          const mismatch=Object.keys(single.values).filter(k=>single.values[k]!==all.values[k]);
          const order=Object.keys({...all.values,...reverse.values}).filter(k=>all.values[k]!==reverse.values[k]);
          const lost=Object.keys(all.values).filter(k=>!all.evidence.some(e=>e.field===k));
          const invalid=all.evidence.filter(e=>!sources.some(s=>s.id===e.id&&s.pages.some(p=>p.page===e.page&&e.quote&&p.text.includes(e.quote))));
          const keys='channel filledDate title org creditCode founded address registered paid legal insured contact phone track maturity scene division summary patent goal need funding attachments author'.split(' ');
          return {
            form:Object.keys(single.values).length, caseOnly:Object.keys(partial.values).length,
            withLedger:Object.keys(all.values).length, linked:all.evidence.length,
            missing:keys.filter(k=>!all.values[k]),mismatch,order,lost,invalid:invalid.length
          };
        },i);
        console.log('Fixture',i+1,JSON.stringify({stats,...score}));
        if(score.form<15||score.mismatch.length||score.invalid||score.order.length||score.lost.length)process.exitCode=1;
      }
      const letters=folders.flatMap(d=>list(d).filter(n=>/入港申请书.*\.docx$/i.test(n)).map(n=>[d,n]));
      for(const [dir,file] of letters){
        const data=fs.readFileSync(path.join(base,dir,file)).toString('base64');
        const validation=await page.evaluate(async payload=>{
          const bytes=Uint8Array.from(atob(payload),c=>c.charCodeAt(0));
          const parsed=await Library.extract(new File([bytes],'letter.docx'));
          const {values,evidence}=Library.registration([{id:'letter',name:'letter.docx',pages:parsed.pages}]);
          const xml=new DOMParser().parseFromString(await (await JSZip.loadAsync(bytes)).file('word/document.xml').async('string'),'application/xml');
          const body=xml.getElementsByTagNameNS('*','body')[0];
          const paras=Array.from(body.children).filter(x=>x.localName==='p').map(x=>Array.from(x.getElementsByTagNameNS('*','t')).map(t=>t.textContent).join('').trim());
          const title=paras.find(s=>s.includes('项目”'))?.split('“')[1]?.split('”')[0];
          const legalName=paras.at(-1).split(/\d{4}\s*年/)[0].trim();
          const result={fields:Object.keys(values).length,title:!!title&&values.title===title,org:!!legalName&&values.org===legalName,
            proven:['org','title'].every(k=>evidence.some(e=>e.field===k&&parsed.pages.some(p=>p.page===e.page&&p.text.includes(e.quote)&&e.quote.includes(values[k]))))};
          return result;
        },data);
        console.log('Standalone application',JSON.stringify(validation));
        if(!validation.title||!validation.org||!validation.proven)process.exitCode=1;
      }
      const separated=await page.evaluate(()=>{
        const cases=Object.entries(window.localCases).filter(([key])=>key!=='shared').flatMap(([,docs])=>docs);
        return !Object.keys(Library.registration(cases).values).length;
      });
      console.log('Distinct project isolation',separated);
      if(sets.length>1&&!separated)process.exitCode=1;
    }
    if(unexpected)throw Error('unexpected external request');
  } catch {
    console.error('Failed at '+stage+'. Content intentionally omitted.');
    process.exitCode=1;
  } finally { await browser.close(); }
}
main().catch(()=>{console.error('Browser unavailable. Set BROWSER_EXE.');process.exitCode=1;});
