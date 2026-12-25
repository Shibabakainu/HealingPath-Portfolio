const {test}=require('node:test'),assert=require('node:assert/strict');
const {compose,target,create,MODES}=require('../directions.js');
const locations=require('../data/origin_registry.json');
const metadata=()=>({locations,config:{map_origins:Object.fromEntries(locations.origins.map(o=>[o.origin_id,{latitude:o.latitude,longitude:o.longitude}]))},catalog:{spots:[
 {spot_id:'park',directions_url:'https://www.google.com/maps/dir/?api=1&destination=34.5%2C135.2&travelmode=transit'},
 {spot_id:'garden',directions_url:'https://www.google.com/maps/dir/?api=1&destination='+encodeURIComponent('東京都 Example Garden 北口 & East Gate')+'&travelmode=transit'}]}});
const context=(originId='kobe-sannomiya',spotId='park',mode='transit')=>({originId,spotId,mode});

test('all thirteen trusted public stations and four modes have an explicit origin and unchanged target',()=>{
 for(const o of locations.origins)for(const mode of MODES){
  const result=compose(context(o.origin_id,'park',mode),metadata()),url=new URL(result.url);
  assert.equal(url.origin,'https://www.google.com');assert.equal(url.pathname,'/maps/dir/');
  assert.deepEqual([...url.searchParams.keys()],['api','origin','destination','travelmode']);
  assert.equal(url.searchParams.get('api'),'1');assert.equal(url.searchParams.get('origin'),o.latitude+','+o.longitude);
  assert.equal(url.searchParams.get('destination'),'34.5,135.2');assert.equal(url.searchParams.get('travelmode'),mode);
  assert.equal(result.originId,o.origin_id);assert.equal(result.research,false);
 }
});
test('research reference explicitly resolves the trusted Kobe-Sannomiya station',()=>{
 const result=compose(context('legacy_reference'),metadata());
 assert.equal(result.originId,'kobe-sannomiya');assert.equal(result.research,true);
 assert.equal(result.url,compose(context(),metadata()).url);
});
test('destination encoding preserves the official access address rather than appending parameters',()=>{
 const url=new URL(compose(context('tokyo-station','garden','walking'),metadata()).url);
 assert.equal(url.searchParams.get('destination'),'東京都 Example Garden 北口 & East Gate');
 assert.equal(url.searchParams.size,4);
});
test('without coordinates, only a trusted station label plus region/country is used',()=>{
 const data=metadata();data.config=null;
 for(const o of locations.origins){
  const url=new URL(compose(context(o.origin_id),data).url);
  assert(url.searchParams.get('origin').startsWith(o.label.en+', '));assert(url.searchParams.get('origin').endsWith(', Japan'));
 }
});
test('missing, unknown, duplicate or malformed station metadata fails closed',()=>{
 for(const id of ['',null,undefined,'unknown','https://untrusted.test/','34.5,135.2'])assert.throws(()=>compose({...context(),originId:id},metadata()));
 for(const modify of [d=>delete d.locations,d=>d.locations={origins:[]},d=>d.locations={origins:[locations.origins[0],locations.origins[0]]},
  d=>d.locations={origins:[{...locations.origins[0],label:{en:'',ja:'駅'}}]},d=>d.config.map_origins['kobe-sannomiya']={latitude:NaN,longitude:135},
  d=>d.config.map_origins['kobe-sannomiya']={latitude:91,longitude:135},d=>d.config.map_origins['kobe-sannomiya']={latitude:34,longitude:181},
  d=>d.config.map_origins['kobe-sannomiya']={latitude:'34',longitude:135}]){
  const data=metadata();modify(data);assert.throws(()=>compose(context(),data));
 }
});
test('only catalog-owned destination-only templates may become outbound links',()=>{
 for(const template of ['javascript:alert(1)','https://untrusted.test/maps/dir/?api=1&destination=x',
  'https://www.google.com@untrusted.test/maps/dir/?api=1&destination=x','https://user@www.google.com/maps/dir/?api=1&destination=x',
  'http://www.google.com/maps/dir/?api=1&destination=x','https://www.google.com/maps/dir/?api=1&destination=x#origin=y',
  'https://www.google.com/maps/dir/?api=1&destination=x&origin=private','https://www.google.com/maps/dir/?api=1&destination=x&origin_place_id=private',
  'https://www.google.com/maps/dir/?api=1&destination=x&destination=y','https://www.google.com/maps/dir/?api=1&api=2&destination=x',
  'https://www.google.com/maps/dir/?api=1&destination=','https://www.google.com/maps/dir/?api=1&destination=91,181',
  'https://www.google.com/maps/dir/?api=1&destination=https://untrusted.test','https://www.google.com/maps/dir/?api=1&destination=x&travelmode=flying'])assert.throws(()=>target(template));
 assert.throws(()=>compose(context('kobe-sannomiya','unexposed'),metadata()));
 assert.throws(()=>compose(context('kobe-sannomiya','park','external'),metadata()));
 assert.throws(()=>compose(context('kobe-sannomiya','park','transit&origin=private'),metadata()));
 const data=metadata();data.catalog.spots.push(data.catalog.spots[0]);assert.throws(()=>compose(context(),data));
});
test('repeated spot/origin/mode changes cannot mutate metadata or recommendation scores',()=>{
 const data=metadata();data.catalog.spots[0].final_score=.8;const before=JSON.stringify(data);
 for(let i=0;i<3;i++)for(const spot of ['park','garden'])for(const mode of MODES){
  const url=new URL(compose(context('osaka-umeda',spot,mode),data).url);
  assert.equal(url.searchParams.get('travelmode'),mode);assert.equal(url.searchParams.get('destination'),target(data.catalog.spots.find(s=>s.spot_id===spot).directions_url));
 }
 assert.equal(JSON.stringify(data),before);
});
test('concurrent links share read-only metadata, a failed read can retry, and compose uses the latest context',async()=>{
 let calls=0;const api=create(async()=>{if(++calls===1)throw new Error('offline');return metadata();});
 await assert.rejects(api.resolve(context()));
 const values=await Promise.all([api.resolve(context()),api.resolve(context('tokyo-station','garden','driving'))]);
 assert.equal(calls,2);assert.notEqual(values[0].url,values[1].url);
 assert.equal(new URL(api.compose(context('osaka-umeda','park','bicycling')).url).searchParams.get('travelmode'),'bicycling');
});
