'use strict';
// Only local action levels can trigger service. Satellite values and taxon
// reference ranges deliberately have no path to the maintenance decision.
const AlgaDocFilter=(()=>{
  const stages={
    cartridge:'Disposable cartridge',screen:'Intake screen',
    media:'Granular media filter',membrane:'Microfiltration / ultrafiltration'
  };
  const sources={
    drinking:'https://www.epa.gov/ground-water-and-drinking-water/summary-cyanotoxins-treatment-drinking-water',
    ro:'https://www.dupont.com/content/dam/water/amer/us/en/water/public/documents/en/RO-NF-FilmTec-Manual-45-D01504-en.pdf#page=61'
  };
  const numeric=['cell50','cell90','colony50','colony90','opening','cells_ml','colonies_ml',
    'water_c','air_c','salinity','chl','raw_ntu','post_ntu','post_trigger','flow_m3h','drop_kpa',
    'drop_trigger','sdi15','sdi_trigger'];
  const dateOK=s=>/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
  const today=()=>new Date().toISOString().slice(0,10);
  const has=s=>typeof s==='string'&&s.trim().length>0;
  function assess(v,day=today()){
    if(!dateOK(day)||!dateOK(v.date)||v.date>day)throw Error('Enter a valid observation date through today in UTC.');
    if(!has(v.intake)||!has(v.source))throw Error('Identify the intake, filter and local report.');
    if(!Object.hasOwn(stages,v.stage)||!['drinking','ro'].includes(v.plant))throw Error('Choose the plant and filter stage.');
    for(const k of numeric){
      const x=v[k];
      if(x==null)continue;
      if(!Number.isFinite(x)||x<0&&!['water_c','air_c'].includes(k))throw Error('Check the number and unit for '+k+'.');
      if(!x&&(/50$|90$|_trigger$/.test(k)||k==='opening'))throw Error('Dimensions and action levels must be positive.');
      if(k.startsWith('sdi')&&x>100/15)throw Error('Verify the SDI test duration and value. Use SDI for 15 minutes only.');
    }
    if(v.plant!=='ro'&&(v.sdi15!=null||v.sdi_trigger!=null))throw Error('SDI here applies to the reverse osmosis feed only.');
    if(v.due&&(!dateOK(v.due)||v.stage!=='cartridge'))throw Error('Check the due date for this disposable cartridge.');
    const sizes={};
    for(const key of ['cell','colony']){
      const d50=v[key+'50']??null,d90=v[key+'90']??null;
      if(d50!=null&&d90!=null&&d50>d90)throw Error('The '+key+' D90 must be at least D50.');
      if((d50!=null||d90!=null)&&v[key==='cell'?'cells_ml':'colonies_ml']===0)throw Error('Verify the zero count for measured '+key+' diameters.');
      const compare=x=>x==null||v.opening==null?null:x===v.opening?'at':x>v.opening?'above':'below';
      sizes[key]={d50_um:d50,d90_um:d90,d50_vs_opening:compare(d50),d90_vs_opening:compare(d90)};
    }
    const historical=v.date!==day,procedure=has(v.procedure),cartridge=v.stage==='cartridge';
    const pressureReady=procedure&&v.drop_kpa!=null&&v.drop_trigger!=null&&v.flow_m3h>0&&v.comparable===true;
    const check=(value,trigger)=>procedure&&value!=null&&trigger!=null?value>=trigger:null;
    const flags={
      delta_p:pressureReady?v.drop_kpa>=v.drop_trigger:null,
      scheduled:cartridge&&procedure&&v.due?v.date>=v.due:null,
      filtrate:check(v.post_ntu,v.post_trigger),
      ro_feed:v.plant==='ro'?check(v.sdi15,v.sdi_trigger):null
    };
    const gaps=[];
    if(!procedure)gaps.push('Site procedure or manufacturer reference missing.');
    if(v.drop_kpa==null||v.drop_trigger==null)gaps.push('Pressure drop or site action level missing.');
    if(!(v.flow_m3h>0)||v.comparable!==true)gaps.push('Verify flow and operating conditions for the pressure comparison.');
    if(cartridge&&!v.due)gaps.push('No scheduled change date supplied.');
    if(flags.filtrate==null)gaps.push('No complete filtrate turbidity check.');
    if(v.plant==='ro'&&flags.ro_feed==null)gaps.push('No complete SDI₁₅ check at the RO feed.');
    const service=flags.delta_p||flags.scheduled;
    const breakthrough=flags.filtrate||flags.ro_feed;
    const notices=[];
    if(breakthrough&&!historical)notices.push(v.plant==='ro'
      ?'Review upstream pretreatment and RO feed quality with the operator. Check for bypass or breakthrough under the site procedure.'
      :'Review the filtration train and confirm effluent quality under the site procedure.');
    if(flags.delta_p)notices.push('The pressure drop reached the action level at the reported operating point.');
    if(flags.scheduled)notices.push('The site change date was reached.');
    let status='incomplete',action='Complete the local checks';
    if(historical){
      status='historical';action='Historical review only';
      notices.unshift('Obtain a new reading and confirm the current service record before acting.');
    }else if(service){
      status=cartridge?'replacement_review':'service_review';
      action={cartridge:'Review cartridge replacement now',media:'Review backwash under the site procedure',
        screen:'Inspect the screen for cleaning',membrane:'Review membrane pretreatment service'}[v.stage];
      notices.push('Confirm readings and follow the approved procedure for this stage.');
    }else if(breakthrough){
      status='pretreatment_review';action='Check pretreatment now';
    }else if(!gaps.length){
      status='below_triggers';action='Continue scheduled checks';
      notices.push('The reported readings are below the entered action levels.');
    }
    const reduction=v.raw_ntu>0&&v.post_ntu!=null?100*(1-v.post_ntu/v.raw_ntu):null;
    return {reviewed_utc:day,reading_utc:v.date,status,action,notices,gaps,flags,sizes,
      turbidity_reduction_pct:Number.isFinite(reduction)?reduction:null,
      basis:'Operator report and local action levels only',guidance:sources[v.plant],
      clogging_probability:null,water_safety:null};
  }
  return {assess,stages,numeric,sources,today};
})();
if(typeof module!=='undefined')module.exports=AlgaDocFilter;
