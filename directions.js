/* Validated external directions in RAM. Never acquires GPS or writes records. */
(function(root){
 'use strict';
 const MODES=['walking','bicycling','transit','driving'],REGIONS={kobe:'Hyogo, Japan',osaka:'Osaka, Japan',tokyo:'Tokyo, Japan'};
 function text(value){return typeof value==='string'&&value.trim()===value&&value.length>0&&value.length<=512&&!/[\x00-\x1f\x7f]|:\/\//.test(value);}
 function point(value){return value&&typeof value.latitude==='number'&&Number.isFinite(value.latitude)&&Math.abs(value.latitude)<=90&&typeof value.longitude==='number'&&Number.isFinite(value.longitude)&&Math.abs(value.longitude)<=180;}
 function target(template){
  if(typeof template!=='string'||/[\\\x00-\x1f\x7f]/.test(template))throw new Error('destination');
  const url=new URL(template);
  if(url.origin!=='https://www.google.com'||url.username||url.password||url.pathname!=='/maps/dir/'||url.hash)throw new Error('destination');
  for(const key of url.searchParams.keys())if(!['api','destination','travelmode'].includes(key)||url.searchParams.getAll(key).length!==1)throw new Error('destination');
  const destination=url.searchParams.get('destination'),mode=url.searchParams.get('travelmode');
  if(url.searchParams.get('api')!=='1'||!text(destination)||(mode!==null&&!MODES.includes(mode)))throw new Error('destination');
  if(/^-?[\d.]+,-?[\d.]+$/.test(destination)){
   const [latitude,longitude]=destination.split(',').map(Number);if(!point({latitude,longitude}))throw new Error('destination');
  }
  return destination;
 }
 function compose(context,metadata){
  if(!context||!MODES.includes(context.mode))throw new Error('mode');
  const originId=context.originId==='legacy_reference'?'kobe-sannomiya':context.originId;
  const stations=metadata.locations?.origins?.filter(o=>o.origin_id===originId),spots=metadata.catalog?.spots?.filter(s=>s.spot_id===context.spotId);
  if(stations?.length!==1||spots?.length!==1)throw new Error('metadata');
  const station=stations[0];if(!Object.hasOwn(REGIONS,station.region)||!text(station.label?.ja)||!text(station.label?.en))throw new Error('origin');
  const p=metadata.config?.map_origins?.[originId];
  if(p!==undefined&&!point(p))throw new Error('origin');
  const origin=p?String(p.latitude)+','+String(p.longitude):station.label.en+', '+REGIONS[station.region];
  if(context.current&&(!point(context.current)||!Number.isFinite(context.current.accuracy)||context.current.accuracy<0||context.current.accuracy>1000))throw new Error('location');
  const url=new URL('https://www.google.com/maps/dir/');
  url.search=new URLSearchParams({api:'1',origin:context.current?context.current.latitude+','+context.current.longitude:origin,destination:target(spots[0].directions_url),travelmode:context.mode}).toString();
  return {url:url.href,originId,label:station.label,current:!!context.current,research:context.originId==='legacy_reference'};
 }
 function create(load){
  let metadata,pending;
  async function resolve(context){
   if(!pending)pending=Promise.resolve().then(load).then(value=>metadata=value).catch(error=>{pending=null;throw error;});
   return compose(context,await pending);
  }
  return {resolve,compose:context=>compose(context,metadata)};
 }
 const api={compose,target,create,MODES};
 if(typeof module!=='undefined'&&module.exports){module.exports=api;return;}
 const doc=root.document,bindings=new Set(),byAnchor=new WeakMap();
 const service=create(async()=>{
  const [locations,catalog,config]=await Promise.all([
   root.HealingPathAuth.request('/api/discovery/locations'),root.HealingPathAuth.request('/api/discovery/catalog'),
   root.HealingPathMaps.config().catch(()=>null)]);
  return {locations,catalog,config};
 });
 let experience,chosenMode,current=null,waiting=false;
 function context(){
  if(waiting&&root.cur===3)throw new Error('location_pending');
  if(experience!==root.recommendationContext){experience=root.recommendationContext;chosenMode=null;}
  const originId=root.recommendationContext?.contract==='origin-recommendations-v1'?root.HealingPathOrigin.get()?.origin?.origin_id:'legacy_reference';
  return {spotId:root.selectedRecommendation?.spot_id,originId,current:root.cur===3?current:null,
   mode:chosenMode||(originId==='legacy_reference'?root.getRecommendationSettings().transport_mode:root.recommendationContext?.transport_mode||root.getRecommendationSettings().transport_mode)};
 }
 const t=(key,params)=>root.HealingPathI18n.t('directions.'+key,params);
 function disable(binding,key){binding.anchor.removeAttribute('href');binding.anchor.setAttribute('aria-disabled','true');binding.note.textContent=t(key);}
 function apply(binding,result){
  binding.anchor.href=result.url;binding.anchor.removeAttribute('aria-disabled');
  const label=result.label[root.HealingPathI18n.getLocale()]||result.label.en;
  binding.note.textContent=result.current?root.HealingPathI18n.t('access.current_origin'):t(result.research?'reference':'station',{station:label});
 }
 function refresh(binding){
  if(!binding.enabled)return;
  const version=++binding.version;binding.note.hidden=false;disable(binding,'loading');
  let value;try{value=context();}catch{disable(binding,'unavailable');return;}
  service.resolve(value).then(result=>{
   if(binding.enabled&&binding.version===version)apply(binding,result);
  }).catch(()=>{if(binding.enabled&&binding.version===version)disable(binding,MODES.includes(value.mode)?'unavailable':'mode');});
 }
 function bind(anchor){
  for(const b of bindings)if(!b.anchor.isConnected)bindings.delete(b);
  let binding=byAnchor.get(anchor);
  if(!binding){
   const note=doc.createElement('p');note.className='score-note';note.setAttribute('role','status');note.setAttribute('data-i18n-ignore','');anchor.after(note);
   binding={anchor,note,version:0,enabled:true};bindings.add(binding);byAnchor.set(anchor,binding);
   anchor.target='_blank';anchor.rel='noopener noreferrer';anchor.setAttribute('role','link');anchor.tabIndex=0;
   anchor.addEventListener('click',event=>{
    if(!binding.enabled){event.preventDefault();return;}
    try{apply(binding,service.compose(context()));}catch{event.preventDefault();refresh(binding);}
   });
   anchor.addEventListener('keydown',event=>{if(event.key==='Enter'&&!anchor.hasAttribute('href')){event.preventDefault();refresh(binding);}});
  }
  binding.enabled=true;refresh(binding);
 }
 function clear(anchor){const binding=byAnchor.get(anchor);if(binding){binding.enabled=false;binding.version++;binding.note.hidden=true;}anchor.removeAttribute('href');}
 function refreshAll(){for(const b of bindings){if(!b.anchor.isConnected){bindings.delete(b);continue;}refresh(b);}}
 root.addEventListener('healingpath:localechange',refreshAll);
 root.HealingPathDirections={bind,clear,context,setCurrent:(value,pending=false)=>{current=value?{...value}:null;waiting=pending;refreshAll();},setMode:mode=>{waiting=false;context();chosenMode=mode;current=null;refreshAll();}};
})(typeof window!=='undefined'?window:globalThis);
