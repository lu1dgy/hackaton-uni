// Exercise the original outlook renderer with a small in-memory DOM, without a network.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(__dirname+'/AlgaDoc-Kinneret.html','utf8');
const scripts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
const nodes=new Map();
class Element {
  constructor(){this.dataset={};this.style={};this.children=[];this.classes=new Map();this.options=[];}
  setAttribute(){}
  addEventListener(){}
  appendChild(x){this.children.push(x)}
  append(x){this.appendChild(x)}
  after(x){this.next=x}
  replaceChildren(){this.children=[]}
  showModal(){this.open=true}
  getContext(){return {fillRect(){}}}
  add(x){this.options.push(x)}
  set value(v){this.selectedIndex=Number(v)}
  querySelector(sel){if(!this.classes.has(sel))this.classes.set(sel,new Element());return this.classes.get(sel)}
  querySelectorAll(sel){return [0,1,2].map(i=>this.querySelector(sel+i))}
  set innerHTML(s){this.markup=s;for(const m of s.matchAll(/ id="([^"]+)"/g)) nodes.set(m[1],new Element())}
  get innerHTML(){return this.markup}
}
const document={body:new Element(),createElement:()=>new Element(),getElementById:id=>nodes.get(id)||null};
for(const id of ['openForecasts','openOutlook'])nodes.set(id,new Element());
const context=vm.createContext({document,Option:class{constructor(name){this.name=name}},window:{addEventListener(){}},
 location:{protocol:'file:',hash:''},innerWidth:390,clearTimeout,console});
for(const s of scripts)vm.runInContext(s.replace("catch{el('view').textContent='The outlook archive could not be opened.';}","catch(e){throw e}"),context);
setImmediate(()=>{
 const root=nodes.get('ol-view');
 assert.match(root.markup,/Kinneret/);
 assert.match(root.markup,/In 14 days/);
 assert.match(root.markup,/In 30 days/);
 const panel=root.querySelector('.ol-pair').next;
 assert.equal(panel.id,'kinneret-lab');
 assert.equal(panel.querySelector('.kl-scores').children.length,5);
 const select=panel.querySelector('select');
 assert.equal(select.options.length,108);
 assert.equal(panel.querySelector('.kl-target').textContent,'Target sample · 2020-12-03');
 select.selectedIndex=0;select.onchange();
 assert.equal(panel.querySelector('.kl-target').textContent,'Target sample · 2017-01-12');
 assert.deepEqual(panel.querySelectorAll('.kl-predictions span').map(x=>x.textContent),['0.0032','0.0190','0.0060']);
 panel.querySelector('.kl-peak').onclick();
 assert.equal(panel.querySelector('.kl-target').textContent,'Target sample · 2019-10-03');
 assert.deepEqual(panel.querySelectorAll('.kl-predictions span').map(x=>x.textContent),['0.0035','0.0910','0.0070']);
 assert.match(panel.markup,/Review the station sample alongside the lake outlook/);
 assert.match(panel.markup,/4 \/ 7/);
 assert.match(panel.querySelector('.kl-verdict').textContent,/missed/);
 panel.querySelector('.kl-hit').onclick();
 assert.match(panel.querySelector('.kl-verdict').textContent,/detected/);
 assert.equal(panel.querySelector('.kl-target').textContent,'Target sample · 2017-02-23');
 const src=scripts[1].split('const mountKinneretStudy = ')[1].split(' const dialog=')[0];
 const mount=vm.runInContext(src,context);
 const missing=new Element();
 mount(missing,{lake_id:1414,issued:'2027-01-02'});
 assert.match(missing.querySelector('.ol-pair').next.markup,/unavailable for this release/);
 for(const record of [{lake_id:9},{lake_id:1414,replay:true}]){
   const other=new Element();mount(other,record);
   assert.equal(other.querySelector('.ol-pair').next,undefined);
 }
 console.log('PASS: original Kinneret card, both horizons, 108 selectable weeks, five scores, lake/replay isolation');
});
