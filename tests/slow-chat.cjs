'use strict'
// No data leaves this browser. The site, session and provider are all fixtures.
const {chromium}=require('@playwright/test')
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
async function run(){
 const browser=await chromium.launch({executablePath:process.env.BROWSER_EXE})
 try{
  const p=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true})
  const errors=[],sent=[],polls=[]
  p.setDefaultTimeout(9000)
  p.on('pageerror',e=>errors.push(e.name))
  let mode='pending',held,release
  await p.route('**/*',async r=>{
   const req=r.request(),u=new URL(req.url())
   if(u.origin!=='https://membrane.cvunicorn.com')return r.abort()
   if(u.pathname==='/api/auth/me')return r.fulfill({json:{experience:true,guestCloud:true,cloud:true,chatJobs:true}})
   if(u.pathname==='/api/portfolio/list')return r.fulfill({json:{items:[]}})
   if(u.pathname==='/api/ask'){
    const item=req.postDataJSON()
    if(item.poll){
     polls.push(item)
     if(mode==='clear')await held
     return r.fulfill({json:{engine:'cloud',answer:'Reply to question '+sent.length}})
    }
    sent.push(item)
    if(mode==='lost')return r.abort()
    if(mode==='empty')return r.fulfill({status:503,json:{reason:'empty',error:'Empty'}})
    return r.fulfill({status:202,json:{pending:true}})
   }
   const file=path.join(__dirname,'..','portal',u.pathname==='/'?'index.html':u.pathname)
   if(!fs.existsSync(file))return r.fulfill({status:404,body:''})
   return r.fulfill({path:file})
  })
  await p.goto('https://membrane.cvunicorn.com/')
  await p.locator('[data-pf=help]').first().click()
  async function send(q){
   await p.locator('#ask input').fill(q)
   await p.locator('#ask .primary').click()
  }
  await send('What are nanoscale materials?')
  await p.getByText('Reply to question 1',{exact:true}).waitFor()
  mode='lost'
  await send('How are they measured?')
  await p.getByText('Reply to question 2',{exact:true}).waitFor()
  assert.equal(sent.length,2)
  assert.equal(sent[1].history.length,2)
  assert.notEqual(sent[0].chatId,sent[1].chatId)
  assert.equal(polls.length,2)
  polls.forEach((r,i)=>{
   assert.match(r.chatId,/^[a-f0-9]{32}$/)
   assert.equal(r.chatId,sent[i].chatId)
   assert.equal(r.id,'general')
   assert.deepEqual(Object.keys(r).sort(),['_actor','chatId','engine','id','poll'])
  })
  mode='empty'
  await send('纳滤和超滤有什么区别？')
  await p.locator('.qa-response small',{hasText:'在线服务没有返回正文'}).waitFor()
  assert.equal(sent.length,3)
  assert.equal(polls.length,2)
  assert.match(await p.locator('.qa-response').last().innerText(),/本机问答/)
  assert.doesNotMatch(await p.locator('dialog').innerText(),/deepseek|gonka/i)
  mode='clear'
  held=new Promise(ok=>{release=ok})
  await send('An answer that should be discarded')
  await p.waitForRequest(r=>r.url().endsWith('/api/ask')&&r.postDataJSON().poll)
  await p.locator('[data-a=clearChat]').click()
  release()
  await p.waitForTimeout(300)
  assert.equal(await p.locator('.qa-response').count(),0)
  assert.equal(sent.length,4)
  assert.deepEqual(errors,[])
  console.log('Mobile open Q&A OK: pending, lost response, scoped reads, empty response, cleared session')
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e.message.slice(0,220),e.stack.split('\n').filter(l=>l.includes('slow-chat.cjs')).slice(0,2));process.exitCode=1})
