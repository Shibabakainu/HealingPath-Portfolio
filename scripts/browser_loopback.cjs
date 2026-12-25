// Test transport only: Chrome -> CDP -> actual loopback HTTP servers.
// Windows may deny Chrome TCP to loopback. Backend auth/CORS/cookies remain real.
const http=require('node:http');
const agent=new http.Agent({keepAlive:false,maxSockets:4});
async function loopback(browser,extra){
 let failure;
 browser.listen(event=>{if(event.method!=='Fetch.requestPaused')return;
  (async()=>{const p=event.params,url=new URL(p.request.url);
   if(extra&&await extra(p,url))return;
   if(url.hostname!=='127.0.0.1'||!['5500','8001'].includes(url.port))return browser.call('Fetch.failRequest',{requestId:p.requestId,errorReason:'BlockedByClient'});
   const result=await new Promise((resolve,reject)=>{
    const headers=Object.fromEntries(Object.entries(p.request.headers).filter(([k])=>!['if-modified-since','if-none-match'].includes(k.toLowerCase())));
    const request=http.request(url,{method:p.request.method,headers,agent},response=>{const bytes=[];response.on('data',x=>bytes.push(x));response.on('aborted',()=>reject(new Error('Loopback response aborted')));response.on('end',()=>resolve({response,body:Buffer.concat(bytes)}));});
    request.setTimeout(5000,()=>request.destroy(new Error('Loopback timeout')));
    request.on('error',reject);if(p.request.postData)request.write(p.request.postData);request.end();
   });
   const headers=[];for(let i=0;i<result.response.rawHeaders.length;i+=2){const name=result.response.rawHeaders[i];if(!['transfer-encoding','connection','content-length'].includes(name.toLowerCase()))headers.push({name,value:result.response.rawHeaders[i+1]});}
   await browser.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:result.response.statusCode,responseHeaders:headers,body:result.body.toString('base64')});
  })().catch(e=>{
   // Navigation may cancel an intercepted map request before fulfillment.
   // Its CDP id is then invalid; real HTTP and other CDP failures still fail tests.
   if(!e.message.includes('"message":"Invalid InterceptionId."'))failure=e;
   browser.call('Fetch.failRequest',{requestId:event.params.requestId,errorReason:'Failed'}).catch(()=>{});
  });
 });
 await browser.call('Fetch.enable',{patterns:[{urlPattern:'http://127.0.0.1:*/*'},{urlPattern:'https://maps.googleapis.com/maps/api/js*'}]});
 return ()=>{if(failure)throw new Error('Loopback fixture transport failed: '+failure.message, {cause:failure});};
}
module.exports={loopback};
