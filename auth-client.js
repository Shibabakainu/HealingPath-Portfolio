/* Backend authority; only the explicit demo UI mode is stored. */
window.HealingPathAuth=(function(){
  'use strict';
  for(const key of ['healingPathAccount','healingPathProfile'])try{localStorage.removeItem(key);}catch(error){}
  for(const key of ['healingPathLoggedIn','healingPathSession'])try{sessionStorage.removeItem(key);}catch(error){}
  const meta=document.querySelector('meta[name="healingpath-api-base"]');
  let apiBase=location.origin,configured=window.HEALINGPATH_API_BASE_URL||(meta&&meta.content);
  if(['localhost','127.0.0.1','[::1]'].includes(location.hostname))apiBase=location.protocol+'//'+location.hostname+':8000';
  if(configured){try{const u=new URL(configured,location.href);if(['https:','http:'].includes(u.protocol)&&!u.username&&!u.password&&!u.search&&!u.hash)apiBase=u.href.replace(/\/$/,'');}catch(error){}}
  let csrf=null,bootstrapPending=null;
  function demo(){try{return sessionStorage.getItem('healingPathMode')==='demo';}catch(error){return false;}}
  function setDemo(value){try{value?sessionStorage.setItem('healingPathMode','demo'):sessionStorage.removeItem('healingPathMode');}catch(error){}}
  async function request(path,options={}){
    const timeout=['/api/experiences','/api/experiences/discovery','/api/discovery'].includes(path)&&options.method==='POST'?40000:/^\/api\/experiences\/[^/]+\/journey$/.test(path)?16000:10000;
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeout);
    try{
      const response=await fetch(apiBase+path,{...options,credentials:'include',cache:'no-store',signal:controller.signal});
      if(!response.ok){const error=new Error('request');error.status=response.status;throw error;}
      return await response.json();
    }finally{clearTimeout(timer);}
  }
  async function bootstrap(){
    if(!bootstrapPending)bootstrapPending=request('/api/auth/csrf').then(value=>{csrf=value.csrf_token;return csrf;}).finally(()=>{bootstrapPending=null;});
    return bootstrapPending;
  }
  async function write(path,body,method='POST'){
    await bootstrap();
    try{return await request(path,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},...(body?{body:JSON.stringify(body)}:{})});}
    finally{csrf=null;}
  }
  function loginRequired(){setDemo(false);location.replace('login.html#expired');}
  function preference(value){const levels={low:.25,medium:.5,high:.75};if(typeof value==='string'&&Object.hasOwn(levels,value))value=levels[value];if(typeof value!=='number'||!Number.isFinite(value)||value<0||value>1)throw new Error('profile');return value;}
  function settings(profile){
    const travel=profile.max_accept_min;
    if(typeof travel!=='number'||!Number.isFinite(travel)||travel<=0)throw new Error('profile');
    return {profile:{green_pref:preference(profile.green_pref),water_pref:preference(profile.water_pref),open_pref:preference(profile.open_pref)},max_accept_min:travel,source:'registered',transport_mode:({walk:'walking',bicycle:'bicycling',public_transport:'transit',car:'driving'})[profile.transport_mode]||'external'};
  }
  return {apiBase,request,write,bootstrap,demo,setDemo,loginRequired,preference,settings};
})();
