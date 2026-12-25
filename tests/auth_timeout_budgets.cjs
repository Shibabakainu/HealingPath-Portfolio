const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
test('only experience creation and linked routes receive derived longer budgets',async()=>{
 const timers=[];
 const context={window:{},location:{origin:'https://example.test',hostname:'example.test'},document:{querySelector:()=>null},localStorage:{removeItem(){}},sessionStorage:{removeItem(){},getItem(){return null}},URL,AbortController,setTimeout:(fn,ms)=>{timers.push(ms);return 1},clearTimeout(){},fetch:async()=>({ok:true,json:async()=>({})})};
 vm.runInNewContext(fs.readFileSync('auth-client.js','utf8'),context);
 const auth=context.window.HealingPathAuth;
 await auth.request('/api/experiences',{method:'POST'});
 await auth.request('/api/experiences/synthetic-id/journey',{method:'POST'});
 await auth.request('/api/profile');await auth.request('/api/experiences');
 assert.deepEqual(timers,[40000,16000,10000,10000]);
});
