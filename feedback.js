/* Optional feedback draft in RAM. Canonical context/version belong to backend. */
window.HealingPathFeedback=(function(){
 const questions={recommendation_suitability:'おすすめされた場所は、今回の自分の状態に合っていたと感じましたか？',environment_match:'実際の自然環境は、自分の好みに合っていたと感じましたか？',journey_burden_perception:'この場所までの移動は、無理なくできると感じましたか？',activity_usefulness:'表示された過ごし方は、今回の体験に合っていましたか？',overall_satisfaction:'今回の体験全体にどの程度満足しましたか？',choose_similar_again:'今後も似た自然環境を選びたいと思いますか？'};
 const agreement=['まったくそう思わない','あまりそう思わない','どちらともいえない','ややそう思う','とてもそう思う'];
 const satisfaction=['まったく満足していない','あまり満足していない','どちらともいえない','やや満足している','とても満足している'];
 const applicabilityHints={environment_match:'到着の自己申告がある場合に回答できます。',choose_similar_again:'到着の自己申告がある場合に回答できます。',journey_burden_perception:'到着の申告、または記録された経路確認がある場合に回答できます。高いほど無理なく感じたことを表します。',activity_usefulness:'到着の申告と過ごし方の記録がある場合に回答できます。'};
 let version=0,id=null,draft=null,busy=false,locked=false;
 const el=k=>document.getElementById(k);
 function setBusy(value){busy=value;el('feedback-card').setAttribute('aria-busy',String(value));el('feedback-reload').disabled=value;}
 function reset(){el('feedback-process-retry').hidden=true;el('feedback-process-retry').disabled=false;version++;id=null;draft=null;setBusy(false);locked=false;el('feedback-fields').replaceChildren();el('feedback-review').hidden=true;el('feedback-form').hidden=true;el('feedback-status').textContent='';el('feedback-reload').hidden=true;el('feedback-send').disabled=false;el('feedback-edit').disabled=false;}
 function status(s){el('feedback-status').textContent=s;}
 function outcome(processing,existing=false){
  const pending=processing?.status==='pending',reason=processing?.decision?.reason;
  el('feedback-process-retry').hidden=!pending;
  status((existing?'フィードバックは保存済みです。変更できません。':'フィードバックを保存しました。')+(pending?'好みの更新はまだ完了していません。':reason==='APPLIED'?'今後のおすすめに向けて好みの補正を更新しました。上限によって使う値が変わらない場合もあります。':reason==='PERSONALIZATION_DISABLED'?'この体験ではパーソナライズが無効のため、補正は行われませんでした。':'今回は好みの補正は行われませんでした。'));
  HealingPathPersonalization.refresh();window.HealingPathEngagement?.afterFeedback();
 }
 async function retry(){
  if(busy||!locked||!id||HealingPathAuth.demo()||activeExperience.get()?.id!==id)return;
  const token=version,target=id;setBusy(true);el('feedback-process-retry').disabled=true;
  try{const result=await HealingPathAuth.write('/api/experiences/'+target+'/feedback/process',{});if(token===version)outcome(result,true);}
  catch(e){if(token===version){status('フィードバックは保存済みです。好みの更新はまだ完了していません。接続や確認情報を確かめ、再試行してください。');if(e.status===401)experienceError(e);}}
  finally{if(token===version){setBusy(false);el('feedback-process-retry').disabled=false;}}
 }
 function error(e){status(e.status===409?'回答は確定しています。保存状況を再確認してください。':e.status===401?'セッションが切れました。保存を確認できません。再度ログインしてください。':'保存を確認できません。接続を確認し、同じ回答で再度お試しください。');if(e.status===401)experienceError(e);}
 async function enter(){
  const next=HealingPathAuth.demo()?null:activeExperience.get()?.id;if(next&&next===id)return;
  reset();id=next;const token=version;
  if(HealingPathAuth.demo()){status('ゲストの振り返りプレビューです。おすすめ・アクセス・過ごし方を確認できますが、到着・活動・回答・履歴は保存されません。保存するにはログインして新しい体験を始めてください。');return;}
  if(!id){status('記録する体験がありません。スポットを選び直すか、次へ進んでください。');return;}
  el('feedback-reload').hidden=false;
  setBusy(true);status('体験記録とフィードバックの保存状況を確認しています…');
  try{
   await endExperience('reflection');if(token!==version)return;
   const data=await HealingPathAuth.request('/api/experiences/'+id+'/feedback');if(token!==version)return;
   if(!data.selected){status('スポットを選択した体験で回答できます。回答せずに次へ進めます。');id=null;return;}
   for(const[k,label]of Object.entries(questions)){
    const wrap=document.createElement('label');wrap.textContent=label;const select=document.createElement('select');select.name=k;select.id='feedback-'+k;select.disabled=!data.applicability[k];
    const anchors=k==='overall_satisfaction'?satisfaction:agreement;
    const values=k==='choose_similar_again'?[['','回答しない'],['true','はい'],['false','いいえ']]:[['','回答しない'],...anchors.map((text,i)=>[String(i+1),(i+1)+' — '+text])];
    for(const[v,t]of values){const o=document.createElement('option');o.value=v;o.textContent=t;select.appendChild(o);}wrap.appendChild(select);
    el('feedback-fields').appendChild(wrap);
    if(applicabilityHints[k]){const hint=document.createElement('p');hint.id=select.id+'-hint';hint.className='feedback-hint';hint.textContent=(!data.applicability[k]?'今回の記録では対象外（未回答）。':'')+applicabilityHints[k];select.setAttribute('aria-describedby',hint.id);el('feedback-fields').appendChild(hint);}
   }
   el('feedback-form').hidden=false;locked=!!data.feedback;el('feedback-fields').disabled=locked;el('feedback-preview').disabled=locked;
   if(locked)for(const k of Object.keys(questions))el('feedback-form').elements[k].value=data.feedback[k]===null?'':String(data.feedback[k]);
   if(locked)outcome(data.feedback.personalization_processing,true);else status('保存状況を確認しました。体験は記録済みですが、フィードバックはまだ送信されていません。回答は任意です。移動の点数は、高いほど負担が少なく無理なく感じたことを表します。');
  }catch(e){if(token===version){id=null;error(e);}}
  finally{if(token===version)setBusy(false);}
 }
 function review(event){
  event.preventDefault();if(locked||busy||!id||activeExperience.get()?.id!==id)return;
  draft=Object.fromEntries(Object.keys(questions).map(k=>{const s=el('feedback-form').elements[k],v=s.disabled?'':s.value;return[k,v===''?null:k==='choose_similar_again'?v==='true':Number(v)];}));
  if(Object.values(draft).every(v=>v===null)){status('1項目以上を選ぶか、回答せずに次へ進んでください。');return;}
  el('feedback-review-values').replaceChildren();for(const[k,v]of Object.entries(draft)){const p=document.createElement('p');p.textContent=questions[k]+' '+(v===null?'未回答':v===true?'はい':v===false?'いいえ':v+' — '+(k==='overall_satisfaction'?satisfaction:agreement)[v-1]);el('feedback-review-values').appendChild(p);}
  el('feedback-fields').disabled=true;el('feedback-preview').disabled=true;el('feedback-review').hidden=false;status('内容を確認してください。送信後は変更できません。');
  el('feedback-send').focus();
 }
 function edit(){if(busy||locked)return;draft=null;el('feedback-fields').disabled=false;el('feedback-preview').disabled=false;el('feedback-review').hidden=true;el('feedback-form').querySelector('select:not(:disabled)')?.focus();}
 async function save(){
  if(busy||locked||!draft||!id||activeExperience.get()?.id!==id)return;
  const token=version,target=id;setBusy(true);el('feedback-send').disabled=true;el('feedback-edit').disabled=true;status('フィードバックを保存しています…');
  try{const saved=await HealingPathAuth.write('/api/experiences/'+target+'/feedback',draft);if(token!==version)return;locked=true;el('feedback-review').hidden=true;outcome(saved.personalization_processing);if(!el('feedback-card').closest('[hidden]'))el('feedback-status').focus();}
  catch(e){if(token===version)error(e);}finally{if(token===version){setBusy(false);el('feedback-send').disabled=false;el('feedback-edit').disabled=false;}}
 }
 return {enter,reset,review,edit,save,retry,reload:()=>{if(busy)return;id=null;return enter();}};
})();
