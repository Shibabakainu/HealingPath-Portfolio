/* Navigation references only. No text, slider state, profiles, scores, keys or GPS. */
(function(root){
 'use strict';
 const KEY='healingpath.navigation.v1',TTL=8*60*60*1000,uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,id=/^[a-z][a-z0-9-]{0,79}$/;
 let ready=false,restoring=false,owner=null;
 const doc=root.document,t=k=>root.HealingPathI18n.t('integration.'+k);
 const notice=doc.createElement('p');notice.className='navigation-notice';notice.hidden=true;notice.setAttribute('role','status');notice.setAttribute('data-i18n-ignore','');doc.querySelector('.app-context').appendChild(notice);
 let message=null;function inform(key){message=key;notice.hidden=!key;notice.textContent=key?t(key):'';}
 function valid(v){return v&&v.v===1&&typeof v.owner==='string'&&v.owner.length<40&&Number.isFinite(v.expires)&&v.expires>Date.now()&&v.expires<=Date.now()+TTL&&
  Number.isInteger(v.screen)&&v.screen>=0&&v.screen<=4&&['kobe','osaka','tokyo'].includes(v.region)&&typeof v.origin==='string'&&(v.origin==='legacy_reference'||id.test(v.origin)||v.origin===''&&v.screen===0)&&
  Array.isArray(v.ids)&&v.ids.length<=12&&new Set(v.ids).size===v.ids.length&&v.ids.every(x=>typeof x==='string'&&id.test(x))&&
  (v.spot===null||typeof v.spot==='string'&&id.test(v.spot)&&(v.eid!==null||v.ids.includes(v.spot)))&&(v.eid===null||typeof v.eid==='string'&&uuid.test(v.eid))&&
  typeof v.history==='boolean'&&Number.isInteger(v.gallery)&&v.gallery>=0&&v.gallery<=30&&[5,15,30].includes(v.duration)&&
  Object.keys(v).every(k=>['v','owner','expires','screen','region','origin','ids','spot','eid','gallery','duration','history'].includes(k));}
 function clear(){try{sessionStorage.removeItem(KEY);}catch{}root.HealingPathMaps?.clear();inform(null);if(ready&&!restoring)history.replaceState(null,'',location.pathname+location.search);}
 function capture(){
  if(!ready||restoring)return;
  const value={v:1,owner,expires:Date.now()+TTL,screen:root.cur,region:doc.getElementById('destination-region').value,
   origin:doc.getElementById('departure-origin').value,ids:root.currentRecommendations.map(r=>r.spot_id),spot:root.selectedRecommendation?.spot_id||null,
   eid:root.HealingPathAuth.demo()?null:root.activeExperience.get()?.id||null,gallery:Number(doc.querySelector('#detail-image .spot-gallery')?.dataset.galleryIndex||0),duration:root.HealingPathSite.duration(),history:!!doc.getElementById('history-dialog').open};
  if(!valid(value))return;
  try{sessionStorage.setItem(KEY,JSON.stringify(value));}catch{}
  const params=new URLSearchParams({view:String(value.screen)});if(value.spot)params.set('spot',value.spot);if(value.eid)params.set('experience',value.eid);
  const hash='#'+params.toString(),path=location.pathname+location.search+hash;
  if(location.hash===hash)history.replaceState(value,'',path);else history.pushState(value,'',path);
 }
 async function restore(value){
  if(!valid(value)||value.owner!==owner)throw new Error('invalid_navigation');
  restoring=true;
  try{
   let data,row;
   if(value.eid){
    if(root.HealingPathAuth.demo())throw new Error('authentication_required');
    [data,row]=await Promise.all([root.HealingPathAuth.request('/api/experiences/'+value.eid+'/recommendations'),root.HealingPathAuth.request('/api/experiences/'+value.eid)]);
    if(data.contract==='origin-recommendations-v1')root.HealingPathOrigin.accept(data);else root.HealingPathOrigin.clear();
    root.activeExperience.restore(data,row);
    for(const [field,id,label]of [['stress_level','stress-slider','sv'],['cognitive_fatigue','fatigue-slider','fv'],['social_need','social-slider','social-value']]){const input=doc.getElementById(id);input.value=String(row.state_snapshot.baseline[field]);if(doc.getElementById(label))doc.getElementById(label).textContent=input.value;}
   }else if(value.ids.length){
    if(!root.HealingPathAuth.demo())throw new Error('account_changed');
    const catalog=await root.HealingPathAuth.request('/api/discovery/catalog');
    data=root.HealingPathOrigin.preview(catalog.spots,value);
    inform('restore_preview');
   }
   const region=doc.getElementById('destination-region');region.value=data?.destination_region||value.region;region.dispatchEvent(new Event('change'));
   doc.getElementById('departure-origin').value=data?.origin?.origin_id||(row?'legacy_reference':value.origin);
   if(!doc.getElementById('departure-origin').value&&(data||value.screen!==0))throw new Error('invalid_origin');
   root.HealingPathOrigin.syncSelection();
   root.HealingPathSite.setDuration(value.duration);
   if(data){
    root.currentAnalysis=data.analysis||null;root.currentUserNeedVector=data.user_need_vector||[];
    root.currentRecommendations=[...data.recommendations,...(data.environmental_discovery||[])];
    const settings=root.getRecommendationSettings(),a=data.analysis;
    root.recommendationContext={contract:data.contract,status:data.status,explanation:data.explanation||null,experience_id:data.experience_id||null,
     effective_state:a?.effective_state||{},effective_profile:a?.effective_profile||settings.profile,max_accept_min:data.max_accept_min||data.profile_context?.max_accept_min||settings.max_accept_min,transport_mode:data.contract?'transit':settings.transport_mode};
    root.renderRecommendations(root.currentRecommendations);root.renderAnalysisSummary('analysis-summary');
    if(!row)doc.getElementById('analysis-summary').hidden=true;
    const selected=row?.selected_spot_id||value.spot;
    root.selectedRecommendation=root.currentRecommendations.find(r=>r.spot_id===selected)||null;
    if(root.selectedRecommendation){root.updateSpotDetail(root.selectedRecommendation);for(let i=0;i<Math.min(value.gallery,root.HealingPathGallery.imagesFor(selected).length-1);i++)doc.querySelector('#detail-image .gallery-next')?.click();}
   }
   root.goTo(value.screen);
   if(root.cur===3){await root.HealingPathJourney.restore(row);inform(row?.ended_at?'restore_readonly':'restore_no_route');}
   if(row&&data?.restored)inform('restore_estimates');
   if(value.history&&!root.HealingPathAuth.demo())await root.HealingPathSite.openHistory();
  }finally{restoring=false;}
 }
 async function initialize(){
  owner=root.HealingPathAuth.demo()?'guest':doc.getElementById('participant-label').textContent;
  ready=false;doc.getElementById('app-main').inert=true;let raw,value;
  try{
   await root.HealingPathOrigin.initialize();raw=sessionStorage.getItem(KEY);value=history.state|| (raw?JSON.parse(raw):null);
   if(value&&!valid(value))throw new Error('old_navigation');
   const params=new URLSearchParams(location.hash.slice(1));
   if(params.size){
    if([...params.keys()].some(k=>!['view','spot','experience'].includes(k))||!['0','1','2','3','4'].includes(params.get('view')))throw new Error('invalid_link');
    value=value||{v:1,owner,expires:Date.now()+TTL,screen:0,region:'kobe',origin:'',ids:[],spot:null,eid:null,gallery:0,duration:5,history:false};
    value={...value,screen:Number(params.get('view')),spot:params.get('spot'),eid:params.get('experience')};
    if(value.spot&&!value.ids.includes(value.spot)&&!value.eid)value.ids=[value.spot];
   }
   if(value)await restore(value);
  }catch{clear();root.goTo(0);inform('restore_failed');}
  finally{ready=true;capture();doc.getElementById('app-main').inert=false;root.focusCurrentScreen();}
 }
 root.addEventListener('healingpath:screenchange',capture);root.addEventListener('healingpath:gallerychange',capture);
 doc.addEventListener('change',e=>{if(e.target.id==='activity-duration')root.HealingPathSite.setDuration(Number(e.target.value));if(['destination-region','departure-origin','activity-duration'].includes(e.target.id))capture();});
 root.addEventListener('popstate',async()=>{if(!ready||restoring)return;await initialize();});
 root.addEventListener('storage',e=>{if(e.key==='healingpath.logout'){clear();location.reload();}});
 root.addEventListener('healingpath:localechange',()=>{if(message)inform(message);});
 root.HealingPathNavigation={initialize,capture,clear,clearNotice:()=>inform(null),isReady:()=>ready,isRestoring:()=>restoring,valid,
  signout:()=>{clear();ready=false;owner=null;try{localStorage.setItem('healingpath.logout',String(Date.now()));}catch{}}};
})(window);
