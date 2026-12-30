'use strict'
const {chromium}=require('@playwright/test')
const path=require('node:path'),assert=require('node:assert/strict')
const base=process.env.MOYAN_URL||'http://127.0.0.1:18579/'
async function run(){
 const b=await chromium.launch({executablePath:process.env.BROWSER_EXE})
 try{
  const p=await b.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true})
  const errors=[],requests=[]
  p.on('pageerror',x=>errors.push(x.name))
  p.on('request',r=>{if(r.url().endsWith('/api/ask'))requests.push(r.postDataJSON())})
  const live=process.env.MOYAN_LIVE_CHAT==='once'
  if(!live){
   await p.route('**/api/auth/me',async route=>{
    const r=await route.fetch()
    await route.fulfill({response:r,json:{...(await r.json()),cloud:true,guestCloud:true}})
   })
   await p.route('**/api/ask',route=>route.fulfill(requests.length===2?{status:503,json:{reason:'empty',error:'No answer returned'}}:{json:{answer:'A model response for this test.',engine:'cloud'}}))
  }
  await p.goto(base)
  await p.locator('[data-pf=help]').first().click()
  const chip=p.locator('[data-a=prompt]')
  await chip.first().waitFor()
  assert((await p.locator('.chat-meta').innerText()).includes('在线问答'))
  const snap=async name=>{
   if(process.env.PORTAL_TEST_DIR)await p.screenshot({path:path.join(process.env.PORTAL_TEST_DIR,name+'.png')})
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1 && document.querySelector('#chat').scrollWidth<=document.querySelector('#chat').clientWidth+1))
  }
  await p.locator('[data-book] details').first().waitFor({state:'attached'})
  assert.equal(await p.locator('[data-book] details details').count(),44)
  if(live){
   const wait=p.waitForResponse(r=>r.url().endsWith('/api/ask') && r.status()!==202,{timeout:112000})
   const start=Date.now()
   await chip.nth(1).click()
   const res=await wait
   const data=await res.json()
   console.log('Visitor API',res.status(),Date.now()-start,data.engine,String(data.answer||data.error||'').slice(0,270))
   assert(res.ok() && data.engine==='cloud' && data.answer?.trim().length>=10)
   await p.locator('.qa-response small',{hasText:'膜研助手'}).waitFor()
   assert.equal(requests.filter(r=>!r.poll).length,1)
   assert(requests.slice(1).every(r=>r.poll && r.chatId===requests[0].chatId && !r.question))
   assert.equal(requests[0].id,'general')
   assert(!requests[0].snippets && requests[0].history.length===0)
   await snap('visitor-answer')
  }else{
   await chip.first().click()
   await p.locator('.qa-response small',{hasText:'膜研助手'}).first().waitFor()
   await chip.nth(1).click()
   await p.locator('.qa-response',{hasText:'胶体'}).waitFor()
   assert.equal(requests.length,2)
   assert.equal(requests[1].history.length,2)
   assert((await p.locator('.qa-response').last().innerText()).includes('本机问答'))
   await snap('visitor-offline')
   await p.locator('#ask input').fill('How do I make a paper airplane?')
   await p.locator('#ask .primary').click()
   await p.waitForFunction(()=>document.querySelectorAll('.qa-response').length===3&&document.querySelectorAll('.qa-response')[2].innerText.includes('膜研助手'))
   assert.equal(requests.length,3)
   assert.equal(requests[2].history.length,2)
   assert.equal(requests[2].question,'How do I make a paper airplane?')
   await p.locator('[data-a=clearChat]').click()
   await p.locator('.qa-book > summary').click()
   await p.locator('[data-book] > details').first().locator('summary').first().click()
   await p.locator('[data-book] details details summary').first().click()
   for(const w of [320,390,1280]){
     await p.setViewportSize({width:w,height:820})
     await snap('visitor-guide-'+w)
   }
  }
  assert.deepEqual(errors,[])
  console.log('Chat UI OK',requests.length)
 }finally{await b.close()}
}
run().catch(e=>{console.error(e.message.slice(0,174),e.stack.split('\n').filter(x=>x.includes('guest-chat.cjs')).slice(0,2));process.exitCode=1})
