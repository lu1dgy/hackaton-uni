'use strict';
// A screening rule for *which question to investigate*. It never changes an alert or forecast.
const AlgaDocSolutions=(()=>{
  const DAY=86400000, RECENT=30;
  const names={inflow:'Inflow control & filtration',zoo:'Zooplankton support',fish:'Fish stocking'};
  const guidance=[
    {label:'WHO · Nutrient sources',url:'https://cdn.who.int/media/docs/default-source/wash-documents/water-safety-and-quality/toxic-cyanobacteria-2/toxic-cyanobacteria-ch7.pdf#page=11'},
    {label:'WHO · Water exchange and food webs',url:'https://cdn.who.int/media/docs/default-source/wash-documents/water-safety-and-quality/toxic-cyanobacteria-2/toxic-cyanobacteria-ch8.pdf#page=36'},
    {label:'EPA · Filter limitations',url:'https://www.epa.gov/system/files/documents/2021-11/bmp-sand-and-organic-filters.pdf#page=4'}
  ];
  const date=s=>{
    if(typeof s!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(s))return NaN;
    const t=Date.parse(s+'T00:00:00Z');
    return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===s?t:NaN;
  };
  const age=(end,start)=>(date(end)-date(start))/DAY;
  const present=(end,start)=>age(end,start)>=0;
  const recent=(end,start)=>present(end,start)&&age(end,start)<=RECENT;
  const valid=v=>Number.isFinite(v)&&v>=0;
  const title=s=>s.replaceAll('_',' ');
  const fmt=v=>Number(v.toPrecision(5)).toString();
  const questions=[
    ['bloom','A local survey confirms a nuisance bloom'],
    ['load','Paired flow and nutrient samples identify a major incoming load'],
    ['feasible','An engineering review supports interception while preserving water exchange'],
    ['edible','Did native grazers consume the dominant algae in this survey?'],
    ['constraint','What limits grazing here?',[
      ['fish','Fish predation on grazers'],['scarce','Too few grazers for other reasons'],['none','No grazing deficit']
    ]],
    ['habitat','A fish survey finds few native predators and suitable habitat for them']
  ];
  function localReview(card,entry){
    if(!entry)return null;
    const source=typeof entry.source==='string'?entry.source.trim().slice(0,120):'';
    if(!source||entry.lake_id!==card.lake_id||!recent(card.issued,entry.date))return null;
    const local={lake_id:card.lake_id,date:entry.date,source};
    for(const [key,,choices] of questions){
      const allowed=choices?choices.map(x=>x[0]):['yes','no'];
      local[key]=allowed.includes(entry[key])?entry[key]:'unknown';
    }
    return local;
  }

  // Only use the current card and its own HydroLAKES record. Never project a taxon
  // profile, a plant pressure reading or a neighbouring lake onto this water body.
  function evidence(card,index,catalogue){
    const {issued,lake_id:id}=card;
    const loaded=index?.version===1&&present(issued,index.issued)&&!!index.lakes;
    const here=r=>r?.lake_id==null||r.lake_id===id;
    const row=loaded&&here(index.lakes[id])?index.lakes[id]||{}:{};
    const sources=new Map();
    function cite(code){
      const ref=index?.sources?.[code];
      if(ref?.url)sources.set(ref.url,{url:ref.url,label:ref.label||code});
    }
    const exchange=here(card.water_exchange)?card.water_exchange:null;
    const flow=[...(exchange?.records||[]),row.inflow].filter(f=>
      here(f)&&f?.kind==='inflow'&&f.unit==='m3/s'&&present(issued,f.latest?.[0])&&valid(f.latest[1])
    ).sort((a,b)=>b.latest[0].localeCompare(a.latest[0]))[0];
    if(flow?.url)sources.set(flow.url,{url:flow.url,label:flow.source});
    const residence=exchange?(exchange.status==='estimated'?exchange.residence_days:null):row.residence;
    if(valid(residence))cite('HydroLAKES');
    const nutrients=(row.nutrients||[]).filter(v=>here(v)&&present(issued,v.date)&&['mg P/L','mg N/L'].includes(v.unit)&&v.analyte&&(
      (valid(v.value)&&v.bound==null)||(valid(v.bound)&&v.value==null)
    ));
    for(const v of nutrients)cite(v.source);
    const dates=new Set(),sameMonth=new Set(),taxa=new Map();
    for(const [day,code,source] of row.taxa||[]){
      if(!present(issued,day))continue;
      dates.add(day);
      if(day.slice(5,7)===issued.slice(5,7))sameMonth.add(day);
      cite(source);
      const item=taxa.get(code);
      if(!item||item.day<day)taxa.set(code,{code,day,name:catalogue?.[code]?.name||code,source});
    }
    const species=[...taxa.values()].sort((a,b)=>b.day.localeCompare(a.day)||a.code.localeCompare(b.code));
    // A reference dimension suggests a question to ask. It is not a measurement
    // of local morphology or a reason to exclude a food-web option on its own.
    let morphology=null;
    for(const {code,day,name} of species){
      const ref=catalogue?.[code];
      if(ref?.group!=='Cyanobacterium')continue;
      const form=ref.size?.colony_diameter?'colonies':ref.size?.filament_width?'filaments':null;
      if(form){morphology={code,day,name,form};break}
    }
    const review=card.ndci_review;
    const lake=here(review)&&review?.issued===issued?review.lake:null;
    const optical=here(lake)&&lake?.status==='ok'&&present(issued,lake.day)&&age(issued,lake.day)<=review.max_age_days&&
      (!lake.held_by_date||present(issued,lake.held_by_date))&&
      Number.isFinite(lake.delta)&&typeof lake.flag==='boolean'?{day:lake.day,delta:lake.delta,flag:lake.flag,source:review.source}:null;
    const weeks=(card.windows||[]).filter(w=>here(w)&&w.status==='ok'&&(!w.input_date||present(issued,w.input_date))&&
      [14,30].includes(w.lead)&&valid(w.probability)&&w.probability<=1)
      .map(({lead,probability,mode,product})=>({lead,probability,mode,product}));
    return {archive:loaded?index.issued:null,flow:flow||null,residence_days:valid(residence)?residence:null,
      nutrients,species,taxon_dates:dates.size,matching_month_dates:sameMonth.size,morphology,
      reference_size:catalogue?Object.keys(catalogue).length:null,
      optical,weeks,sources:[...sources.values()]};
  }

  function observations(data,issued,local){
    const {optical,weeks,flow,nutrients,residence_days:res,species,taxon_dates:days}=data;
    const facts=[];
    if(optical){
      const note=!optical.flag?'Below the optical review threshold.':
        local?.bloom!=='no'?'Check this rise in the field.':
        optical.day===local.date?'The image and survey share a date. Compare their locations.':
        optical.day<local.date?'This image predates the field survey.':'This image postdates the field survey.';
      facts.push('Sentinel-2 · '+optical.day+' · NDCI change '+(optical.delta>0?'+':'')+fmt(optical.delta)+
        ' over the observed lake area. '+note);
    }
    if(weeks.length)facts.push('Chance of high weekly chlorophyll · '+weeks.map(w=>{
      const p=w.probability*100;
      return '+'+w.lead+' d '+(p<1?'<1':p>99?'>99':Number(p.toFixed(1)))+'%'+(w.mode==='season'?' (seasonal)':'');
    }).join(' · ')+'.');
    if(!weeks.length&&!optical)facts.push('No usable lake-wide NDCI comparison or chlorophyll forecast for this issue.');
    if(flow)facts.push('Inflow · '+flow.latest[0]+' · '+fmt(flow.latest[1])+' m³/s · '+title(flow.method||'method unknown')+
      ' · '+(flow.quality||'quality unknown')+(recent(issued,flow.latest[0])?'':' · historical')+'.');
    for(const v of nutrients)facts.push('Lake sample · '+v.date+' · '+title(v.analyte)+' '+
      (v.value==null?'<'+fmt(v.bound):fmt(v.value))+' '+v.unit+' · '+v.station+' · '+v.source+'.');
    if(res!=null)facts.push('HydroLAKES · modelled residence time '+(res===0.1?'at model floor, ':'')+res+' days (1971–2000). Current exchange may differ.');
    if(days)facts.push('Past algae records · '+species.length+' '+(species.length===1?'taxon':'taxa')+' on '+days+
      (days===1?' date':' dates')+' ('+data.matching_month_dates+' in this calendar month across years). Latest record · '+species[0].name+' on '+species[0].day+'. Current dominance is unknown.');
    if(!data.archive)facts.push('The matching local archive is unavailable. Only the open card could be assessed.');
    return facts;
  }

  function assess(card,index,catalogue,entry){
    if(card.replay||(card.scope&&card.scope!=='lake')||!Number.isSafeInteger(card.lake_id)||card.lake_id<=0||!Number.isFinite(date(card.issued)))return null;
    const {issued,lake_id}=card;
    const d=evidence(card,index,catalogue);
    const local=localReview(card,entry);
    const {bloom,load,feasible,edible,constraint,habitat}=local||{};
    const freshFlow=d.flow&&recent(issued,d.flow.latest[0])&&d.flow.latest[1]>0;
    const measured=d.nutrients.find(v=>v.value>0&&recent(issued,v.date));
    const recentAlgae=d.species.some(v=>recent(issued,v.day));
    const lastSample=d.nutrients.map(n=>n.date).sort().at(-1);
    const historic={inflow:lastSample&&!recent(issued,lastSample),zoo:d.taxon_dates&&!recentAlgae};
    // Compare acquisition and survey dates, not the date the image reached the atlas.
    const newerRise=bloom==='no'&&d.optical?.flag&&age(d.optical.day,local.date)>0;
    const surveyHold=bloom==='no'&&{
      reason:'The local survey did not confirm a nuisance bloom.',
      next:newerRise?'Compare the sampling locations and repeat the field check.':
        'Check for newer observations before reviewing options.'
    };
    const options=[];
    function add(id,contra,fit,lead,why,next){
      let status='gap',reason=why;
      const hold=surveyHold||contra;
      if(hold){status='hold';reason=hold.reason;next=hold.next}
      else if(fit&&bloom==='yes')status='candidate';
      else if(fit||lead)status='investigate';
      else if(historic[id])status='history';
      if(status==='investigate'&&fit)reason+=' Confirm the bloom locally before comparing interventions.';
      options.push({id,name:names[id],status,reason,next});
    }

    const hydraulicBlock=load==='no'?{
      reason:'Local samples do not identify a major incoming nutrient load.',
      next:'Check for other nutrient sources before revisiting the inlet.'
    }:feasible==='no'&&{
      reason:'The site review does not support interception while preserving throughflow.',
      next:'Ask the site engineer to document the water exchange constraints.'
    };
    const flowReason=load==='yes'?
      (feasible==='yes'?'The site report identifies an incoming nutrient load and a feasible way to intercept it.':'The site report identifies an incoming nutrient load. Engineering feasibility remains open.'):
      freshFlow?'Inflow reached '+fmt(d.flow.latest[1])+' m³/s on '+d.flow.latest[0]+'. Measuring the nutrients it carries would help assess filtration.':
      measured?'A recent lake sample reports '+title(measured.analyte)+'. Its source is unknown.':
      d.nutrients.length?'The last listed lake nutrient sample dates to '+lastSample+'. It cannot identify the incoming load.':
      d.flow?'The available flow record does not establish a recent positive inflow or a nutrient load.':
      'No recent inflow with matching nutrient concentrations is linked.';
    add('inflow',hydraulicBlock,load==='yes'&&feasible==='yes',freshFlow||measured||load==='yes',flowReason,
      load==='yes'&&feasible==='yes'?'Have an engineer compare filters against the measured nutrient forms. Restricting flow with a dam can prolong water retention.':
      'Match inlet nitrogen and phosphorus with flow. Check filter compatibility and how a barrier would change residence time.');

    const grazeBlock=edible==='no'?{
      reason:'The survey found no evidence that local grazers consumed the dominant algae under the observed conditions.',
      next:'Recheck grazer diets if the dominant forms or local conditions change.'
    }:constraint==='none'&&{
      reason:'The local survey found no grazing deficit.',
      next:'Check other possible causes of the bloom.'
    };
    const zooBlock=grazeBlock||(constraint==='fish'&&{
      reason:'The survey links grazer losses to fish.',
      next:'Review the evidence for predation on local grazers.'
    });
    const zooReason=constraint==='scarce'&&edible==='yes'?
      'The survey found too few grazers for reasons other than fish predation. They can consume the dominant algae.':
      constraint==='scarce'?'The survey found few grazers. Their ability to consume the dominant algae is unknown.':
      edible==='yes'?'The dominant algae are edible to local grazers. The cause of weak grazing is unknown.':
      recentAlgae?'Recent algae records provide a starting point for a grazing survey. Grazer abundance is unknown.':
      d.taxon_dates?'Algae records through '+d.species[0].day+' cannot establish which forms dominate now or whether native grazers eat them.':
      'No local evidence links the dominant algae to a shortage of native grazers.';
    const form=d.morphology;
    const grazingCheck=form&&edible!=='yes'?
      form.name+' was recorded here on '+form.day+'. It can form '+form.form+' that are hard to graze. Verify the dominant forms and local grazer diet.':
      'Check grazer abundance, size and diet with a local ecologist. Assess support for resident populations before considering any introduction.';
    add('zoo',zooBlock,constraint==='scarce'&&edible==='yes',recentAlgae||constraint==='scarce'||edible==='yes',zooReason,grazingCheck);

    const fishBlock=grazeBlock||(constraint==='scarce'?{
      reason:'The survey links grazer losses to causes other than fish predation.',
      next:'Investigate the reported causes of grazer loss.'
    }:habitat==='no'&&{
      reason:'The survey does not support a native predator shortage with suitable habitat.',
      next:'Review the local predator counts and habitat findings with a fisheries specialist.'
    });
    const fishReason=constraint==='fish'&&habitat==='yes'&&edible==='yes'?
      'Fish suppress grazers that eat the dominant algae. The survey also reports few native predators and suitable habitat.':
      constraint==='fish'?'Fish predation limits grazers here. Check the native predator population, habitat and grazer diet.':
      'There is no local evidence that fish predation limits grazing. Stocking the wrong fish could further reduce grazers.';
    add('fish',fishBlock,constraint==='fish'&&habitat==='yes'&&edible==='yes',constraint==='fish',fishReason,
      'Review the local food web, oxygen, habitat and ecological risks with a fisheries specialist. Stocking alone has uncertain benefits.');

    // A tie is informative. Never turn relative data availability into an efficacy score.
    const tier=options.some(o=>o.status==='candidate')?'candidate':'investigate';
    const leaders=options.filter(o=>o.status===tier);
    const review=leaders.map(o=>o.id);
    const expertTopics={inflow:'Inflow control and filtration',zoo:'Local zooplankton',fish:'Local food web'};
    const questionsToCheck={inflow:'nutrient inputs',zoo:'local grazing',fish:'fish predation'};
    const heading=newerRise?'A newer satellite signal needs a field check':
      leaders.length>1?(tier==='candidate'?'Compare two options with a specialist':'Investigate two possible causes'):
      leaders.length===1?(tier==='candidate'?'For expert review · '+expertTopics[review[0]]:'Investigate '+questionsToCheck[review[0]]):
      surveyHold?'Survey did not confirm a bloom':d.optical?.flag&&bloom!=='yes'?'Check the satellite signal with a sample':
      options.some(o=>o.status==='history')?'Update the field evidence first':'Insufficient evidence to choose a measure';
    const why=newerRise?'The survey on '+local.date+' did not confirm a bloom. Sentinel-2 recorded an NDCI rise on '+d.optical.day+'. '+surveyHold.next:
      leaders.length===1?leaders[0].reason:
      leaders.length>1?leaders.map(o=>o.name).join(' and ')+'. The available evidence does not rank their effectiveness.':
      surveyHold?surveyHold.next:
      d.optical?.flag&&bloom!=='yes'?'Sentinel-2 detected an NDCI increase of +'+fmt(d.optical.delta)+' on '+d.optical.day+'. It cannot identify the cause.':
      options.every(o=>o.status==='hold')?'The site findings weigh against all three options. Review other causes with a specialist.':
      options.some(o=>o.id==='zoo'&&o.status==='history')?'Repeat the plankton survey. Algae were recorded on '+d.taxon_dates+(d.taxon_dates===1?' date':' dates')+
        ', most recently on '+d.species[0].day+'. Check which grazers are present now.':
      options.some(o=>o.id==='inflow'&&o.status==='history')?'The latest listed nutrient sample is from '+lastSample+'. Compare new lake and inlet samples with the flow on the same date.':
      d.weeks.length?'The forecast can guide sampling. It cannot distinguish nutrient inputs from a change in grazing.':
      d.optical?'The observed NDCI change is below the review threshold. Check inlet samples and the local food web before choosing a measure.':
      'Start with lake and inlet samples and a local food-web survey. There is no current lake-wide comparison.';
    return {version:1,lake_id,issued,scope:'Local screening for expert review only',heading,why,review,
      candidate: tier==='candidate'?review:[],options,observations:observations(d,issued,local),evidence:d,local,guidance};
  }
  return {assess,questions,recent};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=AlgaDocSolutions;
