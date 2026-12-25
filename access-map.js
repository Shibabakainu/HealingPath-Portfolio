/* Access overview and explicit location. No provider routes, persistence or logging. */
(function(root){
 'use strict';
 function valid(p){return p&&typeof p.latitude==='number'&&Number.isFinite(p.latitude)&&Math.abs(p.latitude)<=90&&typeof p.longitude==='number'&&Number.isFinite(p.longitude)&&Math.abs(p.longitude)<=180&&Number.isFinite(p.accuracy)&&p.accuracy>=0&&p.accuracy<=1000;}
 function locationState(environment,changed){
  let revision=0,denied=false,current=null,status='station',timer;
  function publish(){changed({status,current:current?{...current}:null,denied});}
  function clear(){revision++;clearTimeout(timer);current=null;status='station';publish();}
  function deny(){if(denied)return;revision++;clearTimeout(timer);current=null;status='denied';denied=true;publish();}
  function request(){
   // Invalidate old GPS without briefly publishing a new station-map request.
   // That render would race with the pending GPS state and hide the overview.
   revision++;clearTimeout(timer);current=null;if(denied){status='denied';publish();return;}
   if(!environment.secure()){status='insecure';publish();return;}
   const geo=environment.geolocation();if(!geo?.getCurrentPosition){status='unsupported';publish();return;}
   const token=revision;status='loading';publish();
   function fail(reason){if(token!==revision)return;revision++;clearTimeout(timer);current=null;status=reason;if(reason==='denied')denied=true;publish();}
   timer=setTimeout(()=>fail('timeout'),20000);
   try{geo.getCurrentPosition(position=>{
    if(token!==revision)return;
    const p=position?.coords;if(!valid(p)){fail('accuracy');return;}
    revision++;clearTimeout(timer);current={latitude:p.latitude,longitude:p.longitude,accuracy:p.accuracy};status='current';publish();
   },error=>fail(error?.code===1?'denied':error?.code===3?'timeout':'unavailable'),{maximumAge:0,timeout:10000,enableHighAccuracy:false});}
   catch{fail('unavailable');}
  }
  return {clear,request,deny};
 }
 if(typeof module!=='undefined'&&module.exports){module.exports={valid,locationState};return;}
 const doc=root.document,t=k=>root.HealingPathI18n.t('access.'+k);
 const section=doc.createElement('section');section.id='access-overview';section.className='journey-panel access-overview';section.setAttribute('data-i18n-ignore','');
 const heading=doc.createElement('h2'),mapNote=doc.createElement('p'),canvas=doc.createElement('div'),field=doc.createElement('fieldset'),legend=doc.createElement('legend'),privacy=doc.createElement('p'),statusNote=doc.createElement('p');
 canvas.id='access-map-canvas';canvas.className='access-map-canvas';canvas.hidden=true;canvas.setAttribute('role','region');mapNote.setAttribute('role','status');statusNote.setAttribute('role','status');
 field.id='access-origin';field.appendChild(legend);
 function radio(value){const label=doc.createElement('label'),input=doc.createElement('input'),span=doc.createElement('span');input.type='radio';input.name='access-origin';input.value=value;input.id='access-origin-'+value;label.append(input,span);field.appendChild(label);return {input,span};}
 const station=radio('station'),device=radio('current');
 section.append(heading,mapNote,canvas,field,privacy,statusNote);doc.getElementById('journey-content').prepend(section);
 let version=0,map=null,markers=[],current=null,suppress=false,selection=null,mapStatus='overview',locationStatus='station';
 function strings(){
  heading.textContent=t('title');legend.textContent=t('origin');station.span.textContent=t('station');device.span.textContent=t('current');privacy.textContent=t('privacy');
  mapNote.textContent=t(mapStatus);statusNote.textContent=t(locationStatus==='current'?'current_origin':locationStatus);canvas.setAttribute('aria-label',t('title'));
 }
 function clearMap(){for(const marker of markers)marker.map=null;markers=[];map=null;canvas.replaceChildren();canvas.hidden=true;}
 async function show(){
  if(root.cur!==3||!root.selectedRecommendation)return;
  const token=++version,id=root.selectedRecommendation.spot_id;clearMap();mapStatus='loading_map';strings();
  try{
   const config=await root.HealingPathMaps.config();if(token!==version)return;
   const destination=config.detail_destinations?.[id];
   if(!destination||!valid({...destination,accuracy:0})){mapStatus='missing_destination';strings();return;}
   if(!config.maps?.browser_api_key){mapStatus='missing_map';strings();return;}
   await root.HealingPathMaps.load(config.maps);if(token!==version||root.cur!==3)return;
   canvas.hidden=false;const position={lat:destination.latitude,lng:destination.longitude};
   map=new google.maps.Map(canvas,{center:position,zoom:14,mapId:config.maps.map_id||'DEMO_MAP_ID',clickableIcons:false});
   const locale=root.HealingPathI18n.getLocale(),row=root.selectedRecommendation;
   const name=row.display?.[locale]?.name||root.HealingPathI18n.spots[id]?.[locale]?.name||row.spot_name;
   markers.push(new google.maps.marker.AdvancedMarkerElement({map,position,title:name+' — '+t(destination.kind==='approved_arrival'?'arrival':'reference')}));
   const ctx=root.HealingPathDirections.context(),origin=current||config.map_origins?.[ctx.originId==='legacy_reference'?'kobe-sannomiya':ctx.originId];
   if(origin&&valid({...origin,accuracy:0})){
    const p={lat:origin.latitude,lng:origin.longitude};markers.push(new google.maps.marker.AdvancedMarkerElement({map,position:p,title:t(current?'current':'station')}));
    const bounds=new google.maps.LatLngBounds();bounds.extend(position);bounds.extend(p);map.fitBounds(bounds,32);
   }
   if(map.getMapCapabilities&&google.maps.event?.addListenerOnce)google.maps.event.addListenerOnce(map,'mapcapabilities_changed',()=>{if(token===version&&map?.getMapCapabilities().isAdvancedMarkersAvailable===false)failure();});
   mapStatus=destination.kind==='approved_arrival'?'overview':'facility';strings();
  }catch{if(token===version){clearMap();mapStatus='missing_map';strings();}}
 }
 const location=locationState({secure:()=>root.isSecureContext,geolocation:()=>root.navigator.geolocation},value=>{
  current=value.current;locationStatus=value.status;station.input.checked=!current&&value.status!=='loading';device.input.checked=!!current||value.status==='loading';device.input.disabled=value.denied;
  root.HealingPathDirections.setCurrent(current,value.status==='loading');strings();if(root.cur===3&&!suppress&&value.status!=='loading')show();
  if(value.status==='denied')root.dispatchEvent(new Event('healingpath:locationdenied'));
 });
 function clear(){selection=null;version++;clearMap();suppress=true;location.clear();suppress=false;}
 function failure(){version++;clearMap();mapStatus='missing_map';strings();}
 station.input.onchange=()=>{if(station.input.checked)location.clear();};
 device.input.onchange=()=>{if(device.input.checked)location.request();};
 root.addEventListener('healingpath:screenchange',()=>{
  // Screen changes invalidate both pending geolocation and old map callbacks.
  if(root.cur!==3){clear();return;}
  // resize calls goTo(cur); it is not a new journey or a new GPS choice.
  if(selection!==root.selectedRecommendation){selection=root.selectedRecommendation;location.clear();}
 });
 root.addEventListener('healingpath:locationdenied',()=>location.deny());
 doc.getElementById('journey-mode').addEventListener('change',()=>location.clear());
 root.addEventListener('pagehide',clear);
 root.addEventListener('healingpath:localechange',()=>{strings();if(root.cur===3)show();});
 root.HealingPathMaps.onFailure(failure);
 root.HealingPathAccessMap={clear};strings();station.input.checked=true;
})(typeof window!=='undefined'?window:globalThis);
