/* Public station selection; guests preview, accounts use owned experiences. No GPS. */
(function(root){
 'use strict';
 const CONTRACT='origin-recommendations-v1',bindings=new Set();
 let registry=[],data=null,loading=null,pending=null,previousStation='',accessVersion=0;
 const el=id=>document.getElementById(id),t=(key,params)=>root.HealingPathI18n.t('origin.'+key,params);
 const locale=()=>root.HealingPathI18n.getLocale();
 const u=(key,params)=>root.HealingPathI18n.t('journey.'+key,params);
 const bilingual=value=>root.HealingPathI18n.translateText(typeof value==='string'?value:value?.[locale()]||'',locale());
 function bind(node,get){for(const entry of bindings)if(entry[0]===node)bindings.delete(entry);node.setAttribute('data-i18n-ignore','');const entry=[node,get];bindings.add(entry);node.textContent=get();return node;}
 function add(parent,tag,cls,get){const node=document.createElement(tag);node.className=cls||'';parent.appendChild(node);if(get)bind(node,get);return node;}
 function display(row){return row.display?.[locale()]||root.HealingPathI18n.spots[row.spot_id]?.[locale()]||{name:row.spot_name,description:row.description,area:row.area};}
 function selection(){
  const origin_id=el('departure-origin').value,destination_region=el('destination-region').value;
  if(!['kobe','osaka','tokyo'].includes(destination_region))throw new Error('region');
  if(origin_id==='legacy_reference'&&destination_region==='kobe')return {legacy:true};
  if(!registry.some(r=>r.origin_id===origin_id))throw new Error('origin');
  return {legacy:false,origin_id,destination_region};
 }
 function options(){
  const select=el('departure-origin'),selected=select.value;
  select.setAttribute('data-i18n-ignore','');
  select.replaceChildren();
  for(const [value,label]of [['',t('choose')],['legacy_reference',t('legacy')],...registry.map(r=>[r.origin_id,bilingual(r.label)])]){
   const option=document.createElement('option');option.value=value;option.textContent=label;
   if(value==='legacy_reference'){option.hidden=true;option.disabled=el('destination-region').value!=='kobe';}
   select.appendChild(option);
  }
  select.value=[...select.options].some(o=>o.value===selected&&!o.disabled)?selected:'';
  filter();hint();
 }
 function filter(){
  const query=el('origin-filter').value.trim().toLocaleLowerCase();
  for(const option of el('departure-origin').options){
   const record=registry.find(r=>r.origin_id===option.value);
   option.hidden=option.value==='legacy_reference'||!!record&&option.value!==el('departure-origin').value&&
    ![record.origin_id,record.region,t('region.'+record.region),record.label.ja,record.label.en].join(' ').toLocaleLowerCase().includes(query);
  }
 }
 function hint(){
  const research=el('departure-origin').value==='legacy_reference';
  el('research-reference').checked=research;el('research-reference').disabled=el('destination-region').value!=='kobe';
  el('station-fields').hidden=research;if(research)el('research-options').open=true;
  el('origin-input-note').textContent=t(research?'reference_note':'transit_note');
 }
 async function initialize(){
  if(loading)return loading;
  el('origin-filter').addEventListener('input',filter);
  const changed=()=>{root.recommendationRequestVersion++;hint();};
  el('departure-origin').addEventListener('change',changed);
  el('research-reference').addEventListener('change',()=>{
   const select=el('departure-origin');
   if(el('research-reference').checked){previousStation=select.value;select.value='legacy_reference';}
   else select.value=registry.some(r=>r.origin_id===previousStation)?previousStation:'';
   select.dispatchEvent(new Event('change',{bubbles:true}));
  });
  el('destination-region').addEventListener('change',()=>{options();changed();});
  options();
  loading=root.HealingPathAuth.request('/api/discovery/locations').then(value=>{
   if(!Array.isArray(value.origins)||!value.origins.length||value.origins.some(r=>!r.origin_id||!r.label?.ja||!r.label?.en))throw new Error('registry');
   registry=value.origins;options();el('origin-registry-status').textContent=t('registry_ready',{n:registry.length});
  }).catch(()=>{el('origin-registry-status').textContent=t('registry_unavailable');});
  return loading;
 }
 async function request(state,text){
  const chosen=selection();if(chosen.legacy)throw new Error('legacy');
  const body={mode:root.HealingPathAuth.demo()?'demo':'registered',origin_id:chosen.origin_id,
   destination_region:chosen.destination_region,state,...(text?{emotion_text:text}:{})};
  const signature=JSON.stringify(body);
  if(!pending||pending.signature!==signature)pending={signature,id:crypto.randomUUID()};
  try{const value=root.HealingPathAuth.demo()?await root.HealingPathAuth.request('/api/discovery',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}):await root.HealingPathAuth.write('/api/experiences/discovery',{...body,client_request_id:pending.id});pending=null;return value;}
  catch(error){if(error.status===401)root.experienceError(error);throw error;}
 }
 function validate(value){
  if(value?.contract!==CONTRACT||!value.origin?.label?.ja||!value.origin?.label?.en||!['travel_adjusted','mixed','environment_only'].includes(value.mode))throw new Error('discovery');
  const all=[];
  for(const key of ['recommendations','environmental_discovery']){
   const rows=value[key];if(!Array.isArray(rows)||rows.length>6)throw new Error('results');
   rows.forEach((row,i)=>{
    if(typeof row.spot_id!=='string'||row.rank!==i+1||!Number.isFinite(row.match_score)||row.match_score<=0||row.match_score>1||
     !Array.isArray(row.spot_vector)||row.spot_vector.length!==5||row.spot_vector.some(v=>!Number.isFinite(v)||v<0||v>1))throw new Error('result');
    if(key==='recommendations'&&!(value.restored===true&&row.travel_time_min===null)){
     if(!Number.isFinite(row.travel_time_min)||row.travel_time_min<=0||!Number.isFinite(row.final_score)||row.final_score<=0||
       !Number.isFinite(row.feasibility)||row.travel?.kind!=='origin_transit')throw new Error('travel');
    }else if(['travel_time_min','feasibility','final_score','distance_factor','difficulty_penalty'].some(k=>row[k]!==null)||row.travel?.kind!=='unavailable')throw new Error('unknown travel');
    if(!/^https:\/\/www\.google\.com\/maps\/dir\/\?/.test(row.directions_url)||!/^https:\/\/[^\s]+$/.test(row.arrival?.official_access_url))throw new Error('directions');
    const url=new URL(row.directions_url);if(url.searchParams.has('origin')||url.searchParams.has('origin_place_id'))throw new Error('origin leak');
    all.push(row.spot_id);
   });
  }
  if(new Set(all).size!==all.length)throw new Error('duplicate');
  return value;
 }
 function accept(value){data=validate(value);}
 function preview(catalog,nav){
  if(!Array.isArray(catalog))throw new Error('catalog');
  const rows=nav.ids.map((id,i)=>{const r=catalog.find(x=>x.spot_id===id);if(!r||r.region!==nav.region)throw new Error('spot');return {...r,rank:i+1,match_score:null,final_score:null,feasibility:null,travel_time_min:null};});
  const label=registry.find(o=>o.origin_id===nav.origin)?.label;
  if(!label&&nav.origin!=='legacy_reference')throw new Error('origin');
  data={contract:CONTRACT,restored:true,origin:{origin_id:nav.origin,label:label||{ja:'三宮・研究用参考条件',en:'Sannomiya research reference'}},destination_region:nav.region,mode:'environment_only',status:'partial',max_accept_min:60,recommendations:[],environmental_discovery:rows,user_need_vector:[]};return data;
 }
 function summary(parent,row,compact=false){
  if(!data){
   add(parent,'p',compact?'card-travel':'spot-facts',()=>u('reference_time',{n:row.travel_time_min}));
   add(parent,'p','score-note',()=>u('reference_limit'));
   if(!compact)add(parent,'p','score-note',()=>t('difficulty',{n:row.difficulty}));
   return;
  }
  const time=()=>row.travel_time_min===null?t('time_unknown'):root.HealingPathI18n.t('integration.'+(row.travel?.provider==='google_transit'?'travel_google':row.travel?.provider==='fake'?'travel_fake':'travel_saved'),{n:Number(row.travel_time_min.toFixed(1))});
  if(row.travel?.provider==='google_transit'&&row.travel_time_min!==null){const credit=add(parent,'p','google-attribution',()=> 'Google Maps');credit.setAttribute('translate','no');}
  if(compact){
   add(parent,'p','card-travel',time);
   add(parent,'p','card-travel-note',()=>root.HealingPathI18n.t('product.card.from',{origin:bilingual(data.origin.label)}));
   add(parent,'p','card-travel-note',()=>root.HealingPathI18n.t('product.card.onward'));
   if(row.provisional)add(parent,'p','card-provisional',()=>root.HealingPathI18n.t('product.card.provisional'));
   return;
  }
  add(parent,'p','score-note',()=>root.HealingPathI18n.t('integration.travel_pref',{n:data.max_accept_min}));
  add(parent,'p','score-note',()=>t('travel_context',{origin:bilingual(data.origin.label),region:t('region.'+data.destination_region)}));
  add(parent,'p','spot-facts',time);
  add(parent,'p','score-note',()=>t('arrival_target',{target:bilingual(row.arrival.label)}));
  add(parent,'p','score-note',()=>t('onward'));
  add(parent,'p','score-note',()=>t('difficulty',{n:row.difficulty}));
  if(row.provisional)add(parent,'p','score-note',()=>t('provisional'));
 }
 function travelSummary(row){
  if(!data)return u('reference_time',{n:row.travel_time_min})+' '+u('reference_limit');
  if(data.origin.origin_id==='legacy_reference')return u('reference_preview');
  const time=row.travel_time_min===null?t('time_unknown'):root.HealingPathI18n.t('integration.'+(row.travel?.provider==='google_transit'?'travel_google':row.travel?.provider==='fake'?'travel_fake':'travel_saved'),{n:Number(row.travel_time_min.toFixed(1))});
  return bilingual(data.origin.label)+' — '+time+' '+u('station_limit');
 }
 function scores(parent,row){
  if(row.match_score===null)return;
  const entries=[['match',row.match_score],...(row.final_score!==null?[['feasibility',row.feasibility],['score',row.final_score]]:[])];
  for(const [key,value]of entries){
   const line=add(parent,'div','score-item'),label=add(line,'div','score-label');
   add(label,'span','',()=>t(key));add(label,'strong','',()=>Math.round(value*100)+'%');
   const meter=add(line,'progress','score-progress');meter.max=1;meter.value=value;
   meter.setAttribute('aria-label',t(key));
   bindings.add([meter,()=>{meter.setAttribute('aria-label',t(key));return '';}]);
  }
 }
 function explanation(parent,row){
  if(row.match_score===null)return;
  const panel=add(parent,'details','explanation-panel');add(panel,'summary','',()=>t('reason'));
  const body=add(panel,'div','explanation-body');add(body,'p','',()=>t('match_reason'));
  ['green','water','trees','quiet','open'].forEach((dimension,i)=>{
   add(body,'p','',()=>t('dimension',{dimension:t(dimension),need:data.user_need_vector[i].toFixed(2),spot:row.spot_vector[i].toFixed(2)}));
  });
  if(row.final_score===null)add(body,'p','',()=>t('unknown_explanation'));
  else{
   add(body,'p','',()=>t('formula',{match:row.match_score.toFixed(3),feasibility:row.feasibility.toFixed(3),score:row.final_score.toFixed(3)}));
   add(body,'p','',()=>t('factors',{distance:row.distance_factor.toFixed(3),difficulty:row.difficulty_penalty.toFixed(3),limit:data.max_accept_min}));
   add(body,'p','score-note',()=>t('provenance',{provider:row.travel.provider,departure:row.travel.departure_time}));
  }
  add(body,'p','score-note',()=>t('supplement'));
 }
 function renderResults(){
  const container=el('recommendations-container');container.replaceChildren();
  el('origin-result-summary').hidden=false;el('origin-result-summary').replaceChildren();
  add(el('origin-result-summary'),'p','',()=>t('travel_context',{origin:bilingual(data.origin.label),region:t('region.'+data.destination_region)}));
  add(el('origin-result-summary'),'p','score-note',()=>t('mode.'+data.mode));
  el('supported-region').hidden=true;document.querySelector('.results-heading').hidden=false;
  bind(document.querySelector('.results-heading .section-eyebrow'),()=>t('region.'+data.destination_region));
  bind(el('result-count'),()=>u('count',{n:data.recommendations.length+data.environmental_discovery.length}));
  el('result-reference-note').hidden=false;bind(el('result-reference-note'),()=>u('station_limit'));
  el('result-status').textContent='';el('result-retry').hidden=false;document.querySelector('.results-intro').hidden=true;
  for(const [key,title]of [['recommendations','adjusted'],['environmental_discovery','environmental']]){
   if(!data[key].length&&(key==='environmental_discovery'||data.environmental_discovery.length))continue;
   const group=add(container,'section','origin-result-group');add(group,'h2','',()=>data.restored&&data.user_need_vector.length===0?root.HealingPathI18n.t('integration.restored_candidates'):t(data.restored?'environmental':title));
   if(!data[key].length)add(group,'p','score-note',()=>t(data.status==='insufficient_need'?'insufficient':key==='recommendations'?'none_adjusted':'none_environmental'));
   if(key==='environmental_discovery'&&data[key].length)add(group,'p','score-note',()=>t('unknown_explanation'));
   const cards=add(group,'div','origin-card-grid');
   for(const row of data[key]){
    const card=add(cards,'article','recommendation-card');card.dataset.spotId=row.spot_id;
    card.appendChild(root.HealingPathGallery.create(row,false));
    const content=add(card,'div','recommendation-card-content');
    const heading=add(content,'header','recommendation-card-heading');add(heading,'h2','spot-title',()=>display(row).name);add(heading,'p','spot-area',()=>display(row).area);
    add(content,'p','spot-description',()=>display(row).description);root.HealingPathSite.features(content,row.spot_vector);summary(content,row,true);if(row.match_score!==null)add(content,'p','card-match-summary',()=>root.HealingPathI18n.t('product.card.match'));scores(add(content,'div','score-list'),row);explanation(content,row);root.HealingPathSite.secondaryScores(content);
    const button=add(content,'button','primary-btn detail-button',()=>t('detail'));button.type='button';button.addEventListener('click',()=>root.selectRecommendation(row));
   }
  }
 }
 function legacyView(){
  accessVersion++;el('origin-result-summary').hidden=true;el('origin-detail-access').hidden=true;el('supported-region').hidden=false;
  document.querySelector('.results-heading').hidden=false;
  bind(document.querySelector('.results-heading .section-eyebrow'),()=>u('reference_label'));
  el('result-reference-note').hidden=false;bind(el('result-reference-note'),()=>u('reference_limit'));
  for(const entry of bindings)if(entry[0]===el('result-count'))bindings.delete(entry);
  el('detail-facts').classList.remove('origin-facts');
  for(const id of ['detail-spot-name','detail-area','detail-description','detail-rank']){
   for(const entry of bindings)if(entry[0]===el(id))bindings.delete(entry);
   el(id).removeAttribute('data-i18n-ignore');
  }
  el('detail-reference-note').hidden=false;
 }
 function renderDetail(row){
  el('detail-image').replaceChildren(root.HealingPathGallery.create(row,true));
  bind(el('detail-spot-name'),()=>display(row).name);bind(el('detail-area'),()=>display(row).area);bind(el('detail-description'),()=>display(row).description);
  bind(el('detail-rank'),()=>t(row.final_score===null?'environmental':'adjusted')+' #'+row.rank);
  el('detail-facts').classList.add('origin-facts');el('detail-facts').replaceChildren();summary(el('detail-facts'),row);
  el('detail-scores').replaceChildren();scores(el('detail-scores'),row);
  el('detail-explanation').textContent='';el('detail-mechanism').replaceChildren();explanation(el('detail-mechanism'),row);
  el('detail-analysis-summary').hidden=true;
  el('detail-vector').replaceChildren();['green','water','trees','quiet','open'].forEach((dimension,i)=>{
   const line=add(el('detail-vector'),'div','environment-value');add(line,'span','',()=>t(dimension));add(line,'strong','',()=>row.spot_vector[i].toFixed(2));
  });
  el('detail-reference-note').hidden=true;
  renderAccess(row);
 }
 async function renderAccess(row){
  const token=++accessVersion;
  bind(el('reflection-spot-name'),()=>display(row).name);
  const access=el('origin-detail-access');access.hidden=false;access.replaceChildren();
  add(access,'h2','',()=>t('access'));
  let arrival=row.arrival;
  if(!arrival){
   try{
    const config=await root.HealingPathMaps.config();if(token!==accessVersion)return;
    const d=config.destinations.find(v=>v.spot_id===row.spot_id);if(!d)throw new Error('destination');
    arrival={label:d.arrival?.label||d.spot_name,remaining_access:d.access_note,notes:d.access_note,official_access_url:d.official_access_url};
   }catch{if(token===accessVersion)add(access,'p','score-note',()=>u('access_unavailable'));return;}
  }
  if(token!==accessVersion)return;
  add(access,'p','',()=>bilingual(arrival.label));
  add(access,'p','',()=>bilingual(arrival.remaining_access));
  add(access,'p','score-note',()=>t('onward'));
  const links=add(access,'div','journey-links'),external=add(links,'a','',()=>t('directions'));
  root.HealingPathDirections.bind(external);
  const official=add(links,'a','',()=>t('official'));official.href=arrival.official_access_url;official.target='_blank';official.rel='noopener noreferrer';
  const evidence=add(access,'details','arrival-evidence');add(evidence,'summary','',()=>root.HealingPathI18n.t('product.regional.evidence'));add(evidence,'p','',()=>bilingual(arrival.notes));
 }
 function clear(){data=null;pending=null;bindings.clear();legacyView();}
 root.addEventListener('healingpath:localechange',()=>{
  options();if(registry.length)el('origin-registry-status').textContent=t('registry_ready',{n:registry.length});
  for(const entry of bindings){if(!entry[0].isConnected)bindings.delete(entry);else if(entry[0].tagName==='PROGRESS')entry[1]();else entry[0].textContent=entry[1]();}
 });
 root.HealingPathOrigin={initialize,selection,request,validate,accept,preview,summary,travelSummary,renderResults,renderDetail,renderAccess,legacyView,clear,syncSelection:hint,get:()=>data};
})(window);
