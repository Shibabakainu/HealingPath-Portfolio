/* Temporary location/map state. Registered bounded outcomes use injected persistence. */
window.HealingPathJourney=(function(){
  'use strict';
  var options,version=0,state=null,controller=null,configPromise=null,mapsPromise=null;
  var suppressRecording=false;
  var map=null,markers=[],line=null,permissionDenied=false,activityMetadata=null;
  // Presentation only: titles may change locale without recreating a map/route.
  function displayLabel(source){return window.HealingPathI18n?HealingPathI18n.translateText(source):source;}
  function localizeAccess(){
    const selected=options.getSelection();if(!state||!state.destination||!selected)return;
    const locale=window.HealingPathI18n.getLocale(),access=selected.arrival;
    el('journey-spot-name').textContent=selected.display?.[locale]?.name||window.HealingPathI18n.spots[selected.spot_id]?.[locale]?.name||displayLabel(selected.spot_name);
    if(access&&window.HealingPathOrigin.get()?.origin?.origin_id!=='legacy_reference'){
      state.destination.access_note=displayLabel(access.remaining_access[locale]||access.remaining_access.ja)+' '+displayLabel(access.notes[locale]||access.notes.ja);
    }
    el('journey-access-note').textContent=displayLabel(state.destination.access_note);
    el('activity-access').textContent=displayLabel(state.destination.access_note+' 入口・駅・橋などの経路の到着地点と、各体験場所は同じとは限りません。');
  }
  function localizeMarkers(){
    if(markers.length===2&&state&&state.destination){markers[0].title=displayLabel(state.destination.arrival.label);markers[1].title=displayLabel('今回の現在地');}
  }
  function recordActivity(){
    if(suppressRecording||!options.onActivity||!state||!state.activity.readiness)return;
    var a=state.activity;
    options.onActivity({spot_id:state.selected_spot_id,arrival_confirmed:a.confirmed,readiness_mode:a.readiness,
      requested_duration_min:a.duration,activity_duration_min:a.selected?a.selected.duration_minutes:null,
      activity_family:a.selected?a.selected.activity_family:null});
  }
  function clearActivity(){
    document.querySelectorAll('#activity-checklist input').forEach(input=>input.checked=false);
    var duration=window.HealingPathSite?.duration?.()||5;
    if(state)state.activity={confirmed:false,readiness:null,duration:duration,result:null,selected:null,status:'idle'};
    el('activity-arrived').checked=false;el('activity-duration').value=String(duration);
    el('activity-output').hidden=true;el('activity-status').textContent='';
    el('activity-alternatives').replaceChildren();
    document.querySelectorAll('[data-readiness]').forEach(function(b){b.setAttribute('aria-pressed','false');});
    el('journey-travel').open=true;
  }
  function showActivity(index){
    document.querySelectorAll('#activity-checklist input').forEach(input=>input.checked=false);
    var a=state.activity,item=a.result.suggestions[index];a.selected=item;
    el('activity-output').hidden=false;el('activity-title').textContent=item.title_ja;
    el('activity-area').textContent='対象の場所：'+item.area+'（今いる場所と異なる場合は、現地で確認してください）';
    el('activity-instruction').textContent=item.short_instruction_ja;
    el('activity-time').textContent='過ごす時間の目安：'+item.duration_minutes+'分（途中で終了できます）';
    el('activity-reason').textContent=HealingPathActivity.explain(item.reason_codes);
    el('activity-limitations').textContent=item.limitations.join(' ');
    el('activity-alternatives').replaceChildren();
    a.result.suggestions.forEach(function(other,i){if(i===index)return;var b=document.createElement('button');b.textContent='別の過ごし方：'+other.title_ja;b.addEventListener('click',function(){if(state&&state.activity===a)showActivity(i);});el('activity-alternatives').appendChild(b);});
    recordActivity();
  }
  function activityChoice(mode){
    if(!state||!state.destination||!state.activity)return;
    if(state.route_status==='loading'&&mode!=='stop')return;
    var a=state.activity;if(mode)a.readiness=mode;
    a.confirmed=el('activity-arrived').checked;a.duration=Number(el('activity-duration').value);
    el('activity-output').hidden=true;el('activity-alternatives').replaceChildren();a.selected=null;
    document.querySelectorAll('[data-readiness]').forEach(function(b){b.setAttribute('aria-pressed',String(b.dataset.readiness===a.readiness));});
    if(!a.readiness)return;
    var metadata=activityMetadata&&activityMetadata.find(function(d){return d.spot_id===state.selected_spot_id;});
    a.result=HealingPathActivity.select({confirmed:a.confirmed,readiness:a.readiness,duration:a.duration,
      supported:metadata?metadata.supported:[],effective_state:(state.effective_snapshot||{}).effective_state,
      route_status:state.destination.runtime_route_status,route:state.route,
      additional_access:!state.destination.arrival||state.destination.arrival.access_stage_type!=='experience_area'});
    a.status=a.result.status;
    var messages={awaiting_arrival:'体験する場所への到着と利用状況を確認してから選べます。',stopped:'ここで終了しても大丈夫です。よければ振り返り画面へ進めます。',no_capability:'この条件で確認済みの過ごし方はありません。案内を終了したり、振り返ることもできます。',ready:'よければ、記載の場所で無理のない範囲で選べます。'};
    el('activity-status').textContent=messages[a.status];
    if(a.status==='ready'){showActivity(0);el('journey-travel').open=false;}
    else recordActivity();
  }
  function el(id){return document.getElementById(id);}
  function active(token){return state&&version===token&&state.journey_version===token;}
  function status(message){el('journey-status').textContent=message;}
  function clearMap(){
    markers.forEach(function(marker){marker.map=null;});markers=[];
    if(line){line.setMap(null);line.setPath([]);}
    line=null;map=null;
    el('journey-map').replaceChildren();el('journey-map-wrap').hidden=true;
  }
  function reset(){
    clearActivity();el('activity-panel').hidden=true;
    version++;
    if(controller) controller.abort();controller=null;
    if(state){state.origin=null;state.route=null;state.effective_snapshot=null;}
    state=null;clearMap();
    el('journey-summary').hidden=true;el('journey-content').hidden=true;
    el('journey-status').textContent='';el('journey-map-message').textContent='';
    window.HealingPathDirections.clear(el('journey-external'));el('journey-official').removeAttribute('href');
  }
  async function loadConfig(){
    if(!configPromise){
      configPromise=(async function(){
        var abort=new AbortController(),timer=setTimeout(function(){abort.abort();},6000);
        try{
          if(window.HealingPathMaps)return await window.HealingPathMaps.config();
          var response=await fetch(options.apiBase+'/api/journey/config',{cache:'no-store',signal:abort.signal});
          if(!response.ok) throw new Error('config');
          var value=await response.json();
          if(!Array.isArray(value.destinations)) throw new Error('config');
          return value;
        }catch(error){
          // Safe static projection keeps official-access links usable if the API is down.
          var metadata=await fetch('data/journey_metadata.json',{cache:'no-store'});
          if(!metadata.ok) throw new Error('metadata');
          return {destinations:await metadata.json(),routes_available:false,maps:{browser_api_key:null}};
        }finally{clearTimeout(timer);}
      })().catch(function(error){configPromise=null;throw error;});
    }
    return configPromise;
  }
  function externalLink(){
    var destination=state.destination;
    window.HealingPathDirections.bind(el('journey-external'));
    el('journey-official').href=destination.official_access_url;
  }
  function readyMessage(){
    var internal=state.destination.runtime_route_status==='INTERNAL_ROUTE_READY';
    var walking=state.mode==='walking';
    el('journey-locate').disabled=!internal||!walking||!state.config.routes_available||permissionDenied||state.attempts>=2;
    el('journey-locate').textContent=state.attempts?'もう一度現在地から確認':'現在地から確認';
    if(!internal) status('このスポットへの経路は外部ナビと公式アクセス情報で確認してください。この画面では現在地を取得せず、移動時間を計算しません。');
    else if(!walking) status('この移動方法の経路はHealingPathでは計算していません。外部ナビで確認できます。徒歩を選んだ場合のみ、この画面で徒歩の概算を確認できます。');
    else if(permissionDenied) status('位置情報の利用が許可されていません。再度の許可要求は行いません。外部ナビまたは三宮からの参考移動時間をご利用ください。');
    else if(!state.config.routes_available) status('現在地からの経路計算を利用できません。外部ナビと公式アクセス情報をご利用ください。');
    else status('ボタンを押すと、現在地から徒歩の概算を確認できます。乗り物を含む行程全体の時間ではありません。');
  }
  async function enter(modeOverride){
    reset();document.querySelectorAll('#activity-panel button,#activity-panel input,#activity-panel select').forEach(e=>e.disabled=false);var selected=options.getSelection();
    el('journey-guard').hidden=!!selected;
    el('journey-spot-name').textContent=selected?selected.spot_name:'スポットを選択してください';
    if(!selected) return;
    var settings=options.getSettings(),token=version;
    state={journey_version:token,selected_spot_id:selected.spot_id,destination:null,config:null,
      origin_status:'not_requested',origin:null,route_status:'idle',route:null,map_status:'not_loaded',
      mode:modeOverride||window.HealingPathDirections.context().mode,user_limit_minutes:settings.max_accept_min,
      attempts:0,effective_snapshot:structuredClone(options.getSnapshot())};
    el('journey-content').hidden=false;el('journey-locate').disabled=true;
    el('journey-mode').value=state.mode;
    el('journey-limit').textContent=settings.max_accept_min+'分';
    const reference=window.HealingPathDirections.context().originId==='legacy_reference';
    el('journey-show-reference').hidden=!reference;
    el('journey-reference').textContent=reference?window.HealingPathOrigin.travelSummary(selected):'';
    el('journey-source').textContent=window.HealingPathOrigin.travelSummary(selected);
    el('journey-reference').hidden=true;el('journey-access-note').textContent='アクセス情報を読み込んでいます。';
    el('journey-official').hidden=true;status('経路確認の準備中です。');
    try{
      var regional=!!selected.arrival&&window.HealingPathOrigin?.get()?.origin?.origin_id!=='legacy_reference';
      var config=regional?{destinations:[],routes_available:false,maps:{browser_api_key:null}}:await loadConfig();if(!active(token)) return;
      var destination=config.destinations.find(function(d){return d.spot_id===selected.spot_id;});
      if(regional){
        var access=selected.arrival,loc=window.HealingPathI18n.getLocale();
        destination={spot_id:selected.spot_id,spot_name:selected.spot_name,arrival:null,runtime_route_status:'EXTERNAL_ONLY',
          access_note:(access.remaining_access[loc]||access.remaining_access.ja)+' '+(access.notes[loc]||access.notes.ja),
          official_access_url:access.official_access_url};
      }
      if(!destination) throw new Error('destination');
      state.destination=destination;state.config=config;
      el('journey-access-note').textContent=destination.access_note;
      el('journey-official').hidden=false;externalLink();readyMessage();
      clearActivity();
      el('activity-access').textContent=destination.access_note+' 入口・駅・橋などの経路の到着地点と、各体験場所は同じとは限りません。';
      localizeAccess();
      if(!activityMetadata){
        var metadataAbort=new AbortController(),metadataTimer=setTimeout(function(){metadataAbort.abort();},3000);
        try{var data=await fetch('data/activity_metadata.json',{cache:'no-store',signal:metadataAbort.signal});if(data.ok){var rows=await data.json();if(Array.isArray(rows))activityMetadata=rows;}}
        catch(error){/* No verified capability means no suggestion. */}finally{clearTimeout(metadataTimer);}
      }
      if(!active(token))return;
      if(regional&&!activityMetadata?.some(d=>d.spot_id===selected.spot_id)){
        // A generic pause does not claim a verified trail, seat or site facility.
        activityMetadata=[...(activityMetadata||[]),{spot_id:selected.spot_id,supported:[{
          capability:'independent_pause',area:'現地で安全と利用可能な場所を自分で確認してください'}]}];
      }
      el('activity-panel').hidden=false;
    }catch(error){
      if(!active(token)) return;
      window.HealingPathDirections.bind(el('journey-external'));
      status('アクセス情報を読み込めませんでした。外部ナビで目的地と入口を確認してください。');
    }
  }
  function position(){
    return new Promise(function(resolve,reject){
      if(!window.isSecureContext) return reject({code:'insecure'});
      if(!navigator.geolocation||typeof navigator.geolocation.getCurrentPosition!=='function') return reject({code:'unsupported'});
      navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:false,timeout:10000,maximumAge:0});
    });
  }
  function locationFailure(error){
    if(error.code===1){permissionDenied=true;window.dispatchEvent(new Event('healingpath:locationdenied'));return '位置情報の利用が許可されませんでした。再度の許可要求は行いません。';}
    if(error.code===3) return '現在地の取得が時間内に完了しませんでした。';
    if(error.code==='unsupported') return 'このブラウザーでは位置情報を利用できません。';
    if(error.code==='insecure') return '位置情報にはHTTPS接続またはローカルの開発環境が必要です。';
    if(error.code==='accuracy') return '現在地の精度が十分でないため経路を計算しませんでした。';
    return '現在地を取得できませんでした。';
  }
  async function locate(){
    if(!state||!state.destination||state.destination.runtime_route_status!=='INTERNAL_ROUTE_READY'||state.mode!=='walking'||
       !state.config.routes_available||permissionDenied||state.attempts>=2||state.route_status==='loading') return;
    // A new explicit attempt also invalidates a pending map render from an older attempt.
    clearActivity();var token=++version,settings=options.getSettings();state.journey_version=token;
    state.user_limit_minutes=settings.max_accept_min;el('journey-limit').textContent=settings.max_accept_min+'分';
    state.attempts++;state.origin=null;state.route=null;clearMap();el('journey-map-message').textContent='';
    state.origin_status='requesting';state.route_status='loading';
    el('journey-summary').hidden=true;el('journey-locate').disabled=true;status('現在地を確認しています…');
    var timer;
    try{
      var pos=await position();if(!active(token)) return;
      var coords=pos.coords;
      if(!coords||!Number.isFinite(coords.latitude)||!Number.isFinite(coords.longitude)||Math.abs(coords.latitude)>90||Math.abs(coords.longitude)>180) throw {code:2};
      if(!Number.isFinite(coords.accuracy)||coords.accuracy<0||coords.accuracy>1000) throw {code:'accuracy'};
      state.origin_status='available';
      state.origin={latitude:coords.latitude,longitude:coords.longitude,accuracy:coords.accuracy};
      status('徒歩の経路を確認しています…');controller=new AbortController();
      timer=setTimeout(function(){if(active(token)&&controller) controller.abort();},12000);
      var body={spot_id:state.selected_spot_id,origin:{latitude:coords.latitude,longitude:coords.longitude},mode:'walking',max_accept_min:state.user_limit_minutes};
      var linked=options.routeRequest&&options.routeRequest(body),result;
      if(linked)result=await linked;
      else{
      var response=await fetch(options.apiBase+'/api/journey/route',{
        method:'POST',cache:'no-store',signal:controller.signal,headers:{'Content-Type':'application/json'},
        body:JSON.stringify(body)
      });
      if(!active(token)) return;
      if(!response.ok) throw new Error('route');
      result=await response.json();
      }
      if(!active(token)) return;
      if(result.spot_id!==state.selected_spot_id||result.status!=='ok'||result.mode!=='walking'||
         !Number.isFinite(result.duration_seconds)||result.duration_seconds<0||!Number.isFinite(result.distance_meters)||result.distance_meters<0||
         typeof result.encoded_polyline!=='string') throw new Error('route');
      state.route=result;state.route_status='ok';
      el('journey-summary').hidden=false;
      el('journey-duration').textContent='約'+Math.ceil(result.duration_seconds/60)+'分';
      el('journey-distance').textContent=(result.distance_meters/1000).toFixed(1)+' km';
      var message={within_tolerance:'設定した移動時間の範囲内です。',exceeds_tolerance:'設定した移動時間を上回ります。別の移動方法や他のスポットも確認できます。',unknown:'設定時間との比較はできませんでした。'};
      el('journey-practicality').textContent=message[result.practicality.status]||message.unknown;
      el('journey-provider').textContent=result.provider==='fake'?'テスト用の合成経路です。実際の移動時間ではありません。':'Googleによる徒歩の概算です。乗車・入園・待ち時間を含む行程全体の時間ではありません。';
      status('徒歩の概算を表示しています。詳しいナビゲーションは外部ナビで確認できます。');
      window.HealingPathMaps?.setRoute(state.selected_spot_id,result,state.origin,state.destination.arrival);
      renderMap(token);
    }catch(error){
      if(!active(token)) return;
      var geo=state.origin_status!=='available';
      state.origin=null;state.route=null;state.route_status='fallback';state.origin_status=geo?'unavailable':'discarded';clearMap();
      status((geo?locationFailure(error):'徒歩経路を確認できませんでした。')+' 外部ナビと公式アクセス情報をご利用ください。三宮からの参考移動時間も確認できます。');
    }finally{
      clearTimeout(timer);
      if(active(token)){
        controller=null;
        el('journey-locate').disabled=permissionDenied||state.attempts>=2;
        el('journey-locate').textContent=state.attempts>=2?'外部ナビをご利用ください':'もう一度現在地から確認';
      }
    }
  }
  function loadMaps(config){
    if(window.HealingPathMaps)return window.HealingPathMaps.load(config);
    if(!mapsPromise){
      mapsPromise=new Promise(function(resolve,reject){
        var script=document.createElement('script'),done=false;
        function finish(ok){if(done) return;done=true;clearTimeout(timer);ok?resolve():reject(new Error('map'));}
        window.healingPathMapsReady=function(){finish(!!(window.google&&google.maps));};
        window.gm_authFailure=function(){finish(false);if(state){state.map_status='failed';clearMap();el('journey-map-message').textContent='地図を表示できません。外部ナビをご利用ください。';}};
        var url=new URL('https://maps.googleapis.com/maps/api/js');
        url.searchParams.set('key',config.browser_api_key);url.searchParams.set('callback','healingPathMapsReady');
        url.searchParams.set('loading','async');url.searchParams.set('libraries','geometry,marker');url.searchParams.set('v','weekly');
        script.src=url.href;script.async=true;script.onerror=function(){finish(false);};
        var timer=setTimeout(function(){finish(false);},10000);document.head.appendChild(script);
      });
    }
    return mapsPromise;
  }
  async function renderMap(token){
    if(!active(token)) return;
    var maps=state.config.maps||{};
    if(!maps.browser_api_key){state.map_status='unavailable';el('journey-map-message').textContent='地図は現在利用できません。徒歩の概算や外部ナビは引き続き利用できます。';return;}
    state.map_status='loading';el('journey-map-message').textContent='地図を読み込んでいます…';
    try{
      await loadMaps(maps);if(!active(token)||!state.route||!state.origin) return;
      var path=google.maps.geometry.encoding.decodePath(state.route.encoded_polyline);
      if(path.length<2||!path.every(function(p){return Number.isFinite(p.lat())&&Number.isFinite(p.lng())&&Math.abs(p.lat())<=90&&Math.abs(p.lng())<=180;})) throw new Error('geometry');
      var arrival=state.destination.arrival;
      el('journey-map-wrap').hidden=false;
      map=new google.maps.Map(el('journey-map'),{center:{lat:arrival.latitude,lng:arrival.longitude},zoom:14,mapId:maps.map_id||'DEMO_MAP_ID',disableDefaultUI:true,clickableIcons:false});
      markers=[new google.maps.marker.AdvancedMarkerElement({map:map,position:{lat:arrival.latitude,lng:arrival.longitude},title:displayLabel(arrival.label)}),
        new google.maps.marker.AdvancedMarkerElement({map:map,position:{lat:state.origin.latitude,lng:state.origin.longitude},title:displayLabel('今回の現在地')})];
      line=new google.maps.Polyline({map:map,path:path,strokeColor:'#1a7a4a',strokeWeight:4});
      var bounds=new google.maps.LatLngBounds();path.forEach(function(p){bounds.extend(p);});map.fitBounds(bounds,32);
      state.map_status='ready';el('journey-map-message').textContent='';
    }catch(error){
      if(!active(token)) return;
      clearMap();state.map_status='failed';el('journey-map-message').textContent='地図を表示できません。徒歩の概算や外部ナビは引き続き利用できます。';
    }
  }
  function initialize(value){
    options=value;window.HealingPathMaps?.onFailure(()=>{clearMap();el('journey-map-message').textContent=window.HealingPathI18n.t('integration.map_failed');});
    window.addEventListener('healingpath:locationdenied',()=>{permissionDenied=true;el('journey-locate').disabled=true;});
    window.addEventListener('healingpath:localechange',localizeMarkers);
    window.addEventListener('healingpath:localechange',()=>{if(state&&options.getSelection()){
      el('journey-source').textContent=window.HealingPathOrigin.travelSummary(options.getSelection());
      localizeAccess();
    }});
    document.querySelectorAll('[data-readiness]').forEach(function(b){b.addEventListener('click',function(){activityChoice(b.dataset.readiness);});});
    el('activity-arrived').addEventListener('change',function(){activityChoice();});
    el('activity-duration').addEventListener('change',function(){activityChoice();});
    el('activity-stop').addEventListener('click',function(){activityChoice('stop');});
    el('activity-back').addEventListener('click',function(){el('journey-travel').open=true;el('journey-travel').scrollIntoView({block:'start'});});
    el('journey-locate').addEventListener('click',locate);
    el('journey-mode').addEventListener('change',function(event){window.HealingPathDirections.setMode(event.target.value);enter(event.target.value);});
    el('journey-show-reference').addEventListener('click',function(){el('journey-reference').hidden=false;});
    window.addEventListener('pagehide',reset);
    window.addEventListener('storage',function(event){if(['healingPathProfile','healingPathAccount'].includes(event.key)){if(state) enter();}});
  }
  // Read-only projection for optional engagement UI. No origin or geometry.
  function engagementContext(){
    if(!state||!state.destination||!state.activity)return null;
    var metadata=activityMetadata&&activityMetadata.find(function(d){return d.spot_id===state.selected_spot_id;});
    return {spot_id:state.selected_spot_id,loading:state.route_status==='loading',input:{
      confirmed:state.activity.confirmed,readiness:state.activity.readiness,duration:state.activity.duration,
      supported:metadata?metadata.supported.map(function(v){return {capability:v.capability,area:v.area};}):[],
      effective_state:{...((state.effective_snapshot||{}).effective_state||{})},
      route_status:state.destination.runtime_route_status,
      route:state.route?{duration_seconds:state.route.duration_seconds,practicality:{status:state.route.practicality.status}}:null,
      additional_access:!state.destination.arrival||state.destination.arrival.access_stage_type!=='experience_area'}};
  }
  async function restore(row){
    await enter();if(!state||!row)return;
    suppressRecording=true;
    try{el('activity-duration').value=String(row.requested_duration_min||window.HealingPathSite.duration()||5);el('activity-arrived').checked=row.arrival_confirmed===true;
      if(row.readiness_mode){activityChoice(row.readiness_mode);const i=state.activity.result?.suggestions?.findIndex(x=>x.activity_family===row.activity_family);if(i>0)showActivity(i);}
      if(row.ended_at){document.querySelectorAll('#activity-panel [data-readiness],#activity-panel input,#activity-panel select,#activity-stop,#activity-alternatives button').forEach(e=>e.disabled=true);}
    }finally{suppressRecording=false;}
  }
  return {restore:restore,initialize:initialize,enter:enter,reset:reset,engagementContext:engagementContext};
})();
