/* Canonical participant display in RAM only. No learning calculations here. */
window.HealingPathPersonalization=(function(){
 let state=null,busy=false,version=0,confirmation=null,dirty=false;
 const el=id=>document.getElementById(id);
 function clear(){version++;state=null;busy=false;confirmation=null;dirty=false;el('personalization-values').replaceChildren();el('personalization-confirm').hidden=true;el('personalization-status').textContent='';buttons();}
 function buttons(){for(const action of ['enable','disable','reset'])el('personalization-'+action).disabled=busy||!state||(action==='enable'?state.enabled:action==='disable'?!state.enabled:false);el('personalization-refresh').disabled=busy;el('personalization-apply').disabled=busy;}
 function validate(value){
  if(!value||typeof value.enabled!=='boolean'||!Number.isInteger(value.revision)||value.revision<1)throw new Error('personalization');
  for(const group of ['base','adjustments','personalized'])for(const key of ['green_pref','water_pref','open_pref']){
   const n=value[group]?.[key];if(typeof n!=='number'||!Number.isFinite(n)||(group==='adjustments'?(n<-.2||n>.2):(n<0||n>1)))throw new Error('personalization');
  }return value;
 }
 function render(){
  el('personalization-values').replaceChildren();
  for(const [key,label]of [['green_pref','緑'],['water_pref','水辺'],['open_pref','開放感']]){
   const p=document.createElement('p');p.textContent=label+'：登録した好み '+state.base[key].toFixed(3)+' ／ フィードバックによる補正 '+(state.adjustments[key]>=0?'+':'')+state.adjustments[key].toFixed(3)+' ／ おすすめに使う好み '+state.personalized[key].toFixed(3);el('personalization-values').appendChild(p);
  }
  el('personalization-status').textContent=state.enabled?'有効です。次に新しく作るおすすめに補正を使います。':'無効です。登録した好みをそのまま使います。';buttons();
 }
 function failure(error){state=null;el('personalization-values').replaceChildren();cancel();buttons();el('personalization-status').textContent='設定を確認できません。接続や確認情報を確かめ、再読込してください。';if(error.status===401){clear();experienceError(error);}}
 async function refresh(){
  if(HealingPathAuth.demo())return;if(busy){dirty=true;return;}
  const token=++version;busy=true;buttons();
  try{const value=validate(await HealingPathAuth.request('/api/personalization'));if(token!==version)return;state=value;render();}
  catch(error){if(token===version)failure(error);}finally{if(token===version){busy=false;buttons();if(dirty){dirty=false;refresh();}}}
 }
 function ask(action){
  if(busy||!state||HealingPathAuth.demo())return;
  confirmation=action;el('personalization-confirm').hidden=false;
  el('personalization-confirm-text').textContent=action==='enable'?'有効にしますか？対象となる今後の体験の回答だけを使います。':action==='disable'?'無効にして現在の補正を消しますか？登録した好み、過去の回答・記録は残ります。':'現在の補正をリセットしますか？登録した好み、過去の回答・おすすめは変わりません。';
  el('personalization-apply').focus();
 }
 function cancel(){confirmation=null;el('personalization-confirm').hidden=true;}
 async function apply(){
  if(busy||!state||!confirmation||HealingPathAuth.demo())return;
  const action=confirmation,revision=state.revision,token=++version;busy=true;buttons();
  try{const value=validate(await HealingPathAuth.write('/api/personalization/'+action,{expected_revision:revision}));if(token!==version)return;state=value;cancel();render();}
  catch(error){
   if(token!==version)return;cancel();
   if(error.status===409){state=null;try{const value=validate(await HealingPathAuth.request('/api/personalization'));if(token!==version)return;state=value;render();el('personalization-status').textContent='別の操作で設定が変わりました。最新の内容を表示しています。必要であればもう一度操作してください。';}catch(next){if(token===version)failure(next);}}
   else failure(error);
  }finally{if(token===version){busy=false;buttons();if(dirty){dirty=false;refresh();}}}
 }
 return {refresh,ask,apply,cancel,clear,get:()=>state};
})();
