const fs=require('node:fs'), assert=require('node:assert/strict');
const {assess}=require('./AlgaDoc-solutions.js');
const card={lake_id:77,issued:'2026-12-28',scope:'lake'};
const optical={...card,ndci_review:{issued:card.issued,max_age_days:10,lake:{day:'2026-12-27',status:'ok',delta:0.08,flag:true}}};
const report={date:'2026-12-26',source:'Synthetic audit',lake_id:77};
const fish={bloom:'yes',edible:'yes',constraint:'fish',habitat:'yes'};
const cases=[
['A',optical,null,'gap gap gap'],
['B',card,{bloom:'no',load:'yes',feasible:'yes'},'hold hold hold'],
['C',optical,{bloom:'no'},'hold hold hold'],
['D',card,{...fish,edible:'no'},'gap hold hold'],
['E',card,fish,'gap hold candidate'],
['F',card,{bloom:'yes',load:'yes',feasible:'yes',edible:'yes',constraint:'scarce'},'candidate candidate hold'],
['G',card,{...fish,date:'2026-11-27'},'gap gap gap'],
['H',card,{...fish,lake_id:78},'gap gap gap'],
['I',card,{...fish,bloom:'unknown'},'gap hold investigate'],
['J',card,{...fish,habitat:'no',load:'no'},'hold hold hold'],
['K',card,{...fish,date:'2026-11-28'},'gap hold candidate'],
['L',card,{...fish,date:'2026-12-29'},'gap gap gap'],
['M',card,{...fish,source:' '},'gap gap gap'],
['N',card,{...fish,constraint:'unknown'},'gap investigate gap']
];
const log=cases.map(([id,input,fields,expected])=>{
 const entry=fields?{...report,...fields}:null;
 const {heading,why,options,candidate,local}=assess(input,null,null,entry);
 const actual=options.map(x=>x.status).join(' ');
 assert.equal(actual,expected); console.log(id,actual,heading);
 return {id,input,entry,heading,why,options,candidate,local};
});
fs.writeFileSync(require('node:path').join(__dirname,'scenarios.json'),JSON.stringify(log,null,2));
