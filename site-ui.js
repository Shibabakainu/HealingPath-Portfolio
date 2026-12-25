/* Shared presentation/navigation. No scoring, provider work or persistent cache. */
(function(root){
 'use strict';
 const doc=root.document,app=!!doc.querySelector('.healingpath-app');
 const t=(key,params)=>root.HealingPathI18n.t('product.'+key,params);
 const bindings=new Set();let menu,nav,historyVersion=0,historyRows=[],activeNav='discover',nextStepDuration=5;
 function text(node,get){node.setAttribute('data-i18n-ignore','');bindings.add([node,get]);node.textContent=get();return node;}
 function add(parent,tag,cls,get){const e=doc.createElement(tag);e.className=cls||'';parent.appendChild(e);if(get)text(e,get);return e;}
 function closeMenu(focus=false){menu.setAttribute('aria-expanded','false');if(focus)menu.focus();}
 function activate(name){
  closeMenu();if(!app)return;
  activeNav=name;refreshAuth();
  if(name==='discover'){root.goTo(0);doc.getElementById('origin-inputs').scrollIntoView({block:'center'});return;}
  if(root.HealingPathAuth.demo())return;
  if(name==='history'){openHistory();return;}
  root.goTo(0);
  const target=doc.getElementById(name==='preferences'?'profile-editor':'account-controls');
  target.open=true;target.scrollIntoView({block:'start'});target.querySelector('summary').focus();
 }
 function navigation(){
  let header=doc.querySelector('.home-header');
  if(!header){header=doc.createElement('header');header.className='home-header';doc.body.prepend(header);}
  header.classList.add('site-header');
  let brand=header.querySelector('.home-brand');
  if(!brand){brand=add(header,'a','home-brand entry-home-link');brand.href='index.html';brand.setAttribute('aria-label','HealingPath');brand.innerHTML='<svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><path d="M16 3 4 23h9v6h6v-6h9L16 3Z" fill="currentColor"/><path d="m16 12 5 8H11l5-8Z" fill="#f7f5ee"/></svg><span>HealingPath</span>';}
  else{brand.querySelector('span')?.remove();brand.insertAdjacentHTML('afterbegin','<svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><path d="M16 3 4 23h9v6h6v-6h9L16 3Z" fill="currentColor"/><path d="m16 12 5 8H11l5-8Z" fill="#f7f5ee"/></svg>');}
  nav=header.querySelector('nav')||add(header,'nav');nav.id='site-navigation';nav.setAttribute('aria-label',t('navigation'));
  const link=(key,href,registered=false)=>{
   const e=add(nav,app&&['discover','history','preferences','account'].includes(key)?'button':'a','site-nav-link',()=>t('nav.'+key));
   e.dataset.nav=key;if(registered)e.dataset.registeredOnly='';
   if(e.tagName==='A')e.href=href;else{e.type='button';e.addEventListener('click',()=>activate(key));}
   return e;
  };
  // Keep the real sign-in/register anchors and their existing behavior.
  link('home','index.html');link('discover','HealingPath_Prototype.html');
  if(app){link('history','',true);link('preferences','',true);link('account','',true);}
  if(!app&&!header.querySelector('a[href="login.html"]'))link('signin','login.html');
  if(!app&&!header.querySelector('a[href="register.html"]'))link('join','register.html');
  menu=add(header,'button','site-menu-toggle',()=>t('menu'));menu.id='site-menu-toggle';menu.type='button';menu.setAttribute('aria-expanded','false');menu.setAttribute('aria-controls',nav.id);
  menu.addEventListener('click',()=>menu.setAttribute('aria-expanded',String(menu.getAttribute('aria-expanded')!=='true')));
  const controls=add(header,'div','site-utilities'),locale=doc.querySelector('.locale-control');if(locale)controls.appendChild(locale);
  const logout=doc.querySelector('.logout-btn');if(logout)controls.appendChild(logout);
  if(app){const exit=add(nav,'button','mobile-signout',()=>t(root.HealingPathAuth.demo()?'nav.exit_demo':'nav.signout'));exit.type='button';exit.addEventListener('click',()=>root.logout());}
  const order=e=>e.dataset.nav==='home'?0:e.dataset.nav==='discover'?1:e.dataset.nav==='history'?2:e.dataset.nav==='preferences'?3:e.dataset.nav==='account'?4:e.getAttribute('href')==='login.html'?5:6;
  nav.append(...[...nav.children].sort((a,b)=>order(a)-order(b)));
  header.append(nav,menu,controls);header.addEventListener('keydown',e=>{if(e.key==='Escape'){closeMenu(true);e.stopPropagation();}});
  nav.addEventListener('click',e=>{if(e.target.closest('a'))closeMenu();});
  const path=location.pathname;nav.querySelectorAll('a').forEach(a=>{if(new URL(a.href).pathname===path)a.setAttribute('aria-current','page');});
  if(!doc.querySelector('.home-skip')){const skip=doc.createElement('a');skip.className='home-skip';text(skip,()=>t('skip'));const main=doc.querySelector('main');if(main){main.id=main.id||'site-main';skip.href='#'+main.id;doc.body.prepend(skip);}}
  let footer=doc.querySelector('.home-footer');if(!footer){footer=add(doc.body,'footer','site-footer');add(footer,'a','',()=>t('nav.home')).href='index.html';}
  footer.classList.add('site-footer');add(footer,'p','research-disclosure',()=>t('disclosure'));
  if(app)footer.appendChild(doc.getElementById('supported-region'));
 }
 function organize(){
  if(!app)return;
  const first=doc.querySelector('.screen'),heading=add(first,'header','discovery-heading');
  add(heading,'p','section-eyebrow',()=>t('discover.eyebrow'));add(heading,'h1','',()=>t('discover.title'));add(heading,'p','',()=>t('discover.lead'));first.prepend(heading);
  // Existing controls are moved, never recreated: values/listeners stay intact.
  const layout=add(first,'div','discovery-layout'),state=add(layout,'section','state-panel');
  add(state,'h2','',()=>t('state.title'));add(state,'p','section-intro',()=>t('state.lead'));
  for(const id of ['stress-slider','fatigue-slider','social-slider']){const input=doc.getElementById(id),group=input.parentElement;group.classList.add('state-control');state.appendChild(group);input.setAttribute('aria-label',t('state.'+id));}
  const textPanel=add(state,'section','natural-language-input');state.insertBefore(textPanel,doc.getElementById('stress-slider').parentElement);
  const textarea=doc.getElementById('emotion-text'),label=doc.querySelector('label[for="emotion-text"]'),disclosure=doc.getElementById('text-disclosure'),evaluation=disclosure.nextElementSibling;
  for(const node of [label,textarea,disclosure,evaluation])textPanel.appendChild(node);const help=add(textPanel,'p','score-note',()=>root.HealingPathI18n.t('integration.text_help'));textPanel.insertBefore(help,disclosure);
  const side=add(layout,'aside','departure-panel');side.appendChild(doc.getElementById('origin-inputs'));
  const prefs=add(side,'div','preference-preview');add(prefs,'h3','',()=>t('preferences.title'));add(prefs,'p','score-note',()=>t('preferences.lead'));
  const preview=add(prefs,'p','');preview.id='profile-preview';
  const edit=add(prefs,'button','text-button',()=>t('preferences.edit'));edit.type='button';edit.id='profile-preview-edit';edit.addEventListener('click',()=>activate('preferences'));
  const submit=add(side,'div','discover-submit');submit.appendChild(doc.getElementById('recommendation-error'));submit.appendChild(doc.getElementById('recommendation-button'));
  const busy=add(submit,'p','score-note',()=>t('loading'));busy.id='discovery-loading';busy.hidden=true;busy.setAttribute('role','status');
  first.appendChild(doc.getElementById('mechanism-overview'));
  const hub=add(doc.querySelector('.app-shell'),'section','preferences-hub');hub.id='preferences-hub';hub.append(doc.getElementById('profile-editor'),doc.getElementById('engagement-settings'));
  const account=doc.getElementById('account-controls');hub.appendChild(account);hub.appendChild(doc.getElementById('account-error'));
  const participant=doc.getElementById('participant-label');participant.closest('.app-context')?.setAttribute('aria-live','polite');
  const dialog=add(doc.body,'dialog','history-dialog');dialog.id='history-dialog';dialog.setAttribute('aria-labelledby','history-title');
  const top=add(dialog,'div','dialog-top');const title=add(top,'h2','',()=>t('nav.history'));title.id='history-title';
  const close=add(top,'button','text-button',()=>t('close'));close.type='button';close.addEventListener('click',()=>dialog.close());
  add(dialog,'p','score-note',()=>t('history.boundary'));const status=add(dialog,'p','');status.id='history-status';status.setAttribute('role','status');
  const list=add(dialog,'div','history-list');list.id='history-list';
  dialog.addEventListener('close',()=>{historyVersion++;historyRows=[];list.replaceChildren();for(const entry of bindings)if(!entry[0].isConnected)bindings.delete(entry);activeNav='discover';refreshAuth();root.HealingPathNavigation?.capture();});
  const button=doc.getElementById('recommendation-button');new MutationObserver(()=>{busy.hidden=button.getAttribute('aria-busy')!=='true';}).observe(button,{attributes:true,attributeFilter:['aria-busy']});
  new MutationObserver(refreshAuth).observe(doc.querySelector('.app-shell'),{attributes:true,attributeFilter:['hidden']});refreshAuth();
 }
 function progress(){
  if(!app)return;
  const list=doc.createElement('ol');list.id='experience-steps';list.className='experience-steps';list.setAttribute('data-i18n-ignore','');list.setAttribute('aria-label',root.HealingPathI18n.t('journey.steps'));
  doc.querySelector('.screen-wrap').before(list);
  for(const name of ['input','results','details','access','reflection'])add(list,'li','',()=>root.HealingPathI18n.t('journey.step.'+name));
  const update=()=>{
   list.setAttribute('aria-label',root.HealingPathI18n.t('journey.steps'));
   [...list.children].forEach((node,i)=>{if(i===root.cur)node.setAttribute('aria-current','step');else node.removeAttribute('aria-current');});
   const guest=root.HealingPathAuth.demo(),discovery=root.recommendationContext?.contract==='origin-recommendations-v1';
   doc.querySelectorAll('.experience-capability').forEach(node=>node.textContent=root.HealingPathI18n.t(guest?'flow.guest_note':discovery?'journey.saved_discovery':'journey.saved_reference'));
  };
  root.addEventListener('healingpath:screenchange',update);root.addEventListener('healingpath:localechange',update);
 }
 function refreshAuth(){
  if(!app)return;const ready=!!root.authReady,registered=ready&&!root.HealingPathAuth.demo();
  for(const id of ['stress-slider','fatigue-slider','social-slider'])doc.getElementById(id).setAttribute('aria-label',t('state.'+id));
  nav.querySelectorAll('[data-registered-only]').forEach(e=>e.hidden=!registered);
  doc.querySelectorAll('[data-account-feedback]').forEach(e=>e.hidden=!registered);
  doc.getElementById('preferences-hub').hidden=!registered||root.cur!==0;
  doc.querySelectorAll('.logout-btn,.mobile-signout').forEach(e=>e.hidden=!registered);
  let signin=doc.getElementById('guest-signin');if(!signin){signin=add(nav,'a','site-nav-link',()=>t('nav.signin'));signin.id='guest-signin';signin.href='login.html';}signin.hidden=registered;
  const label=doc.getElementById('participant-label');if(!registered)text(label,()=>root.HealingPathI18n.t('flow.guest'));
  else{for(const entry of bindings)if(entry[0]===label)bindings.delete(entry);}
  let mode=doc.getElementById('experience-mode-note');if(!mode){mode=add(doc.querySelector('.app-context'),'p','mode-note',()=>root.HealingPathI18n.t(root.HealingPathAuth.demo()?'flow.guest_note':'flow.account_note'));mode.id='experience-mode-note';}
  mode.textContent=root.HealingPathI18n.t(registered?'flow.account_note':'flow.guest_note');

  doc.getElementById('profile-preview-edit').hidden=!registered;
  let value;try{value=root.getRecommendationSettings();}catch{}
  doc.getElementById('profile-preview').textContent=value?t('preferences.preview',{time:value.max_accept_min,source:t(registered?'preferences.saved':'preferences.demo')}):t('preferences.wait');
  nav.querySelectorAll('[data-nav]').forEach(e=>{if(e.dataset.nav===activeNav)e.setAttribute('aria-current','page');else e.removeAttribute('aria-current');});
 }
 function historyRender(){
  const list=doc.getElementById('history-list');if(!list)return;list.replaceChildren();
  for(const row of historyRows){
   const article=add(list,'article','history-entry'),spot=root.HealingPathI18n.spots[row.selected_spot_id];
   add(article,'p','section-eyebrow',()=>new Intl.DateTimeFormat(root.HealingPathI18n.getLocale(),{dateStyle:'medium'}).format(new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(row.created_at)?row.created_at:row.created_at+'Z')));
   add(article,'h3','',()=>spot?spot[root.HealingPathI18n.getLocale()].name:t('history.no_selection'));
   add(article,'p','score-note',()=>t(row.arrival_confirmed?'history.self_reported':'history.no_arrival'));
   add(article,'p','score-note',()=>t(row.ended_at?'history.ended':'history.open'));
   if(row.selected_spot_id){const check=add(article,'button','text-button',()=>root.HealingPathI18n.t('flow.check_feedback'));check.type='button';
    const result=add(article,'p','score-note');result.setAttribute('role','status');
    check.onclick=async()=>{check.disabled=true;result.textContent=t('history.loading');try{const value=await root.HealingPathAuth.request('/api/experiences/'+row.experience_id+'/feedback');text(result,()=>root.HealingPathI18n.t(value.feedback?'flow.saved':'flow.unsent'));}catch(error){result.textContent=t('history.failed');if(error.status===401)root.experienceError(error);}finally{check.disabled=false;}};}

  }
 }
 async function openHistory(){
  if(!app||!root.authReady||root.HealingPathAuth.demo())return;
  const dialog=doc.getElementById('history-dialog'),token=++historyVersion;dialog.showModal();root.HealingPathNavigation?.capture();doc.getElementById('history-status').textContent=t('history.loading');
  try{const value=await root.HealingPathAuth.request('/api/experiences?limit=20');if(token!==historyVersion)return;
   if(!Array.isArray(value.experiences))throw new Error('history');historyRows=value.experiences;historyRender();doc.getElementById('history-status').textContent=historyRows.length?'':t('history.empty');
  }catch(error){if(token!==historyVersion)return;if(error.status===401){dialog.close();root.experienceError(error);return;}doc.getElementById('history-status').textContent=t('history.failed');}
 }
 function features(parent,vector){
  const chips=add(parent,'ul','nature-features');['green','water','trees','quiet','open'].forEach((key,index)=>{if(vector[index]>=.75)add(chips,'li','',()=>root.HealingPathI18n.t('origin.'+key));});
 }
 function secondaryScores(card){
  const scores=card.querySelector('.score-list'),body=card.querySelector('.explanation-body');if(scores&&body){scores.classList.add('secondary-scores');body.prepend(scores);}
 }
 function clear(){historyVersion++;historyRows=[];const dialog=doc.getElementById('history-dialog');if(dialog?.open)dialog.close();doc.getElementById('history-list')?.replaceChildren();for(const entry of bindings)if(!entry[0].isConnected)bindings.delete(entry);closeMenu();}

 function nextSteps(){
  if(!app)return;
  const localized=(ja,en)=>root.HealingPathI18n.getLocale()==='en'?en:ja;
  const panel=doc.createElement('section');panel.id='next-step-panel';panel.className='next-step-panel';panel.setAttribute('data-i18n-ignore','');doc.querySelector('.detail-secondary').appendChild(panel);
  const dialog=doc.createElement('dialog');dialog.className='activity-preview-dialog';dialog.setAttribute('data-i18n-ignore','');doc.body.appendChild(dialog);
  let minutes=nextStepDuration;
  function render(){
   minutes=nextStepDuration;panel.replaceChildren();
   const guest=root.HealingPathAuth.demo();
   const title=doc.createElement('h2');title.textContent=localized('次の一歩：自然の中でひと休み','Your next step: a nature pause');panel.appendChild(title);
   const fatigue=Number(doc.getElementById('fatigue-slider').value),vector=root.selectedRecommendation?.spot_vector||[];
   const action=fatigue>=7?localized('座れる安全な場所で、木の葉の動きを眺めましょう。','Find a safe seat and watch the leaves move.'):vector[1]>=.7?localized('安全な園路から水面の光や音を観察しましょう。','From a safe path, notice reflections and sounds near the water.'):localized('無理のない園路で、緑の色や木陰をゆっくり観察しましょう。','On an easy path, slowly notice shades of green and patches of shade.');
   const description=doc.createElement('p');description.textContent=action+' '+localized('現地の天候・通行状況を確認し、負担があれば中止してください。','Check local weather and access; stop whenever it feels uncomfortable.');panel.appendChild(description);
   const actions=doc.createElement('div');actions.className='next-step-actions';panel.appendChild(actions);
   for(const n of [5,15,30]){const b=doc.createElement('button');b.type='button';b.textContent=n+localized('分',' min');b.setAttribute('aria-pressed',String(minutes===n));b.onclick=()=>{minutes=n;nextStepDuration=n;render();root.HealingPathNavigation?.capture();};actions.appendChild(b);}
   const preview=doc.createElement('button');preview.type='button';preview.textContent=localized('過ごし方をプレビュー','Preview activity');preview.onclick=()=>{
    dialog.replaceChildren();const h=doc.createElement('h2');h.textContent=minutes+localized('分の自然観察',' minute nature pause');dialog.appendChild(h);
    const p=doc.createElement('p');p.textContent=action+' '+(minutes===5?localized('ひとつの色や音に目を向けます。','Notice one color or sound.'):minutes===15?localized('休憩をはさみ、三つの自然の変化を探します。','Take breaks and notice three changes in nature.'):localized('休憩を多めに取り、無理なく過ごします。','Include generous rest and move only as comfortable.'));dialog.appendChild(p);
    const note=doc.createElement('p');note.textContent=localized('これはプレビューです。到着・活動完了や研究回答として記録されません。','This is a preview, not a recorded arrival, completed activity or research response.');dialog.appendChild(note);
    const close=doc.createElement('button');close.type='button';close.className='primary-btn';close.textContent=localized('プレビューを閉じる','Close preview');close.onclick=()=>dialog.close();dialog.appendChild(close);dialog.showModal();
   };actions.appendChild(preview);
   {const go=doc.createElement('button');go.id='detail-access-cta';go.type='button';go.className='primary-btn';go.textContent=root.HealingPathI18n.t('journey.access_cta');go.onclick=()=>root.goTo(3);actions.appendChild(go);}
   const note=doc.createElement('p');note.textContent=root.HealingPathI18n.t(guest?'flow.guest_note':'flow.account_note');panel.appendChild(note);
   if(guest){const link=doc.createElement('a');link.href='login.html';link.textContent=localized('体験・回答を保存するにはログイン','Sign in to save experiences and feedback');panel.appendChild(link);}
  }
  root.addEventListener("healingpath:screenchange",function(event){const n=event.detail;refreshAuth();if(n===2)render();if(n===4&&root.HealingPathAuth.demo()){
   let gate=doc.getElementById('guest-feedback-access');if(!gate){gate=doc.createElement('div');gate.id='guest-feedback-access';gate.setAttribute('data-i18n-ignore','');doc.getElementById('feedback-card').appendChild(gate);}gate.replaceChildren();const prompt=doc.createElement('p');prompt.textContent=root.HealingPathI18n.t('flow.reflect_preview');gate.appendChild(prompt);const a=doc.createElement('a');a.href='login.html';a.textContent=localized('ログインして新しい体験と回答を保存','Sign in to save a new experience and feedback');gate.appendChild(a);
  }});
  const history=doc.createElement('button');history.id='feedback-history';history.type='button';history.className='text-button';text(history,()=>t('nav.history'));history.onclick=openHistory;doc.getElementById('feedback-card').appendChild(history);
  root.addEventListener('healingpath:screenchange',()=>{history.hidden=root.HealingPathAuth.demo();});
  root.addEventListener('healingpath:localechange',()=>{render();if(root.cur===4)root.dispatchEvent(new CustomEvent('healingpath:screenchange',{detail:4}));});
 }
 navigation();organize();progress();nextSteps();
 root.addEventListener('healingpath:localechange',()=>{
  nav.setAttribute('aria-label',t('navigation'));for(const entry of bindings){if(!entry[0].isConnected)bindings.delete(entry);else entry[0].textContent=entry[1]();}
  refreshAuth();if(doc.getElementById('history-dialog')?.open)historyRender();
 });
 root.HealingPathSite={refreshAuth,openHistory,features,secondaryScores,clear,duration:()=>nextStepDuration,setDuration:n=>{if([5,15,30].includes(n))nextStepDuration=n;}};
})(window);
