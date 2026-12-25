const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const context={window:{},location:{origin:'https://example.test',hostname:'example.test'},document:{querySelector:()=>null},localStorage:{removeItem(){}},sessionStorage:{removeItem(){},getItem(){return null}},URL};
vm.runInNewContext(fs.readFileSync('auth-client.js','utf8'),context);
const auth=context.window.HealingPathAuth;
test('categorical mapping unchanged',()=>{assert.equal(auth.preference('low'),.25);assert.equal(auth.preference('medium'),.5);assert.equal(auth.preference('high'),.75)});
test('numeric preferences preserve boundaries',()=>{for(const v of [0,.4,1])assert.equal(auth.preference(v),v)});
test('invalid preferences rejected without silent registered defaults',()=>{for(const v of [null,false,{},[],'0.5','unknown',-1,1.1,NaN,Infinity])assert.throws(()=>auth.preference(v))});
test('registered travel must be finite positive numeric',()=>{for(const v of [0,-1,NaN,Infinity,'30',null])assert.throws(()=>auth.settings({green_pref:.5,water_pref:.5,open_pref:.5,max_accept_min:v}))});
test('API base derives same-origin for deployment',()=>assert.equal(auth.apiBase,'https://example.test'));
