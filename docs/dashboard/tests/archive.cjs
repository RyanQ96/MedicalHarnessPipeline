// Run at the repository root with puppeteer-core and @sparticuz/chromium.
const assert = require('node:assert/strict');
const { readFileSync, readdirSync, mkdirSync } = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const chromium = require('@sparticuz/chromium');
const puppeteer = require('puppeteer-core');
const output = 'data/report19';

async function test(browser) {
  mkdirSync(output,{recursive:true});
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
  page.on('request',r=>{if(/^https?:/.test(r.url())) errors.push(r.url())});
  await page.setViewport({width:1360,height:1030});
  await page.goto(pathToFileURL(path.resolve('docs/dashboard/index.html')).href);
  assert.equal(await page.$eval('nav a[aria-current]',n=>n.dataset.tab),'context');
  const intro=await page.$eval('main',n=>n.innerText);
  assert.match(intro,/Grounded coverage rose from 5\/12 to 6\/12/);
  assert.match(intro,/3 of 11 attempts across 12 reports/);
  assert.match(intro,/one optional citation check/);
  await page.click('a[data-tab="rounds"]');
  assert.match(await page.$eval('main h1',n=>n.textContent),/preserve study identity/);
  await page.screenshot({path:output+'/home.png'});
  for(const width of [1360,390,320]){
    await page.setViewport({width,height:910});
    for(const w of [19,'19B',18,17,16,15,14,13,12]){
      await page.evaluate(w=>jump('#rounds/'+w),w);
      if(w===19||w==='19B'){
        assert.match(await page.$eval('main',n=>n.innerText),/Verification only/i);
        assert.equal((await page.$$('.rounds-table tbody tr')).length,4);
        assert.equal((await page.$$('.rounds-questions > details')).length,6);
        assert.equal((await page.$$('.rounds-questions a[href^="#library/W'+w+'_EXT_"]')).length,24);
        assert.equal(await page.$('[data-reference]'),null);
        assert.equal(await page.$eval('.rounds-nav [aria-current]',a=>a.getAttribute('href')),'#rounds/'+w);
        assert.match(await page.$eval('main',n=>n.innerText),/Usable descriptions/);
        if(w==='19B'){
          const scores=await page.evaluate(()=>D.rounds['19B'].totals);
          assert.deepEqual(['A','I','P'].map(k=>[scores[k].both,scores[k].grounded]),[[5,5],[7,6],[7,6]]);
          assert.deepEqual([scores.I.usable_descriptors,scores.I.study_descriptors],[3,11]);
          assert.match(await page.$eval('main',n=>n.innerText),/3\/11/);
        }
        const ids=await page.evaluate(k=>D.rounds[k].rows.map(q=>q.qid),w);
        assert.deepEqual(ids,Array.from({length:6},(_,i)=>'W'+w+'_EXT_0'+(i+1)));
      }
      if(w===18){
        assert.match(await page.$eval('main',n=>n.innerText),/reused W17 questions/i);
        assert.equal(await page.$eval('[data-reference]',el=>el.value),'A3');
        assert.equal(await page.$eval('[data-comparison]',el=>el.value),'A1');
        await page.click('a[href="#rounds/18/R1-R3"]');
        assert.equal(await page.$eval('[data-reference]',el=>el.value),'R3');
        assert.equal(await page.$eval('[data-comparison]',el=>el.value),'R1');
        assert.equal((await page.$$('.rounds-questions a[href^="#library/W17_EXT_"][href$="/W18-R3-R1"]')).length,12);
      }
      const cases=await page.$$eval('[data-round-case]',buttons=>buttons.map(b=>b.dataset.roundCase));
      assert(cases.length, 'Missing case buttons in W'+w);
      const choice=cases[width===1360?0:cases.length-1];
      const [week,q,arm]=choice.split('/');
      assert.equal(week,String(w));
      if(width===390&&w===18)await page.screenshot({path:output+'/phone.png'});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Overflow '+choice);
      const selector='[data-round-case="'+choice+'"]';
      await page.$eval(selector,b=>{
        for(let node=b.parentElement;node;node=node.parentElement) if(node.tagName==='DETAILS')node.open=true;
        b.scrollIntoView({block:'center',behavior:'instant'});
      });
      await page.click(selector);
      assert.equal(await page.evaluate(()=>location.hash),'#notebook/'+week+'/'+q+'-'+arm,choice);
      await page.waitForSelector('#studyBook[srcdoc]',{timeout:6500});
      const child=await (await page.$('#studyBook')).contentFrame();
      await child.waitForSelector(w<15?'select':'#pick',{timeout:6500});
      const s=await child.evaluate(w=>{
        const pick=document.querySelector(w<15?'select':'#pick');
        const arm=document.querySelector(w===15?'#base':w<15?'.controls button[aria-pressed=true]':'#pair');
        return {q:pick.selectedIndex+1,arm:arm.value};
      },w);
      assert.equal(s.q,+q,choice);
      if(w===19||w==='19B'){
        assert.equal(await child.$$eval('article:not([hidden]) .columns [data-arm]:not([hidden])',els=>els.length),2);
        assert.equal((await child.$$('article:not([hidden]) .credits span')).length,8);
        assert(await child.$('article:not([hidden]) > .finding blockquote'));
        assert(await child.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'W19 notebook overflow');
        assert.equal(await child.$eval('#pick',n=>n.value),'W'+w+'_EXT_0'+q);
        await child.select('#pair','P-A');
        assert.equal(await child.$eval('#active',n=>n.innerText),'A → P');
        await child.select('#pick','W16_EXT_06');
        assert.match(await child.$eval('article:not([hidden])',n=>n.innerText),/historical check/i);
        assert.equal((await child.$$('article:not([hidden]) > .finding')).length,4);
      }
      assert(s.arm.split('-').includes(arm),choice+' opened '+s.arm);
      if(w===18){
        assert.equal(s.arm,'R1-R3');
        assert.equal(await child.$$eval('article:not([hidden]) .columns [data-arm]:not([hidden])',els=>els.length),2);
        assert(await child.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'W18 notebook overflow');
      }
      if(w===18&&width===1360)await page.screenshot({path:output+'/selected.png'});
      console.log('Verified', width, choice, s.arm);
    }
  }
  for(const width of [1360,390]){
    await page.setViewport({width,height:920});
    for(const file of readdirSync(__dirname).filter(f=>/^check.*\.js$/.test(f))){
      const result=await page.evaluate('('+readFileSync(path.join(__dirname,file),'utf8')+')()');
      console.log(file,width,JSON.stringify(result.errors).slice(0,340));
      assert.deepEqual(result.errors,[]);
    }
  }
  assert.deepEqual(errors,[]);
}
(async()=>{
  const browser=await puppeteer.launch({args:chromium.args,executablePath:await chromium.executablePath(),headless:true,protocolTimeout:180000});
  try{ await test(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1});
