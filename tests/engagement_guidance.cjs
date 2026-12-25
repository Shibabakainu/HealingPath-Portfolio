const {test}=require('node:test'),assert=require('node:assert/strict');
const {propose}=require('../engagement-guidance.js');
const base=()=>({spot_id:'synthetic',input:{confirmed:true,readiness:'continue',duration:5,supported:[{capability:'water_observation',area:'Synthetic public area'}],effective_state:{cognitive_fatigue:2,stress_level:2},route_status:'INTERNAL_ROUTE_READY',route:{duration_seconds:60,practicality:{status:'within_tolerance'}},additional_access:false}});
test('disabled and preview do not manufacture activity/arrival evidence',()=>{
 assert.equal(propose(null,base()).kind,'off');assert.equal(propose({enabled:false,stage:'expand'},base()).kind,'off');
 assert.equal(propose({enabled:true,stage:'expand'},null).kind,'waiting');const c=base();c.input.confirmed=false;assert.equal(propose({enabled:true,stage:'expand'},c).kind,'waiting');
});
test('three stages propose only existing supported 5/15/30-minute options without mutating inputs',()=>{
 for(const [stage,duration]of [['discover',5],['explore',15],['expand',30]]){const c=base(),before=JSON.stringify(c);const p=propose({enabled:true,stage},c);assert.equal(p.duration,duration);assert.equal(p.item.activity_family,'water_observation');assert.equal(JSON.stringify(c),before);}
});
test('fatigue, stress, unknown/high burden take precedence over Expand',()=>{
 for(const change of [c=>c.input.effective_state.cognitive_fatigue=7,c=>c.input.effective_state.stress_level=7,c=>c.input.route=null,c=>c.input.route.practicality.status='exceeds_tolerance']){const c=base();change(c);const p=propose({enabled:true,stage:'expand'},c);assert.equal(p.duration,5);assert(p.gentle);assert.notEqual(p.item.activity_family,'short_low_effort_walk');}
});
test('rest, short and stop never create a longer activity or restart',()=>{
 for(const mode of ['rest','short','stop']){const c=base();c.input.readiness=mode;const p=propose({enabled:true,stage:'expand'},c);assert.equal(p.kind,mode==='stop'?'stopped':'choice');assert(!p.item&&!p.duration);}
});
test('no capability means no invented activity; loading cannot offer a stale option',()=>{
 const c=base();c.input.supported=[];assert.equal(propose({enabled:true,stage:'expand'},c).kind,'none');c.loading=true;assert.equal(propose({enabled:true,stage:'expand'},c).kind,'waiting');
});
