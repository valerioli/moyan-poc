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
    await page.route('**/*',r=>r.request().url()==='https://intake.invalid/'
      ?r.fulfill({contentType:'text/html',body:'<!doctype html><meta charset=utf-8>'}):r.abort());
    await page.goto('https://intake.invalid/');
    await page.addScriptTag({path:path.join(root,'web','jszip.min.js')});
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
  } catch {
    console.error('Failed at '+stage+'. Content intentionally omitted.');
    process.exitCode=1;
  } finally { await browser.close(); }
}
main().catch(()=>{console.error('Browser unavailable. Set BROWSER_EXE.');process.exitCode=1;});
