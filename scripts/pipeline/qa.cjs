// Run after python -m scripts.pipeline_report. Requires puppeteer-core and @sparticuz/chromium.
const pp=require('puppeteer-core'),chrome=require('@sparticuz/chromium'),url=require('url'),path=require('path'),assert=require('assert');
(async()=>{let b=await pp.launch({args:chrome.args,executablePath:await chrome.executablePath(),headless:true,protocolTimeout:180000});
try{let p=await b.newPage();let errors=[];
p.on('pageerror',e=>{console.error('err',e.message);errors.push(e.message)});
p.on('request',r=>{if(r.url().startsWith('http'))errors.push(r.url())});
p.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,200))});
await p.setViewport({width:1380,height:930});
await p.goto(url.pathToFileURL(path.resolve('data/pipeline/MedHarness-W16-W17.html')).href);
await p.waitForSelector('.binding.current',{timeout:7000});
await p.screenshot({path:'data/pipeline/first.png'});
console.log('labels',await p.evaluate(()=>[document.querySelector('#selectedFinding h3').innerText,document.querySelector('.node.on').innerText,document.body.scrollWidth]));
await p.click('[data-foldmap="toggle"]');
await p.waitForSelector('#diagram:not([hidden])');
assert.equal(await p.$$eval('button.mapNode',nodes=>nodes.length),20);
await p.screenshot({path:'data/pipeline/map.png'});
await p.click('[data-map="7"]');
assert.equal(await p.$eval('#step h2',n=>n.innerText),'Claim Verifier');
await p.click('[data-w="17"]');
await p.waitForFunction(()=>document.querySelector('#question').value==='8');
await p.select('#question','5');
await p.waitForFunction(()=>document.querySelector('#question').value==='5');
await p.click('#mapbar [data-module="final"]');
assert((await p.$eval('#detail',n=>n.innerText)).includes('最终没有留下句子'));
await p.click('[data-arm="A"]');
await p.waitForFunction(()=>document.querySelectorAll('[data-sentence]').length===2);
await p.click('[data-foldmap="close"]');
await p.waitForSelector('#diagram[hidden]');

let all=await p.evaluate(async()=>{
 let stats={arms:0,modules:0,ev:0,sentences:0},bad=[],tags=new Set();
 const sane=(v,n)=>{v=v.replace(/(are|is) undefined[.]/g,"");if(String(v).includes('undefined')||String(v).includes('[object Object]')){bad.push([n,v.match(/.{0,40}(undefined|\[object Object\]).{0,50}/)?.[0]])}};
 for(let ver of [16,17])for(let j=1;j<=12;j++)for(let arm in variants[ver]){
  try{
   await start(ver,j,arm,'final');
   if(path.length!==new Set(path.map(n=>n.code)).size)bad.push([ver,j,arm,'duplicate node',path.map(n=>n.code)]);
   if(get().events.length!==path.reduce((k,n)=>k+n.ev.length,0))bad.push([j,'events']);
   if(document.querySelectorAll('#detail [data-sentence]').length!==get().final.length)bad.push([j,'final']);
   const expansion=path.find(n=>n.code==='expand');
   if(!nodeText(expansion).includes('36 个片段')||!resultList(expansion).includes('扩检时选中的片段 · 36 行'))bad.push([ver,j,arm,'expansion size']);
   if(ver===17&&j===10){
    if(JSON.stringify(get().stats.expanded)!=='[true,true,false,false]'||!resultList(expansion).includes('核验时才追加的引文'))bad.push([arm,'historical append']);
   }
   if(!resultList(path.find(n=>n.code==='draft')).includes('3 次生成 · 2 条重写日志 · 1 次统计区间检查'))bad.push([ver,j,arm,'draft count']);
   if(ver===17&&j===8&&arm==='R'){
    const baseline=get('A').final.at(-1),early=get('R').final.at(-1);
    if(baseline.support!=='partial'||early.support!=='full'||JSON.stringify(baseline.spans)!==JSON.stringify(early.spans))bad.push(['window comparison']);
   }
   const map = Array.from(document.querySelectorAll('button.mapNode'),n=>+n.dataset.map);
   if(map.length!==path.length||map.some((n,i)=>n!==i))bad.push([ver,j,arm,'map order',map]);
   for(const [offset,e] of get().events.entries()){
    if(e.n!==offset+1||!path[e.node].ev.includes(e))bad.push([ver,j,arm,'event index',e.n]);
   }
   stats.arms++;stats.ev+=get().events.length;stats.sentences+=get().final.length;
   for(const n of path){cur=n.code;stats.modules++;tags.add(cur);let z=renderStage(n);
    if(z.includes('[object Object]')||z.includes('undefined'))sane(z,[ver,j,arm,cur]);
    if(z.includes('未保存在此题'))bad.push([ver,j,arm,cur,'missing span']);
    let compare=comparePane();sane(compare,[ver,j,arm,cur,'compare']);promptPane(n);
   }
  }catch(e){bad.push([ver,j,arm,cur,e.message,e.stack.slice(0,220)])}
 }
 return {stats,bad:bad.slice(0,20),nbad:bad.length,tags:[...tags]}
});
require('fs').writeFileSync('data/pipeline/errors.json',JSON.stringify(all,null,2)); console.log(JSON.stringify(all));
for(let width of [1380,390,320]){
 await p.setViewport({width,height:880});
 const z=await p.evaluate(async()=>{
 const errs=[];
 document.querySelector('#diagram').hidden=false;
 for(let [v,j,x,nd] of [[16,6,'D','graph'],[16,6,'C','graph'],[17,8,'R','coverage'],[17,8,'R','final'],[17,5,'R','recheck'],[17,3,'R','claim'],[17,11,'R','final'],[17,10,'B','dependency']]){
 await start(v,j,x,nd);for(let m of ['flow','events','prompts','compare']){mode=m;drawPanel();if(document.documentElement.scrollWidth>innerWidth+1)errs.push([j,nd,m,document.documentElement.scrollWidth]);}
 }
 await switchTab('story');if(document.documentElement.scrollWidth>innerWidth+1)errs.push(['story',document.documentElement.scrollWidth]);
 const ids=[...document.querySelectorAll('#story [data-open]')].map(b=>b.dataset.open);
 for(const t of ids){let [v,j,x,k]=t.split('/');await start(+v,+j,x,k);if(cur!==k)errs.push(['link',t,cur]);}
 await start(16,6,'D','graph');return {errs:errs.slice(0,4),links:ids.length}
 });
 console.log('view',width,z);
 if(z.errs.length)errors.push('layout');
 if(width===390)await p.screenshot({path:'data/pipeline/phone.png'});
}
await p.setViewport({width:1380,height:910});
await p.evaluate(()=>{document.querySelector('[data-fid="3"]').click()});
assert.match(await p.$eval('#selectedFinding h3',n=>n.innerText),/^F3 .*22321770/);
await p.evaluate(()=>focusEvent(157));
assert(await p.$eval('#ev157',n=>n.open));
for(const v of [16,17]){
 await p.evaluate(v=>switchTab('old'+v),v);
 await p.waitForFunction(()=>document.querySelector('#prior iframe')!==null);
 let f=await (await p.$('#prior iframe')).contentFrame();await f.waitForSelector('#active',{timeout:7000});
 assert.equal(await f.$eval('#pick',n=>n.value),v===16?'W16_EXT_06':'W17_EXT_08');
}
assert.deepStrictEqual(all.stats,{arms:120,modules:2184,ev:19964,sentences:661});
assert.equal(all.nbad,0);
assert.deepStrictEqual(errors,[]);
}finally{await b.close()}})()
