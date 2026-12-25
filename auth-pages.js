(function(){
  const auth=HealingPathAuth,login=document.getElementById('loginForm'),registration=document.getElementById('registerForm');
  const error=document.getElementById(login?'loginError':'registerError');
  if(location.hash==='#expired')error.textContent='セッションを確認できませんでした。もう一度ログインしてください。';
  (login||registration).addEventListener('focusin',()=>{auth.bootstrap().catch(()=>{error.textContent='サーバーに接続できません。接続を確認して再度お試しください。';});},{once:true});
  document.getElementById('demo-entry')?.addEventListener('click',()=>{auth.setDemo(true);location.assign('HealingPath_Prototype.html');});
  (login||registration).addEventListener('submit',async function(event){
    event.preventDefault();error.textContent='';const form=event.currentTarget,button=form.querySelector('button[type="submit"]');
    if(!form.checkValidity()){error.textContent='必須項目と入力内容を確認してください。パスワードは10〜128文字です。';return;}
    if(registration&&form.elements.password.value!==form.elements.passwordConfirmation.value){error.textContent='確認用パスワードが一致しません。';return;}
    button.disabled=true;
    try{
      let body;
      if(login)body={participant_username:form.elements.participant_username.value.trim(),password:form.elements.password.value};
      else body={participant_username:form.elements.participant_username.value.trim(),password:form.elements.password.value,consent_version:'study-consent-v1',initial_profile:{
        green_pref:auth.preference(form.elements.green_pref.value),water_pref:auth.preference(form.elements.water_pref.value),open_pref:auth.preference(form.elements.open_pref.value),
        max_accept_min:Number(form.elements.travel_time.value),transport_mode:form.elements.transport_mode.value}};
      const result=await auth.write(login?'/api/auth/login':'/api/auth/register',body);body=null;auth.setDemo(false);
      if(login){location.replace('HealingPath_Prototype.html');return;}
      form.hidden=true;document.getElementById('registration-success').hidden=false;
      document.getElementById('participant-created').textContent=result.participant_username;
    }catch(e){error.textContent=e.status===403?'確認情報の有効期限が切れた可能性があります。もう一度送信してください。':e.status===409?'このユーザー名は使用されています。別の名前を選んでください。':e.status===401?'ログインIDまたはパスワードを確認してください。':e.status===422?'入力内容を確認してください。':'サーバーに接続できません。接続を確認して再度お試しください。';}
    finally{form.elements.password.value='';if(registration){form.elements.passwordConfirmation.value='';}button.disabled=false;}
  });
  if(registration){
    document.getElementById('id-acknowledged').addEventListener('change',e=>{document.getElementById('registration-continue').disabled=!e.target.checked;});
    document.getElementById('registration-continue').addEventListener('click',()=>location.replace('HealingPath_Prototype.html'));
  }
})();
