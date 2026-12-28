'use strict';
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const base=process.argv[2]||pathToFileURL(path.resolve(__dirname,'../design/AlgaDoc.html')).href;
const dir=process.env.ALGADOC_SHOTS;
const db=require('../design/globe/assets/AlgaDoc-species.json'),taxa=require('../design/globe/assets/AlgaDoc-taxa.json');
const percent=x=>x==null?'—':x<.01?'<1%':x>.99?'>99%':Math.round(x*100)+'%';
async function check(b,width,height){
 const touch=width<560;
 const p=await b.newPage({viewport:{width,height},deviceScaleFactor:dir&&touch?2:1,isMobile:touch,hasTouch:touch,reducedMotion:'reduce',locale:'en-GB'});
 const q=s=>p.locator(s),errors=[];
 p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(32000);
 if(base.startsWith('file:'))await p.context().setOffline(true);
 const shot=async name=>{
   if(!dir||width===320)return;
   fs.mkdirSync(dir,{recursive:true});await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(320);
   await p.screenshot({path:path.join(dir,'AlgaDoc-'+name+'-'+width+'.png'),animations:'disabled'});
 };
 const fits=async code=>{
   const problems=await p.evaluate(()=>{
     const issues=[];
     if(document.documentElement.scrollWidth>innerWidth+1)issues.push('page');
     for(const node of document.querySelectorAll('#controls, #reading, .ab-grid,.ab-table-head, .ab-species, .ab-species summary, .ab-profile, #controls button, #controls select')){
       const r=node.getBoundingClientRect(),cs=getComputedStyle(node);
       if(!r.width||!r.height||cs.visibility==='hidden')continue;
       if(r.left< -1||r.right>innerWidth+1||node.scrollWidth>node.clientWidth+2&&cs.textOverflow!=='ellipsis')issues.push(node.id||node.className||node.tagName);
     }
     return issues;
   });
   assert.deepEqual(problems,[],code+' '+width+' '+problems.join(','));
 };
 try{
   const url=code=>new URL('AlgaDoc-bloom.html?site='+code,base).href;
   await p.goto(url('zurich'),{waitUntil:'domcontentloaded'});
   await q('#reading .ab-local').waitFor();await fits('zurich');await shot('Zurich');
   const visited=new Set();
   for(const s of db.stations){
     const key=[s.medium,s.country,s.name].join('/');
     await q(visited.has(key)?'#localStation':'#station').selectOption(s.id);visited.add(key);
     const el=q('#reading .ab-local');
     assert.equal(await q('#reading h2').innerText(),s.name);
     assert((await q('#reading .head').innerText()).includes(s.location));
     if(!base.startsWith('file:'))assert.equal(new URL(p.url()).searchParams.get('site'),s.id);
     const high=s.windows.every(w=>w.high?.estimates.length),group=high?'high':'season';
     const top=[...new Set(s.windows.flatMap(w=>(w[group]?.estimates||[]).slice(0,2).map(x=>x.code)))];
     assert.deepEqual(await el.locator('summary i').allTextContents(),top.map(code=>taxa[code].name),s.id);
     assert.deepEqual(await el.locator('summary b').allTextContents(),top.flatMap(code=>s.windows.map(w=>percent(w[group]?.estimates.find(x=>x.code===code)?.chance))),s.id);
     assert.equal(await q('#view a').evaluateAll((links,u)=>links.some(a=>a.href===u),s.url),true,s.id);
     await fits(s.id);
     const shotName={'ca-scrippspier':'Scripps','inba-aso':'Inba','taihu-thl00':'Taihu'}[s.id];
     if(shotName){await p.evaluate(()=>scrollTo(0,0));await shot(shotName)}
     if(s.id==='ca-scrippspier'){
       await el.locator('summary').first().click();await fits(s.id);assert.match(await el.innerText(),/seasons/);assert.match(await el.innerText(),/filter impact/i);
       const [download]=await Promise.all([p.waitForEvent('download'),q('#save').click()]);
       const report=JSON.parse(fs.readFileSync(await download.path(),'utf8'));assert.equal(report.station.site,s.id);
       await q('#archive').click();assert.match(await q('#reading').innerText(),/sample archive/i);
       await q('#current').click();assert.equal(await q('#station').inputValue(),s.id);
     }
   }
   for(const id of ['inba-jousuidou','ca-scrippspier']){
     await p.goto(url(id),{waitUntil:'domcontentloaded'});await q('#reading .ab-local').waitFor();assert.equal(await q('#station').inputValue(),id);
   }
   console.log('AlgaDoc species cards and station switch passed',width,db.stations.length);
   if(width!==320){
     await p.addInitScript(()=>{
       window.textures=[];
       const gl=WebGL2RenderingContext.prototype,orig=gl.texImage2D;
       gl.texImage2D=function(...args){
         const src=args[5],width=src?.width;
         if(width>=4096)window.textures.push([width,document.getElementById('loading')?.hidden,src?.src?.endsWith('/earth.jpg')]);
         return orig.apply(this,args);
       };
     });
     await p.goto(base,{waitUntil:'domcontentloaded'});await q('#loading').waitFor({state:'hidden'});
     const tex=await p.evaluate(()=>window.textures);
     assert(tex.some(([w,hidden,earth])=>w===8192&&!hidden&&(earth||base.startsWith('file:'))),JSON.stringify(tex));
     assert(tex.some(([w,hidden])=>w===6144&&!hidden),JSON.stringify(tex));
     if(!base.startsWith('file:'))await p.waitForFunction(()=>document.querySelector('#list .site [data-state]'));
     const flags=await q('.lake-pin .flag:visible').allTextContents();
     if(base.startsWith('file:')){
       assert.deepEqual(flags,['Kinneret','Baikal','Malawi']);
       assert.equal(await q('#list .site').count(),5);
       assert.match(await q('#exploreNote').innerText(),/Archived checks/);
     }
     assert.equal(await q('#list [data-state=unknown],.lake-pin[data-state=unknown]:visible').count(),0);
     const pins=await q('.lake-pin:visible').evaluateAll(nodes=>nodes.map(pin=>{
       const dot=pin.querySelector('i'),flag=pin.querySelector('.flag'),stem=pin.querySelector('.stem');
       const a=pin.getBoundingClientRect(),d=dot.getBoundingClientRect();
       const css=getComputedStyle(dot);
       const hit=document.elementFromPoint(d.x+d.width/2,d.y+d.height/2)?.closest('button');
       return hit===pin&&d.width>0&&d.width===d.height&&css.borderRadius==='50%'&&
         Math.abs(a.x+a.width/2-d.x-d.width/2)<1&&Math.abs(a.y+a.height/2-d.y-d.height/2)<1&&
         getComputedStyle(flag,'::before').content==='none'&&getComputedStyle(stem,'::after').content==='none';
     }));
     assert(pins.length>0&&pins.every(Boolean),'Each lake has one round marker at its coordinates');
     if(dir&&!base.startsWith('file:'))await p.waitForFunction(()=>document.querySelector('#list .site .badge[data-state]'),null,{timeout:12000}).catch(()=>{});
     await shot('Earth');
     await q('#query').fill('Zurich');await q('#matches [data-species="zurich"]').waitFor();
     await q('#query').fill('Lingulodinium polyedra');await q('#matches [data-species="ca-scrippspier"]').waitFor();
     await q('#clear').click();
     await q('#list button').filter({hasText:'Kinneret'}).first().click();
     await q('#algaeBrief[data-lake="1414"] .ab-grid').waitFor();
     await p.waitForFunction(()=>!document.getElementById('atlas').classList.contains('flying'));
     await q('#tag').waitFor();await p.waitForTimeout(1200);assert(!await q('#station').isVisible());
     if(dir)await p.waitForFunction(()=>!document.querySelector('#tag').textContent.includes('Checking'),null,{timeout:12000}).catch(()=>{});
     assert(await q('#tag').evaluate(tag=>{
       const dot=getComputedStyle(tag,'::before');
       return dot.width===dot.height&&dot.borderRadius==='50%'&&dot.clipPath==='none';
     }),'Shoreline indicator should be a dot');
     await shot('Kinneret');
     await q('#next').click();await q('#algaeBrief[data-lake="1261"] .ab-browse').click();
     await q('#matches [data-species="ca-scrippspier"]').waitFor();
     await p.waitForFunction(()=>!document.getElementById('atlas').classList.contains('flying'));
     await q('#query').fill('Scripps');
     await q('#matches [data-species="ca-scrippspier"]').click();
     await q('#reading .ab-local').waitFor();assert.equal(await q('#station').inputValue(),'ca-scrippspier');
     console.log('AlgaDoc earth texture, markers and species search passed',width);
   }
   assert.deepEqual(errors,[]);
 }finally{await p.close()}
}
(async()=>{
 const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{for(const dims of [[390,844],[320,568],[1440,900]])await check(b,...dims)}
 finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
