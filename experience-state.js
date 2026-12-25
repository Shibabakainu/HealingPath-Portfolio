/* Active experience and uncertain-request retry identity, in page RAM only. */
(function(root){
  function validateResults(data){
    const rows=data.recommendations,legacy=data.recommendation_contract==='legacy-top6-v1';
    if(!Array.isArray(rows)||rows.length>6||new Set(rows.map(r=>r.spot_id)).size!==rows.length||
      rows.some((r,i)=>typeof r.spot_id!=='string'||r.rank!==i+1||!Number.isFinite(r.final_score)||(!legacy&&r.final_score<=0)))throw new Error('recommendations');
    const valid=legacy?data.status==='ok'&&rows.length===6:
      data.recommendation_contract==='positive-score-v1'&&({ok:rows.length===6,partial:rows.length>0&&rows.length<6,
        no_match:rows.length===0,insufficient_need:rows.length===0})[data.status]===true;
    if(!valid)throw new Error('recommendation status');
    return data;
  }
  function create(auth,onError=()=>{}){
    let active=null,pending=null,version=0,queue=Promise.resolve(),spotIds=[];
    function clear(){version++;active=null;pending=null;queue=Promise.resolve();spotIds=[];}
    async function submit(state,text){
      const input={current_state:state,...(text?{emotion_text:text}:{})},signature=JSON.stringify(input);
      if(!pending||pending.signature!==signature)pending={signature,id:crypto.randomUUID()};
      const body={...input,client_request_id:pending.id},token=++version;
      active=null;queue=Promise.resolve();spotIds=[];
      try{
        const data=await auth.write('/api/experiences',body);
        if(token!==version)throw new Error('stale');
        validateResults(data);
        if(typeof data.experience_id!=='string'||!data.profile_context)throw new Error('experience');
        spotIds=data.recommendations.map(r=>r.spot_id);
        active={id:data.experience_id,ended:false};pending=null;return data;
      }catch(error){if(token===version)onError(error);throw error;}
    }
    function patch(body){
      const token=version,id=active?.id;
      if(!id)return Promise.resolve(null);
      if(body.selected_spot_id&&!spotIds.includes(body.selected_spot_id))return Promise.reject(new Error('selection'));
      const task=queue.catch(()=>{}).then(async()=>{
        if(token!==version)throw new Error('stale');
        if(active.ended){if(body.end_reason)return null;throw new Error('ended');}
        const value=await auth.write('/api/experiences/'+id,body,'PATCH');
        if(token!==version)throw new Error('stale');
        if(value.ended_at)active.ended=true;return value;
      });
      queue=task;return task.catch(error=>{if(token===version)onError(error);throw error;});
    }
    function end(reason){return patch({end_reason:reason});}
    async function route(body){
      const token=version,id=active?.id;
      if(!id||active.ended||!spotIds.includes(body.spot_id))throw new Error('experience');
      try{
        await queue;
        if(token!==version)throw new Error('stale');
        const data=await auth.write('/api/experiences/'+id+'/journey',body);
        if(token!==version)throw new Error('stale');return data;
      }catch(error){if(token===version)onError(error);throw error;}
    }
    function adopt(data){
      if(!data.experience_persisted||typeof data.experience_id!=='string')throw new Error('experience');
      clear();spotIds=[...data.recommendations,...data.environmental_discovery].map(r=>r.spot_id);
      active={id:data.experience_id,ended:false};
    }
    function restore(data,row){clear();spotIds=(data.recommendations||[]).concat(data.environmental_discovery||[]).map(r=>r.spot_id);active={id:row.experience_id,ended:!!row.ended_at};}
    return {clear,submit,adopt,restore,patch,end,route,get:()=>active?{...active}:null};
  }
  const api={create,validateResults};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.HealingPathExperience=api;
})(typeof window!=='undefined'?window:globalThis);
