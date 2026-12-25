const {test}=require('node:test'),assert=require('node:assert/strict');
globalThis.crypto=require('node:crypto').webcrypto;
const {create,validateResults}=require('../experience-state.js');
const response=id=>({experience_id:id,profile_context:{},recommendation_contract:'positive-score-v1',status:'ok',recommendations:Array.from({length:6},(_,i)=>({spot_id:['a','b','c','d','e','f'][i],rank:i+1,final_score:.1}))});
test('uncertain retry retains UUID; a subsequent logical submission gets a fresh UUID',async()=>{
 const calls=[];let fail=true;const x=create({write:async(p,b)=>{calls.push(b);if(fail){fail=false;throw new Error('offline')}return response('one')}});
 await assert.rejects(x.submit({stress_level:5},'synthetic'));await x.submit({stress_level:5},'synthetic');
 assert.equal(calls[0].client_request_id,calls[1].client_request_id);await x.submit({stress_level:5},'synthetic');assert.notEqual(calls[1].client_request_id,calls[2].client_request_id);
 assert.deepEqual(Object.keys(calls[0]).sort(),['client_request_id','current_state','emotion_text']);
});
test('late creation cannot restore cleared context',async()=>{let done;const x=create({write:()=>new Promise(r=>done=r)});const pending=x.submit({},'');x.clear();done(response('old'));await assert.rejects(pending);assert.equal(x.get(),null)});
test('writes serialize and never apply to a newer experience',async()=>{
 let release;const calls=[];const x=create({write:async(p,b)=>{calls.push({p,b});if(p==='/api/experiences')return response('one');if(b.selected_spot_id==='a')await new Promise(r=>release=r);return {};}});
 await x.submit({},'');const first=x.patch({selected_spot_id:'a'});await new Promise(r=>setImmediate(r));const second=x.patch({selected_spot_id:'b'});x.clear();release();await assert.rejects(first);await assert.rejects(second);assert.equal(calls.length,2);
});
test('finalized context blocks mutation; clearing drops all identifiers',async()=>{const x=create({write:async(p,b)=>p==='/api/experiences'?response('one'):{ended_at:'test'}});await x.submit({},'');await x.end('reflection');assert.equal(x.get().ended,true);await assert.rejects(x.patch({selected_spot_id:'a'}));await x.end('new_experience');x.clear();assert.equal(x.get(),null)});
for(const [status,count] of [['ok',6],['partial',3],['partial',1],['no_match',0],['insufficient_need',0]]){
 test('canonical '+status+' / '+count+' supports lifecycle and rejects stale selection',async()=>{
  const data={...response('one'),status};data.recommendations=data.recommendations.slice(0,count);
  const calls=[];const x=create({write:async(p,b)=>{calls.push(p);return p==='/api/experiences'?data:{ended_at:'synthetic'}}});
  assert.deepEqual(await x.submit({},''),data);assert.equal(x.get().id,'one');
  await assert.rejects(x.patch({selected_spot_id:'stale'}));
  if(!count)await assert.rejects(x.route({spot_id:'a'}));
  assert.equal(calls.length,1);await x.end('new_experience');assert.equal(x.get().ended,true);
 });
}
test('contract validator rejects zero fill, duplicate IDs, unknown status and fake empty success',()=>{
 for(const change of [{status:'unknown'},{status:'ok',recommendations:[]},{recommendations:[{spot_id:'a',rank:1,final_score:0}]},
  {status:'partial',recommendations:[{spot_id:'a',rank:1,final_score:.2},{spot_id:'a',rank:2,final_score:.1}]}]){
  assert.throws(()=>validateResults({...response('x'),...change}));
 }
 const legacy={...response('old'),recommendation_contract:'legacy-top6-v1'};
 legacy.recommendations=legacy.recommendations.map(r=>({...r,final_score:0}));
 assert.equal(validateResults(legacy),legacy);
});
