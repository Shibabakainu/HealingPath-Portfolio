// Dependency-free Chromium DevTools driver for direct production-page checks.
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {StringDecoder}=require('node:string_decoder');
async function openBrowser(executable) {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'HealingPath-direct-'));
  const child = spawn(executable, ['--headless', '--disable-gpu', '--no-first-run',
    '--disable-extensions', '--remote-debugging-pipe', '--user-data-dir='+profile,
    'about:blank'], {windowsHide:true, stdio:['ignore','ignore','pipe','pipe','pipe']});
  let sequence=0, buffer='', stderr='';
  const pending=new Map(), listeners=new Set();
  const decoder=new StringDecoder('utf8');
  child.stderr.on('data',chunk=>stderr+=chunk);
  child.stdio[4].on('data',chunk=>{
    buffer+=decoder.write(chunk);
    let boundary;
    while((boundary=buffer.indexOf('\0'))>=0) {
      const message=JSON.parse(buffer.slice(0,boundary));
      buffer=buffer.slice(boundary+1);
      if(message.id && pending.has(message.id)) {
        const {resolve,reject,timer}=pending.get(message.id);
        clearTimeout(timer);pending.delete(message.id);
        message.error?reject(new Error(JSON.stringify(message.error))):resolve(message.result);
      } else for(const listener of listeners) listener(message);
    }
  });
  const fail=error=>{for(const item of pending.values()){clearTimeout(item.timer);item.reject(error);}pending.clear();};
  child.on('error',fail);
  child.stdio[3].on('error',fail);
  child.on('exit',code=>fail(new Error('Chromium exited '+code+': '+stderr.slice(-1500))));
  function send(method,params={},sessionId) {
    return new Promise((resolve,reject)=>{
      const id=++sequence;
      const timer=setTimeout(()=>{pending.delete(id);reject(new Error('CDP timeout: '+method+' '+stderr.slice(-1000)));},15000);
      pending.set(id,{resolve,reject,timer});
      child.stdio[3].write(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})})+'\0');
    });
  }
  try {
    const {targetId}=await send('Target.createTarget',{url:'about:blank'});
    const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true});
    const call=(method,params)=>send(method,params,sessionId);
    await call('Page.enable');await call('Runtime.enable');await call('Network.enable');await call('Log.enable');
    const evaluate=async expression=>{
      const result=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
      if(result.exceptionDetails)throw new Error(JSON.stringify(result.exceptionDetails));
      return result.result.value;
    };
    const wait=async (expression,timeout=10000)=>{
      const end=Date.now()+timeout;
      while(Date.now()<end){if(await evaluate(expression))return;await new Promise(resolve=>setTimeout(resolve,100));}
      throw new Error('Timed out waiting for '+expression);
    };
    const click=async selector=>{
      const point=await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});if(!e)throw new Error('Missing click target');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
      await call('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',clickCount:1,...point});
      await call('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',clickCount:1,...point});
    };
    return {call,evaluate,wait,click,listen:listener=>listeners.add(listener),
      close:async()=>{try{await send('Browser.close');}catch{}child.kill();}};
  } catch(error){child.kill();throw error;}
}
module.exports={openBrowser};
