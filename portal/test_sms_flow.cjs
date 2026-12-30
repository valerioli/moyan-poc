const {chromium}=require('@playwright/test'),assert=require('node:assert/strict');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:process.env.BROWSER_EXE});
 try{
 const p=await b.newPage({viewport:{width:390,height:844}});p.setDefaultTimeout(8000);
 const fill=(name,value)=>p.locator('#auth [name='+name+']').fill(value);
 const act=action=>p.locator('[data-a='+action+']').first().click();
 const press=()=>p.locator('#auth .primary').click();
 const send=async()=>{const request=p.waitForResponse(r=>r.url().endsWith('/auth/send'));await act('send');return(await request).status()};
 await p.goto('http://127.0.0.1:18794/#register');
 assert.equal(await p.locator('#auth [name=name],#auth [name=account],#auth [name=password]').count(),0);await fill('phone','+86 13900000000');
 let sent=0;p.on('request',r=>{if(r.url().endsWith('/auth/send'))sent++});
 await act('send');await p.locator('#consentProblem').waitFor();assert.equal(sent,0);
 assert.equal(await p.locator('#useData').getAttribute('aria-invalid'),'true');
 const refused=await p.evaluate(()=>fetch('/api/auth/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({purpose:'login',phone:'13900000000'})}).then(r=>r.status));
 assert.equal(refused,403);await p.locator('#useData').check();
 assert.equal(await send(),200);
 await fill('code','123123');await press();
 await p.locator('#auth .danger').waitFor({state:'visible'});
 await act('language');await fill('code','321789');await press();await p.locator('#list').waitFor();
 assert.equal(await p.evaluate(()=>u.role),'applicant');assert.equal(await p.locator('[data-a=invite]').count(),0);
 await act('skip');await act('basics');
 await p.locator('#personal [name=name]').fill('模拟测试');await p.locator('#personal [name=org]').fill('模拟实验室');
 await p.locator('#personal [name=job]').fill('工程师');await p.locator('#personal .primary').click();
 await p.waitForFunction(()=>!busy&&u.name==='模拟测试');
 await act('create');await p.locator('#edit').waitFor();
 assert.equal(await p.locator('#edit [name=org]').inputValue(),'模拟实验室');
 assert.equal(await p.locator('#members [name=name]').first().inputValue(),'模拟测试');
 assert.equal(await p.locator('#members [name=role]').first().inputValue(),'工程师');
 await act('logout');await p.locator('[data-pf=login]').click();await fill('phone','13900000000');await p.locator('#useData').check();assert.equal(await send(),429);
 console.log('Mock only: +86, registration, invalid code, switching language before confirmation, applicant dashboard, logout and cooldown passed')
 }finally{await b.close()}
})().catch(e=>{console.error(e.message.slice(0,200));process.exitCode=1})
