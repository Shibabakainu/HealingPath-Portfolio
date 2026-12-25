/* Account-owned preference in RAM; optional suggestions never auto-select activity. */
window.HealingPathEngagement=(function(){
 const policy='user-directed-engagement-v1',stages=['discover','explore','expand'],el=id=>document.getElementById('engagement-'+id),t=(key,params)=>HealingPathI18n.t(key,params);
 let state=null,busy=false,version=0,pending=null,message='engagement.loading',preview=false,bound=false,proposal=null;
 function validate(value){
  if(!value||typeof value.enabled!=='boolean'||!stages.includes(value.stage)||!Number.isInteger(value.revision)||value.revision<1||value.policy_version!==policy||(!value.enabled&&value.stage!=='discover'))throw new Error('engagement');
  if(value.invitation&&(!value.enabled||value.invitation.reason!=='SELF_REPORTED_EXPERIENCES'||value.invitation.qualifying_self_reports!==2||value.invitation.target_stage!==({discover:'explore',explore:'expand'})[value.stage]))throw new Error('engagement');
  return value;
 }
 function controls(){
  for(const action of ['enable','disable','reset','choose'])el(action).disabled=busy||!state||(action==='enable'?state.enabled:action==='reset'?false:!state.enabled);
  el('stage').disabled=busy||!state?.enabled;el('reload').disabled=busy;el('apply').disabled=busy;
  el('accept').disabled=el('decline').disabled=busy||!state?.invitation;
 }
 function strings(){
  el('current').textContent=state?t(state.enabled?'engagement.current':'engagement.off',{stage:t('engagement.stage.'+state.stage)}):'';
  el('status').textContent=t(message);el('preview').hidden=!preview;
  if(pending)el('confirm-text').textContent=t('engagement.confirm.'+pending.action,{stage:t('engagement.stage.'+(pending.stage||state?.invitation?.target_stage||'discover'))});
  el('invitation').hidden=!state?.enabled||!state.invitation;
  el('invitation-text').textContent=state?.invitation?t('engagement.invitation',{stage:t('engagement.stage.'+state.invitation.target_stage)}):'';
  controls();guidance();
 }
 function canonical(value){state=validate(value);el('stage').value=state.stage;message='engagement.saved';strings();}
 function clear(){version++;state=null;pending=null;busy=false;proposal=null;if(el('dialog').open)el('dialog').close();el('guidance').hidden=true;el('invitation').hidden=true;controls();el('current').textContent='';}
 function failure(error){state=null;message=error.status===403?'engagement.csrf':'engagement.error';strings();if(error.status===401){clear();experienceError(error);}}
 async function refresh(){
  if(preview||busy)return;const token=++version;busy=true;message='engagement.loading';strings();
  try{const value=await HealingPathAuth.request('/api/engagement');if(token===version)canonical(value);}
  catch(error){if(token===version)failure(error);}finally{if(token===version){busy=false;controls();guidance();}}
 }
 function ask(action){
  if(busy||!state)return;
  pending={action,...(action==='choose'?{stage:el('stage').value}:{})};strings();el('dialog').showModal();
 }
 function cancel(){if(busy)return;pending=null;el('dialog').close();}
 async function apply(){
  if(busy||!state||!pending)return;const body={...pending,expected_revision:state.revision},token=++version;busy=true;controls();
  try{
   let value;
   if(preview){const enabled=body.action==='enable'?true:body.action==='disable'?false:state.enabled;
    value={...state,enabled,stage:body.action==='choose'?body.stage:body.action==='enable'||body.action==='disable'||body.action==='reset'?'discover':state.stage,revision:state.revision+1,invitation:null};
   }else value=await HealingPathAuth.write('/api/engagement',body,'PUT');
   if(token!==version)return;pending=null;el('dialog').close();canonical(value);
  }catch(error){
   if(token!==version)return;pending=null;el('dialog').close();
   if(error.status===409){state=null;try{const value=await HealingPathAuth.request('/api/engagement');if(token===version){canonical(value);message='engagement.conflict';strings();}}catch(next){if(token===version)failure(next);}}
   else failure(error);
  }finally{if(token===version){busy=false;controls();guidance();}}
 }
 function guidance(){
  const context=window.HealingPathJourney?.engagementContext();const next=HealingPathEngagementGuidance.propose(state,context);
  el('guidance').hidden=next.kind==='off'||!context;el('duration').hidden=next.kind!=='activity';proposal=null;
  el('duration').disabled=busy||next.kind==='activity'&&context.input.duration===next.duration;
  if(next.kind==='activity'){
   el('guidance-text').textContent=t(next.gentle?'engagement.gentle':'engagement.activity',{title:HealingPathI18n.translateText(next.item.title_ja),n:next.duration});
   proposal={duration:next.duration,signature:JSON.stringify([state.revision,context])};
  }else el('guidance-text').textContent=t('engagement.guide.'+next.kind);
 }
 function useDuration(){
  const before=proposal;if(busy||!before)return;guidance();if(!proposal||before.signature!==proposal.signature||before.duration!==proposal.duration)return;
  const control=document.getElementById('activity-duration');control.value=String(proposal.duration);control.dispatchEvent(new Event('change'));
 }
 function initialize(){
  clear();preview=HealingPathAuth.demo();el('settings').hidden=false;
  if(!bound){
   bound=true;for(const action of ['enable','disable','reset','choose','accept','decline'])el(action).addEventListener('click',()=>ask(action));
   el('apply').addEventListener('click',apply);el('cancel').addEventListener('click',cancel);el('reload').addEventListener('click',()=>preview?strings():refresh());el('duration').addEventListener('click',useDuration);
   el('dialog').addEventListener('cancel',event=>{event.preventDefault();cancel();});
   new MutationObserver(guidance).observe(document.getElementById('activity-panel'),{subtree:true,childList:true,attributes:true,attributeFilter:['hidden','aria-pressed']});
   window.addEventListener('healingpath:localechange',strings);window.addEventListener('pagehide',clear);
   window.addEventListener('pageshow',event=>{if(event.persisted&&typeof authReady!=='undefined'&&authReady)initialize();});
  }
  if(preview)canonical({enabled:false,stage:'discover',revision:1,policy_version:policy,invitation:null});else refresh();
 }
 return {initialize,refresh,clear,get:()=>state,afterFeedback:()=>{if(state?.enabled&&!preview)refresh();}};
})();
