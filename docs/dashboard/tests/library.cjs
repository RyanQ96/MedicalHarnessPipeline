// Verify the full dashboard and the unscored reading copy with the same interactions.
const assert = require('node:assert/strict');
const path = require('node:path');
require('node:fs').mkdirSync('data/report19',{recursive:true});
const { pathToFileURL } = require('node:url');
const chromium = require('@sparticuz/chromium');
const puppeteer = require('puppeteer-core');

async function libraryTest(page,standalone) {
  const filename=standalone?'docs/questions/reading.html':'docs/dashboard/index.html';
  const url=pathToFileURL(path.resolve(filename)).href;
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
  page.on('request',r=>{if(/^https?:/.test(r.url())) errors.push(r.url())});
  await page.setViewport({width:1380,height:1050});
  await page.goto(url);
  if(!standalone){
    assert.deepEqual(await page.$$eval('nav a',as=>as.slice(0,2).map(a=>a.dataset.tab)),['context','library']);
    assert.equal(await page.$eval('[aria-current=page]',a=>a.dataset.tab),'context');
    await page.screenshot({path:'data/report19/context.png'});
    await page.click('nav a[data-tab=library]');
  }else{
    assert.deepEqual(await page.evaluate(()=>Object.keys(D)),['library']);
  }
  await page.waitForSelector('.qaExample',{timeout:5000});
  if(!standalone)await page.screenshot({path:'data/report19/library.png'});
  const results=await page.evaluate(async()=>{
    const bad=[],byId=new Set();
    let variants=0,controls=0,components={W19:0,W19B:0},questions=0;
    for(const r of D.library){
      const raw=Uint8Array.from(atob(r.data),s=>s.charCodeAt(0));
      const text=await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'))).text();
      const x=JSON.parse(text);
      if(byId.has(x.id)||x.id!==r.id)bad.push(r.id);
      byId.add(x.id);
      if(x.control)controls++;
      else if(x.component){
        components[x.cohort]++;
        if(!r.component||!['W19','W19B'].includes(x.cohort)||x.targets.length!==2||
          x.answers.map(a=>a.name.split(' ')[0]).join('/')!=='F/A/M/I/P'||
          x.answers.some(a=>a.round!==x.cohort||a.sentences.some(s=>!s.refs.length)))
          bad.push([x.id,'W19 input or output']);
      }else {questions++;variants+=x.answers.length;}
      if(!!x.official!==(x.cohort==='SPARK'))bad.push([x.id,'official']);
      const drafts=x.answers.filter(a=>a.round==='W18');
      if(x.cohort==='W17'){
        if(drafts.map(a=>a.name.split(' ')[0]).sort().join('/')!=='A1/A3/R1/R3')bad.push([x.id,'W18 variants']);
      }else if(drafts.length)bad.push([x.id,'W18 question attribution']);
      const fields=Object.keys(x);
      if(fields.some(z=>/score|vote|verdict|judge|gold|verifier/i.test(z)))bad.push([r.id,'judgment']);
      for(const a of x.answers){
        for(const s of a.sentences){
          if(s.refs.some(i=>!x.references[i]))bad.push([x.id,'citation']);
          if(Object.keys(s).some(k=>!['text','refs'].includes(k)))bad.push([x.id,'statement']);
        }
      }
    }
    return {questions,controls,components,variants,bad:bad.slice(0,3)};
  });
  console.log(filename,results);
  assert.deepEqual(results,{questions:158,controls:28,components:{W19:6,W19B:6},variants:3091,bad:[]});
  for(const width of [1380,390,320]){
    await page.setViewport({width,height:900});
    for(const [key,size] of [['official',6],['project',152],['component',12],['test',28],['all',158]]){
      await page.click('[data-filter="'+key+'"]');
      await page.waitForFunction(k=>document.querySelector('#qaView .qaOrigin code')?.textContent===
        document.querySelector('#qaRail [data-qid]')?.dataset.qid,{},key);
      assert.equal((await page.$$('[data-qid]')).length,size);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow '+width+' '+key);
    }
    await page.select('#qaCohort','W17');
    await page.waitForFunction(()=>document.querySelector('#qaView .qaOrigin code')?.textContent==='W17_EXT_01');
    await page.type('#qaSearch','W17_EXT_08');
    await page.waitForFunction(()=>document.querySelector('#qaView .qaOrigin code')?.textContent==='W17_EXT_08');
    assert.equal((await page.$$('[data-qid]')).length,1);
    await page.click('#qaCompare');
    await page.select('#qaRight .qaVariant','3');
    await page.evaluate(()=>document.querySelector('#qaLeft .qaRefs').open=true);
    assert(await page.$eval('#qaLeft .qaRefs .qaSource',n=>n.innerText.length>60));
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if(!standalone && width!==320)await page.screenshot({path:'data/report19/compare'+width+'.png'});
  }
  await page.goto(url+'#library/W17_EXT_08/W18-R3-R1');
  await page.waitForFunction(()=>document.querySelector('#qaRight h4')?.innerText.startsWith('W18 · R1'),{timeout:5500});
  assert.match(await page.$eval('#qaLeft h4',el=>el.innerText),/^W18 · R3/);
  assert.match(await page.$eval('.qaOrigin',el=>el.innerText),/W17/);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  for(const panel of ['W19','W19B']){
    await page.goto(url+'#library/'+panel+'_EXT_01/'+panel+'-F-P');
    await page.waitForFunction(p=>document.querySelector('#qaRight h4')?.innerText.startsWith(p+' · P'),{timeout:5500},panel);
    assert.match(await page.$eval('#qaLeft h4',el=>el.innerText),new RegExp('^'+panel+' · F'));
    assert.equal(await page.$eval('[data-filter=component]',el=>el.getAttribute('aria-pressed')),'true');
    assert(await page.$('#qaLeft .qaRefs .qaSource'));
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.select('#qaCohort',panel);
    assert.equal((await page.$$('[data-qid]')).length,6);
    assert.equal((await page.$$('[data-qid^="'+panel+'_"]')).length,6);
  }
  // A deep link must resolve even when the previous source or search would hide it.
  await page.goto(url+'#library/W16_EXT_06');
  await page.waitForFunction(()=>document.querySelector('#qaView .qaOrigin code')?.textContent==='W16_EXT_06',{timeout:5500});
  await page.click('[data-filter="official"]');
  await page.waitForSelector('.qaExample');
  await page.select('#qaLeft .qaRound','W7');
  assert.match(await page.$eval('#qaLeft h4',e=>e.innerText),/^W7/);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const b=await puppeteer.launch({args:chromium.args,executablePath:await chromium.executablePath(),headless:true,protocolTimeout:150000});
  try{const p=await b.newPage();await libraryTest(p,false);await libraryTest(p,true);}
  finally{await b.close();}
})().catch(err=>{console.error(err);process.exitCode=1});
