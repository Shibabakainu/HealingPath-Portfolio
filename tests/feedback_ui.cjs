// Reflection controller behavior; production browser tests verify the native DOM.
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const keys=['recommendation_suitability','environment_match','journey_burden_perception','activity_usefulness','overall_satisfaction','choose_similar_again'];
const data=()=>({selected:true,feedback:null,applicability:Object.fromEntries(keys.map(k=>[k,['recommendation_suitability','overall_satisfaction'].includes(k)]))});
function setup(auth={},options={}){
 const nodes={},calls=[],focus={id:null};let active={id:'synthetic-experience'};
 function node(tag='div'){
  return {tag,children:[],attributes:{},disabled:false,hidden:false,value:'',textContent:'',
   appendChild(child){child.parent=this;this.children.push(child);return child;},
   replaceChildren(){this.children=[];},setAttribute(k,v){this.attributes[k]=v;},
   focus(){focus.id=this.id;},closest(){let p=this;while(p){if(p.hidden)return p;p=p.parent;}return null;},
   querySelector(){return find(nodes['feedback-fields'],n=>n.tag==='select'&&!n.disabled);}};
 }
 function find(n,p){if(p(n))return n;for(const c of n.children){const r=find(c,p);if(r)return r;}return null;}
 for(const id of ['feedback-card','feedback-fields','feedback-form','feedback-review','feedback-status','feedback-send','feedback-edit','feedback-preview','feedback-process-retry','feedback-reload','feedback-review-values'])nodes[id]=Object.assign(node(),{id});
 Object.defineProperty(nodes['feedback-form'],'elements',{get:()=>Object.fromEntries(keys.map(k=>[k,find(nodes['feedback-fields'],n=>n.name===k)]))});
 const context={window:{},document:{getElementById:id=>nodes[id],createElement:node},
  HealingPathAuth:{demo:()=>!!options.demo,request:async()=>data(),write:async(path,body)=>{calls.push({path,body});return {personalization_processing:{status:'processed',decision:{reason:'PERSONALIZATION_DISABLED'}}};},...auth},
  activeExperience:{get:()=>active},endExperience:async()=>{},HealingPathPersonalization:{refresh(){}},experienceError(e){calls.push({expired:e.status});}};
 vm.runInNewContext(fs.readFileSync('feedback.js','utf8'),context);
 return {ui:context.window.HealingPathFeedback,nodes,calls,focus,choose:(k,v)=>{nodes['feedback-form'].elements[k].value=v;},clearActive:()=>active=null};
}
const event={preventDefault(){}};
test('load is visible and cannot be duplicated by reload; failed load is recoverable',async()=>{
 let done,reads=0;const x=setup({request:()=>{reads++;return new Promise(r=>done=r);}});
 const pending=x.ui.enter();await new Promise(r=>setImmediate(r));
 assert.equal(x.nodes['feedback-card'].attributes['aria-busy'],'true');assert.equal(x.nodes['feedback-reload'].disabled,true);
 assert.match(x.nodes['feedback-status'].textContent,/確認しています/);await x.ui.reload();assert.equal(reads,1);
 done(data());await pending;assert.equal(x.nodes['feedback-reload'].disabled,false);
});
test('canonical applicability, null defaults and satisfaction anchors stay distinct',async()=>{
 const x=setup();await x.ui.enter();const f=x.nodes['feedback-form'].elements;
 assert.equal(f.environment_match.disabled,true);assert.equal(f.choose_similar_again.disabled,true);
 assert.match(x.nodes['feedback-fields'].children.find(c=>c.id==='feedback-environment_match-hint').textContent,/到着/);
 assert.equal(f.environment_match.attributes['aria-describedby'],'feedback-environment_match-hint');
 assert.match(f.overall_satisfaction.children[1].textContent,/まったく満足していない/);
 assert.match(f.overall_satisfaction.children[5].textContent,/とても満足している/);
 assert.match(f.recommendation_suitability.children[5].textContent,/とてもそう思う/);
 x.ui.review(event);assert.equal(x.calls.length,0);assert.match(x.nodes['feedback-status'].textContent,/1項目以上/);
 x.choose('overall_satisfaction','5');x.choose('environment_match','5');x.ui.review(event);
 assert.equal(x.focus.id,'feedback-send');assert.match(x.nodes['feedback-review-values'].children[4].textContent,/5 — とても満足している/);
 await x.ui.save();assert.equal(x.calls[0].body.environment_match,null);assert.equal(x.calls[0].body.overall_satisfaction,5);
 assert.equal(x.calls[0].body.choose_similar_again,null);
});
test('review/edit focus, one in-flight submission, reload guard and immutable success',async()=>{
 let done,writes=0;const x=setup({write:()=>{writes++;return new Promise(r=>done=r);}});await x.ui.enter();
 x.choose('recommendation_suitability','4');x.ui.review(event);x.ui.edit();assert.equal(x.focus.id,'feedback-recommendation_suitability');x.ui.review(event);
 const pending=x.ui.save();await x.ui.save();await x.ui.reload();assert.equal(writes,1);assert.equal(x.nodes['feedback-reload'].disabled,true);
 done({personalization_processing:{status:'processed',decision:{reason:'PERSONALIZATION_DISABLED'}}});await pending;
 assert.equal(x.focus.id,'feedback-status');assert.match(x.nodes['feedback-status'].textContent,/保存しました/);
 await x.ui.save();x.ui.edit();assert.equal(writes,1);assert.equal(x.nodes['feedback-fields'].disabled,true);
});
test('uncertain network failure retains the exact draft for a deliberate retry',async()=>{
 const sent=[];const x=setup({write:async(path,body)=>{sent.push(JSON.stringify(body));if(sent.length===1)throw new Error('offline');return {personalization_processing:{status:'processed',decision:{reason:'MISSING_ENVIRONMENT_FEEDBACK'}}};}});
 await x.ui.enter();x.choose('recommendation_suitability','4');x.ui.review(event);await x.ui.save();
 assert.match(x.nodes['feedback-status'].textContent,/保存を確認できません/);assert.equal(x.nodes['feedback-review'].hidden,false);
 await x.ui.save();assert.equal(sent[0],sent[1]);assert.match(x.nodes['feedback-status'].textContent,/補正は行われません/);
});
test('pending processing retry never resubmits immutable feedback',async()=>{
 const calls=[];const x=setup({write:async(path,body)=>{calls.push(path);return path.endsWith('/process')?{status:'processed',decision:{reason:'APPLIED'}}:{personalization_processing:{status:'pending'}};}});
 await x.ui.enter();x.choose('overall_satisfaction','4');x.ui.review(event);await x.ui.save();
 assert.equal(x.nodes['feedback-process-retry'].hidden,false);assert.match(x.nodes['feedback-status'].textContent,/保存しました.*まだ完了/);
 await x.ui.retry();assert.equal(calls.length,2);assert.match(calls[1],/feedback\/process$/);assert.equal(x.nodes['feedback-process-retry'].hidden,true);
 assert.match(x.nodes['feedback-status'].textContent,/保存済み.*補正を更新/);
});
test('previously submitted values lock without new submission',async()=>{
 const response=data();response.feedback={...Object.fromEntries(keys.map(k=>[k,null])),overall_satisfaction:3,personalization_processing:{status:'processed',decision:{reason:'PERSONALIZATION_DISABLED'}}};
 const x=setup({request:async()=>response});await x.ui.enter();assert.equal(x.nodes['feedback-form'].elements.overall_satisfaction.value,'3');
 assert.equal(x.nodes['feedback-fields'].disabled,true);assert.match(x.nodes['feedback-status'].textContent,/保存済み.*変更できません/);
 x.ui.review(event);await x.ui.save();assert.equal(x.calls.length,0);
});
test('failed loading can be reloaded and 401 uses existing expiry handling',async()=>{
 let reads=0;const x=setup({request:async()=>{if(++reads===1)throw {status:503};return data();}});
 await x.ui.enter();assert.equal(x.nodes['feedback-form'].hidden,true);assert.equal(x.nodes['feedback-reload'].disabled,false);
 await x.ui.reload();assert.equal(x.nodes['feedback-form'].hidden,false);
 const expired=setup({request:async()=>{throw {status:401};}});await expired.ui.enter();assert.equal(expired.calls[0].expired,401);
});
test('demo, no selection and late cleared responses never create reflection evidence',async()=>{
 const demo=setup({request:async()=>{throw new Error('demo must not read');}}, {demo:true});await demo.ui.enter();assert.match(demo.nodes['feedback-status'].textContent,/保存されません/);assert.equal(demo.calls.length,0);
 const empty=setup({request:async()=>({...data(),selected:false})});await empty.ui.enter();empty.ui.review(event);await empty.ui.save();assert.equal(empty.calls.length,0);assert.equal(empty.nodes['feedback-form'].hidden,true);
 let done;const late=setup({request:()=>new Promise(r=>done=r)});const pending=late.ui.enter();await new Promise(r=>setImmediate(r));late.ui.reset();late.clearActive();done(data());await pending;
 assert.equal(late.nodes['feedback-form'].hidden,true);assert.equal(late.nodes['feedback-status'].textContent,'');assert.equal(late.calls.length,0);
});
