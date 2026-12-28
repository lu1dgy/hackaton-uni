'use strict';
// The compact outlook reads the same issued probabilities as the full globe. No taxon is inferred.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const dir=path.resolve(__dirname,'../design/globe');
const read=f=>fs.readFileSync(path.join(dir,f),'utf8');
const assets=Object.fromEntries(['outlook','bloom','occurrences','taxa'].map(name=>{
 const file='assets/AlgaDoc-'+name+'.json';return [file,JSON.parse(read(file))];
}));
const book=assets['assets/AlgaDoc-outlook.json'],catalogue=assets['assets/AlgaDoc-taxa.json'];
const clock=Date.parse(book.issued+'T12:00:00Z');
class Issued extends Date{constructor(...args){super(...(args.length?args:[clock]))}}
const api=vm.runInNewContext(read('AlgaDoc-algae.js')+'\nAlgaDocAlgae',{window:{atlasFiles:assets},location:{protocol:'file:'},Date:Issued});
(async()=>{
 let dated=0;
 for(const [id,row] of Object.entries(book.catalogue)){
   const v=await api.lake({lakeId:id});
   assert.equal(v.id,Number(id));
   for(const [i,w] of v.windows.entries()){
     assert.equal(w.lead,[14,30][i]);
     assert.equal(w.probability,row[9+i]==='ok'?row[7+i]:null,'Wrong lake or window '+id);
     assert.equal(Date.parse(w.start)-Date.parse(book.issued),w.lead*86400000);
   }
   const past=v.past;
   if(!past)continue;
   assert(past.last<=book.issued);
   for(const item of past.items)assert.equal(item.name,catalogue[item.code].name);
   if(past.station){
     const source=assets['assets/AlgaDoc-bloom.json'].stations.find(s=>s.id===past.station);
     assert.equal(source.lakeId,v.id);
     for(const item of past.items)assert(item.n>0&&item.n<=past.n);
   }else{
     const local=assets['assets/AlgaDoc-occurrences.json'].lakes[id];
     for(const item of past.items)assert(local.some(r=>r[0]===past.last&&r[1]===item.code));
     ++dated;
   }
 }
 const card=book.examples[1414];
 assert.equal(api.fromOutlook(1414,book,{...card,replay:true}),null);
 assert.equal(api.fromOutlook(1261,book,card),null);
 assert.equal(api.fromOutlook(1414,book,card,'2012-01-01'),null);
 const expired=api.fromOutlook(1414,book,card,'2099-12-31');
 assert.equal(expired.latest,null);assert.equal(expired.hasForecast,false);
 assert.equal(await api.lake({lakeId:999999999}),null);
 assert.equal(dated,Object.keys(book.taxon_by_lake).length);
 console.log('AlgaDoc checked',Object.keys(book.catalogue).length,'lake outlooks,',dated,'local occurrence series,',Object.keys(catalogue).length,'reference taxa');
})().catch(e=>{console.error(e);process.exitCode=1});
