const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
function api(){const root={addEventListener(){}};vm.runInNewContext(fs.readFileSync('origin-ui.js','utf8'),{window:root,URL});return root.HealingPathOrigin;}
function response(known){const row={spot_id:'tokyo-synthetic',rank:1,match_score:.8,spot_vector:[.75,.5,.5,.5,.75],travel_time_min:known?20:null,feasibility:known?.7:null,final_score:known?.56:null,distance_factor:known?.8:null,difficulty_penalty:known?.875:null,travel:{kind:known?'origin_transit':'unavailable'},directions_url:'https://www.google.com/maps/dir/?api=1&destination=public-station',arrival:{official_access_url:'https://example.test/access'}};
 return {contract:'origin-recommendations-v1',origin:{label:{ja:'駅',en:'Station'}},mode:known?'travel_adjusted':'environment_only',recommendations:known?[row]:[],environmental_discovery:known?[]:[row]};}
test('origin response separates positive full-feasibility from null unknown travel',()=>{
 const x=api();for(const known of [true,false])assert.strictEqual(x.validate(response(known)).contract,'origin-recommendations-v1');
 for(const value of [0,NaN,Infinity,-1]){const data=response(true);data.recommendations[0].travel_time_min=value;assert.throws(()=>x.validate(data));}
 for(const key of ['travel_time_min','feasibility','final_score','distance_factor','difficulty_penalty']){const data=response(false);data.environmental_discovery[0][key]=0;assert.throws(()=>x.validate(data));}
});
test('origin UI rejects arbitrary or origin-embedding external navigation URLs and duplicate results',()=>{
 const x=api();
 for(const url of ['javascript:alert(1)','https://untrusted.test/','https://www.google.com/maps/dir/?destination=x&origin=private','https://www.google.com/maps/dir/?destination=x&origin_place_id=private']){const data=response(true);data.recommendations[0].directions_url=url;assert.throws(()=>x.validate(data));}
 const duplicate=response(true);duplicate.recommendations.push({...duplicate.recommendations[0],rank:2});assert.throws(()=>x.validate(duplicate));
});
test('discovery receives a bounded provider timeout budget without changing ordinary requests',async()=>{
 const timers=[],context={window:{},location:{origin:'https://example.test',hostname:'example.test'},document:{querySelector:()=>null},localStorage:{removeItem(){}},sessionStorage:{removeItem(){},getItem(){return null}},URL,AbortController,setTimeout:(fn,ms)=>{timers.push(ms);return 1},clearTimeout(){},fetch:async()=>({ok:true,json:async()=>({})})};
 vm.runInNewContext(fs.readFileSync('auth-client.js','utf8'),context);await context.window.HealingPathAuth.request('/api/discovery',{method:'POST'});await context.window.HealingPathAuth.request('/api/discovery/locations');assert.deepEqual(timers,[40000,10000]);
});
