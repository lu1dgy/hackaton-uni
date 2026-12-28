'use strict';
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const base=process.argv[2]||pathToFileURL(path.resolve(__dirname,'../design/AlgaDoc.html')).href;
const dir=process.env.ALGADOC_SHOTS;
const outlook=require('../design/globe/assets/AlgaDoc-outlook.json');
async function check(b,width,height,touch){
 const p=await b.newPage({viewport:{width,height},deviceScaleFactor:dir&&touch?2:1,isMobile:touch,hasTouch:touch,reducedMotion:'reduce',locale:'en-GB'});
 const q=s=>p.locator(s),errors=[];
 p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(35000);
 if(base.startsWith('file:'))await p.context().setOffline(true);
 const shot=async name=>{
   if(!dir)return;
   fs.mkdirSync(dir,{recursive:true});
   await p.evaluate(()=>document.fonts.ready);
   await p.waitForTimeout(450);
   await p.screenshot({path:path.join(dir,'AlgaDoc-'+name+'-'+width+'.png'),animations:'disabled'});
 };
 const fits=async root=>{
   const problems=await q(root).evaluate(el=>{
     const issues=[];
     for(const node of [el,...el.querySelectorAll('button,summary,details,select,.ab-grid,.ab-profile,.ab-species,.ab-record')]){
       const r=node.getBoundingClientRect(),cs=getComputedStyle(node);
       if(!r.width||!r.height||cs.visibility==='hidden')continue;
       if(r.left< -1||r.right>innerWidth+1||node.scrollWidth>node.clientWidth+2&&cs.textOverflow!=='ellipsis')issues.push(node.id||node.className||node.tagName);
     }
     return issues;
   });
   assert.deepEqual(problems,[],root+' '+width+' '+problems.join(','));
 };
 try{
   await p.goto(base,{waitUntil:'domcontentloaded'});await q('#loading').waitFor({state:'hidden'});
   await fits('#forecastRoutes');await shot('Globe');
   await q('#list button').filter({hasText:'Kinneret'}).first().click();
   await q('#algaeBrief[data-lake="1414"] .ab-grid').waitFor();
   const labels=await q('.ab-grid strong').allTextContents();
   assert.deepEqual(labels,outlook.examples[1414].windows.map(w=>Math.round(100*w.probability)+'%'));
   assert.doesNotMatch(await q('#algaeBrief').innerText(),/2012|NDCI/);
   assert.equal(await q('#algaeBrief .ab-conditional .ab-species').count(),2);
   const odds=await q('#algaeBrief .ab-species summary b').allTextContents();
   const verdicts=await q('#algaeBrief .ab-verdict b').allTextContents();
   const checks=await q('#algaeBrief .ab-accuracy b').allTextContents();
   if(outlook.issued==='2026-12-28'){
     assert.deepEqual(odds,['61%','52%','50%','62%']);
     assert.deepEqual(verdicts,['Unlikely','Leans no']);assert.deepEqual(checks,['80%','58%']);
   }
   await p.waitForFunction(()=>!document.getElementById('atlas').classList.contains('flying'));
   await p.waitForTimeout(1200);
   await fits('#detail');await shot('Overview');
   await q('.ab-species summary').first().click();
   await q('.ab-profile p').filter({hasText:/filter impact/i}).first().waitFor();
   assert.match(await q('.ab-profile').first().innerText(),/filter impact/i);
   if(touch)assert(await q('.ab-record>span').evaluate(e=>e.getBoundingClientRect().top>=e.closest('#detail').getBoundingClientRect().top),'Conditional species heading was cut off');
   await fits('#detail');await shot('Species');
   await q('.ab-species summary').first().click();
   await q('.ab-checks summary').click();
   assert.match(await q('.ab-checks').innerText(),/across many lakes/);
   assert.match(await q('.ab-checks').innerText(),/equal weight/);
   await fits('#detail');await q('.ab-checks summary').click();
   await q('#pointReadings summary').click();
   await q('#quicklook .summary').first().waitFor();
   await fits('#pointReadings');
   await q('#openOutlook').click();
   await q('#ol-observations').waitFor();
   assert.deepEqual(await q('.ol-pair .ol-num').allTextContents(),labels);
   assert.equal(await q('#ol-date').isVisible(),false);
   await q('#ol-algae .ab-species').first().waitFor();
   assert.deepEqual(await q('#ol-algae .ab-species summary b').allTextContents(),odds);
   assert.deepEqual(await q('.ol-verdict').allTextContents(),verdicts);
   await fits('#ol-algae');await shot('Lake-outlook');
   await q('#ol-close').click();
   await q('#next').click();await q('#algaeBrief[data-lake="1261"]').waitFor();
   assert.equal(await q('#algaeBrief .ab-species').count(),0);
   assert.doesNotMatch(await q('#algaeBrief').innerText(),/Aulacoseira|Pantocsekiella/);
   await q('[data-mode=paper]').click();await fits('#detail');
   await p.goto(new URL('AlgaDoc-bloom.html',base).href);
   await q('#reading').waitFor();
   assert.deepEqual(await q('#reading .ab-grid strong').allTextContents(),labels);
   assert.doesNotMatch(await q('main').innerText(),/2012|Historical replay/);
   assert.deepEqual(await q('#reading .ab-species summary b').allTextContents(),odds);
   assert.deepEqual(await q('#reading .ab-accuracy b').allTextContents(),checks);
   await fits('#reading');await shot('Bloom-forecast');
   await q('.ab-species summary').first().click();await fits('#reading');
   await q('.ab-species summary').first().click();
   await q('#station').click();await shot('Locations');await p.keyboard.press('Escape');
   await q('#station').selectOption('nokomis');
   assert.match(await q('#reading').innerText(),/Karenia brevis/);await shot('Marine');
   assert.equal(await q('#leads button span').count(),3);
   assert.equal(await q('#leads [aria-pressed=true] span').textContent(),await q('#reading .value').textContent());
   await q('[data-lead="30"]').click();
   assert.equal(await q('#leads [data-lead="30"] span').textContent(),await q('#reading .value').textContent());
   assert.doesNotMatch(await q('#reading').innerText(),/Peridinium|Aulacoseira/);
   await q('#archive').click();await q('#show').waitFor();
   assert.equal(await q('#issue').isVisible(),true);
   assert.deepEqual(errors,[]);
   console.log('AlgaDoc overview and forecasts passed',width,height,touch?'touch':'desktop');
 }finally{await p.close()}
}
(async()=>{
 const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{for(const dims of [[1440,900,false],[390,844,true]])await check(b,...dims)}
 finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
