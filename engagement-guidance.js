/* Optional duration proposals reuse the unchanged activity policy. No persistence. */
(function(root){
 const activity=typeof require==='function'?require('./activity.js'):root.HealingPathActivity;
 function propose(state,context){
  if(!state?.enabled)return {kind:'off'};
  if(!context||context.loading||!context.input?.confirmed||!context.input.readiness)return {kind:'waiting'};
  const input=context.input;
  if(input.readiness==='stop')return {kind:'stopped'};
  if(input.readiness==='rest'||input.readiness==='short')return {kind:'choice'};
  if(input.readiness!=='continue')return {kind:'waiting'};
  const burden=activity.burden(input),current=input.effective_state||{};
  const gentle=current.cognitive_fatigue>=7||current.stress_level>=7||burden==='HIGH'||burden==='UNKNOWN';
  const duration=gentle?5:({discover:5,explore:15,expand:30})[state.stage];
  if(!duration)return {kind:'off'};
  const result=activity.select({...input,duration});
  if(result.status!=='ready'||!result.suggestions.length)return {kind:'none'};
  return {kind:'activity',duration,item:result.suggestions[0],gentle};
 }
 const api={propose};root.HealingPathEngagementGuidance=api;if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
