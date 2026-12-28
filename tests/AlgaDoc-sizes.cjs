// Render the shared reference, including one-sided bounds and out-of-region examples.
'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const app=path.resolve(__dirname,'../design/globe');
const catalogue=require('../design/globe/assets/AlgaDoc-taxa.json');
async function check(browser,width){
  const p=await browser.newPage({viewport:{width,height:800}});
  const styles=['style.css','outlook.css'].map(file=>fs.readFileSync(path.join(app,file),'utf8')).join('\n');
  await p.setContent('<!doctype html><html lang="en"><style>'+styles+'</style><body><dialog id="outlook" open><div class="ol-content"></div></dialog></body></html>');
  await p.evaluate(rows=>window.atlasFiles={'assets/AlgaDoc-taxa.json':rows},catalogue);
  await p.addScriptTag({path:path.join(app,'taxa.js')});
  await p.evaluate(()=>{
    document.querySelector('.ol-content').innerHTML=taxonReference.panel();
    taxonReference.connect(null);
  });
  await p.locator('#taxon-ref summary').click();
  const input=p.locator('#taxon-ref input[type=number]'),picker=p.locator('#taxon-ref select');
  await input.fill('-2');
  assert.equal(await input.getAttribute('aria-invalid'),'true');
  await input.fill('20');
  const failed=await picker.evaluate(s=>[...s.options].map(o=>{
    s.value=o.value;
    s.dispatchEvent(new Event('change'));
    const profile=document.querySelector('.ol-profile'),table=profile.querySelector('table');
    return [o.value,profile.scrollWidth-profile.clientWidth,table.scrollWidth-table.parentElement.clientWidth,
      /undefined|null|\p{Script=Cyrillic}/u.test(profile.textContent)];
  }).filter(([,a,b,c])=>a>2||b>2||c));
  assert.deepEqual(failed,[]);
  const note=p.locator('.ol-profile');
  await picker.selectOption('M46');
  assert.match(await note.innerText(),/Southern Yellow Sea/);
  assert.match(await note.innerText(),/Up to 9000/);
  assert.deepEqual(await note.locator('tbody td:last-child').allTextContents(),['Smaller','—']);
  await picker.selectOption('F09');
  assert.match(await note.innerText(),/Colony span/);
  assert.match(await note.innerText(),/Missing measurements/);
  assert.deepEqual(await note.locator('tbody td:last-child').allTextContents(),['Smaller','Larger','—']);
  if(process.env.ALGADOC_SHOTS){
    await note.evaluate(el=>el.scrollIntoView());
    await p.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-taxon-sizes-'+width+'.png')});
  }
  await picker.selectOption('C01');
  await input.fill('100');
  assert.deepEqual(await note.locator('tbody td:last-child').allTextContents(),['Smaller','Overlaps']);
  await picker.selectOption('M10');
  assert.match(await note.innerText(),/Chain length/);
  assert.doesNotMatch(await note.innerText(),/Filament length/);
  console.log(width,Object.keys(catalogue).length,'profiles passed');
  await p.close();
}
(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER||'chrome'});
  try{for(const width of [320,390,1360])await check(browser,width)}
  finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
