/* Local deterministic design heuristics. No storage, network or clinical inference. */
(function(root){
  'use strict';
  const templates={
    water_observation:['水辺を眺める','よければ、水の様子に目を向けて短く過ごすこともできます。'],
    greenery_observation:['周囲の緑を眺める','よければ、周囲の緑の色や形に目を向けてみることもできます。'],
    tree_observation:['木々の形や葉を見る','無理のない範囲で、木々の形や葉の様子を眺めることもできます。'],
    wide_view_observation:['景色を眺める','通行を妨げない場所で、よければ景色を眺めて過ごすこともできます。'],
    independent_pause:['自分のペースでひと休み','よければ、周りの状況を確認して自分のペースで短く休むこともできます。'],
    short_low_effort_walk:['短く歩く','現地の案内を確認し、無理のない範囲で短く歩くこともできます。引き返しても構いません。'],
    seated_rest:['座れる場所があればひと休み','その場に利用できる席があれば、よければ短く休むこともできます。席の空きは保証されません。']
  };
  const reasons={rest_choice:'「少し休みたい」という選択を優先しています。',short_choice:'「短く体験したい」という選択を優先しています。',
    high_fatigue:'入力時の疲れ具合をもとに、歩行より休息や観察を優先しています。',high_stress:'入力時のストレス値をもとに、単純な観察を優先しています。',
    high_burden:'移動時間の設定超過を考慮し、休息や観察を優先しています。',unknown_burden:'移動の負担は分からないため、歩行より観察や休息を優先しています。',
    remaining_access:'移動先と体験する場所は異なる場合があります。',regular:'入力内容と確認済みのスポット情報をもとに表示しています。'};
  function burden(input){
    if(input.route_status!=='INTERNAL_ROUTE_READY'||!input.route||!Number.isFinite(input.route.duration_seconds))return 'UNKNOWN';
    const p=input.route.practicality&&input.route.practicality.status;
    if(p==='exceeds_tolerance')return 'HIGH';
    if(p!=='within_tolerance')return 'UNKNOWN';
    return input.additional_access?'MODERATE':'LOW';
  }
  function select(input){
    const b=burden(input),mode=input.readiness;
    if(!['rest','short','continue','stop'].includes(mode)||![5,15,30].includes(input.duration))throw new Error('Invalid activity choice');
    const result={journey_burden:b,readiness_mode:mode,status:'awaiting_arrival',suggestions:[]};
    if(mode==='stop'){result.status='stopped';return result;}
    if(input.confirmed!==true)return result;
    const state=input.effective_state||{},codes=[];
    if(mode==='rest')codes.push('rest_choice');
    if(mode==='short')codes.push('short_choice');
    if(Number.isFinite(state.cognitive_fatigue)&&state.cognitive_fatigue>=7)codes.push('high_fatigue');
    if(Number.isFinite(state.stress_level)&&state.stress_level>=7)codes.push('high_stress');
    if(b==='HIGH')codes.push('high_burden');
    if(b==='UNKNOWN')codes.push('unknown_burden');
    if(input.additional_access)codes.push('remaining_access');
    let order=['greenery_observation','water_observation','tree_observation','wide_view_observation','independent_pause','seated_rest','short_low_effort_walk'];
    if(mode==='rest'||codes.includes('high_fatigue')||b==='HIGH')order=['seated_rest','independent_pause','greenery_observation','water_observation','tree_observation','wide_view_observation'];
    else if(mode==='short'||codes.includes('high_stress')||b==='UNKNOWN')order=order.filter(k=>k!=='short_low_effort_walk');
    if(!codes.length)codes.push('regular');
    const supported=new Map((Array.isArray(input.supported)?input.supported:[]).filter(v=>v&&templates[v.capability]&&typeof v.area==='string'&&v.area.trim()).map(v=>[v.capability,v.area]));
    result.suggestions=order.filter(k=>supported.has(k)).slice(0,3).map(k=>({
      activity_id:k,activity_family:k,title_ja:templates[k][0],short_instruction_ja:templates[k][1],
      duration_minutes:mode==='short'?Math.min(5,input.duration):input.duration,
      reason_codes:codes.slice(),capability_used:k,area:supported.get(k),journey_burden:b,readiness_mode:mode,
      limitations:['記載の場所までの移動や現地の利用状況は別途確認してください。','いつでも短く切り上げられます。']
    }));
    result.status=result.suggestions.length?'ready':'no_capability';return result;
  }
  const api={select,burden,explain:codes=>codes.map(k=>reasons[k]).filter(Boolean).join(' ')};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.HealingPathActivity=api;
})(typeof window!=='undefined'?window:globalThis);
