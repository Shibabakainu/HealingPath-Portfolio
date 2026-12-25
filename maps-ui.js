/* One on-demand Google loader. Keys and route/GPS geometry stay in page RAM. */
(function(root){
 'use strict';
 let configPromise,loader,detailMap,detailMarkers=[],detailLine,version=0,spotId=null,route=null,shown=false,authFailed=false;
 const counts={},t=(key,params)=>root.HealingPathI18n.t('integration.'+key,params),doc=root.document;
 function diagnostic(status,start=performance.now()){
  counts[status]=(counts[status]||0)+1;
  console.info('healingpath.integration',{integration:'maps_browser',status,elapsed_ms:Math.round(performance.now()-start),count:counts[status]});
 }
 function config(){if(!configPromise)configPromise=root.HealingPathAuth.request('/api/journey/config').catch(e=>{configPromise=null;throw e;});return configPromise;}
 const failures=new Set();
 function load(value){
  if(!value.browser_api_key)return Promise.reject(new Error('missing_configuration'));
  if(authFailed)return Promise.reject(new Error('maps_unavailable'));
  if(loader)return loader;
  loader=new Promise((resolve,reject)=>{
   const script=doc.createElement('script');let settled=false;const start=performance.now();
   function finish(ok){if(settled)return;settled=true;clearTimeout(timer);if(ok){diagnostic('loaded',start);resolve();}else{script.remove();loader=null;diagnostic('load_failed',start);reject(new Error('maps_unavailable'));}}
   root.healingPathMapsReady=()=>finish(!!root.google?.maps?.marker?.AdvancedMarkerElement);
   root.gm_authFailure=()=>{authFailed=true;finish(false);diagnostic('authorization_failed');for(const fn of failures)fn();};
   const url=new URL('https://maps.googleapis.com/maps/api/js');url.searchParams.set('key',value.browser_api_key);
   url.searchParams.set('callback','healingPathMapsReady');url.searchParams.set('loading','async');url.searchParams.set('libraries','geometry,marker');url.searchParams.set('v','weekly');
   script.src=url.href;script.async=true;script.onerror=()=>finish(false);
   const timer=setTimeout(()=>finish(false),10000);doc.head.appendChild(script);
  });return loader;
 }
 function point(p){return p&&Number.isFinite(p.latitude)&&Math.abs(p.latitude)<=90&&Number.isFinite(p.longitude)&&Math.abs(p.longitude)<=180;}
 function clearMarkers(){for(const m of detailMarkers)m.map=null;detailMarkers=[];if(detailLine){detailLine.setMap(null);detailLine=null;}}
 const section=doc.createElement('section');section.id='detail-map-section';section.className='detail-map-section';section.setAttribute('data-i18n-ignore','');
 const title=doc.createElement('h2'),note=doc.createElement('p'),button=doc.createElement('button'),canvas=doc.createElement('div'),external=doc.createElement('a');
 note.setAttribute('role','status');button.type='button';button.className='text-button';button.id='detail-map-load';canvas.className='detail-map-canvas';canvas.hidden=true;
 external.target='_blank';external.rel='noopener noreferrer';section.append(title,note,button,canvas,external);doc.querySelector('.detail-secondary').appendChild(section);
 let message='map_hint';
 function strings(){title.textContent=t('map_title');button.textContent=t('map_show');note.textContent=t(message)+(message==='map_walking'&&route?' '+t('map_route_time',{n:Math.ceil(route.result.duration_seconds/60)}):'');external.textContent=t('map_external');}
 function failed(){version++;clearMarkers();detailMap=null;canvas.replaceChildren();canvas.hidden=true;message='map_failed';strings();button.disabled=false;}
 failures.add(failed);
 async function show(){
  if(!root.selectedRecommendation||button.disabled)return;
  const token=version,id=spotId,start=performance.now();button.disabled=true;message='map_loading';strings();
  try{
   const value=await config();if(token!==version||id!==spotId)return;
   const destination=value.detail_destinations?.[id];
   if(!point(destination)){message='map_no_point';diagnostic('missing_coordinates');return;}
   if(!value.maps?.browser_api_key){message='map_missing_key';diagnostic('missing_key');return;}
   await load(value.maps);if(token!==version||id!==spotId)return;
   const position={lat:destination.latitude,lng:destination.longitude};canvas.hidden=false;
   if(!detailMap)detailMap=new google.maps.Map(canvas,{center:position,zoom:14,mapId:value.maps.map_id||'DEMO_MAP_ID',clickableIcons:false});
   clearMarkers();detailMap.setCenter(position);detailMap.setZoom(14);
   if(detailMap.getMapCapabilities&&google.maps.event?.addListenerOnce)google.maps.event.addListenerOnce(detailMap,'mapcapabilities_changed',()=>{if(detailMap?.getMapCapabilities().isAdvancedMarkersAvailable===false)failed();});
   detailMarkers.push(new google.maps.marker.AdvancedMarkerElement({map:detailMap,position,title:root.HealingPathI18n.translateText(root.selectedRecommendation.spot_name)}));
   const origin=value.map_origins?.[root.HealingPathOrigin.get()?.origin?.origin_id];
   if(point(origin))detailMarkers.push(new google.maps.marker.AdvancedMarkerElement({map:detailMap,position:{lat:origin.latitude,lng:origin.longitude},title:t('station_marker')}));
   message=destination.kind==='approved_arrival'?'map_arrival':'map_reference';
   if(route?.spot_id===id){
    const path=google.maps.geometry.encoding.decodePath(route.result.encoded_polyline);
    if(path.length<2||!path.every(p=>Number.isFinite(p.lat())&&Number.isFinite(p.lng())&&Math.abs(p.lat())<=90&&Math.abs(p.lng())<=180))throw new Error('invalid_geometry');
    clearMarkers();detailMarkers=[new google.maps.marker.AdvancedMarkerElement({map:detailMap,position:{lat:route.origin.latitude,lng:route.origin.longitude},title:t('gps_marker')}),new google.maps.marker.AdvancedMarkerElement({map:detailMap,position:{lat:route.arrival.latitude,lng:route.arrival.longitude},title:t('arrival_marker')})];
    detailLine=new google.maps.Polyline({map:detailMap,path,strokeColor:'#1a7a4a',strokeWeight:4});
    const bounds=new google.maps.LatLngBounds();path.forEach(p=>bounds.extend(p));detailMap.fitBounds(bounds,32);message='map_walking';
   }else if(point(origin)){const bounds=new google.maps.LatLngBounds();bounds.extend(position);bounds.extend({lat:origin.latitude,lng:origin.longitude});detailMap.fitBounds(bounds,32);}
   shown=true;diagnostic('ready',start);
  }catch{failed();diagnostic('initialization_failed',start);}
  finally{if(token===version){button.disabled=false;strings();}}
 }
 function update(){
  const row=root.selectedRecommendation;if(!row)return;
  if(spotId!==row.spot_id){version++;spotId=row.spot_id;button.disabled=false;clearMarkers();canvas.hidden=true;shown=false;message='map_hint';if(route?.spot_id!==spotId)route=null;}
  root.HealingPathDirections.bind(external);
  strings();if(shown)show();
 }
 button.onclick=show;
 root.addEventListener('healingpath:screenchange',e=>{if(e.detail===2)update();});
 root.addEventListener('healingpath:localechange',strings);
 root.HealingPathMaps={config,load,show,onFailure:fn=>failures.add(fn),diagnostics:()=>({...counts}),
  setRoute:(id,result,origin,arrival)=>{route={spot_id:id,result,origin:{...origin},arrival:{...arrival}};},
  clear:()=>{root.HealingPathAccessMap?.clear();root.HealingPathDirections.clear(external);version++;spotId=null;route=null;shown=false;button.disabled=false;clearMarkers();detailMap=null;canvas.replaceChildren();canvas.hidden=true;}};
 strings();
})(window);
