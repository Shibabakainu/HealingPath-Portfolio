/* Presentation only: no scoring formulas, profile reads, storage or provider calls. */
(function(root){
  const labels=['緑の多さ','水辺','木々の多さ','静けさ','開放感'];
  function add(parent,tag,text,className){
    const e=document.createElement(tag);if(text!==undefined)e.textContent=text;
    if(className)e.className=className;parent.appendChild(e);return e;
  }
  const number=n=>n.toFixed(4).replace(/0+$/,'').replace(/\.$/,'');
  function render(parent,spotId,data,intro){
    const panel=add(parent,'details',undefined,'recommendation-explanation explanation-panel');
    add(panel,'summary','おすすめ理由');
    const body=add(panel,'div',undefined,'explanation-body');
    if(intro)add(body,'p',intro);
    const spot=data?.spots.find(s=>s.spot_id===spotId);
    if(!spot){add(body,'p','この推薦の計算情報を表示できません。新しくおすすめを取得してください。');return;}
    add(body,'h3','今回重視された環境と、場所の環境特徴');
    add(body,'p','入力から計算した必要度と、研究者による環境注釈を比較しています（0〜1）。注釈は実測値ではありません。');
    labels.forEach((label,i)=>{
      const row=add(body,'div',undefined,'explanation-dimension');
      add(row,'h4',label);
      [['今回の必要度',data.need_vector[i]],['場所の特徴',spot.spot_vector[i]]].forEach(([name,value])=>{
        const line=add(row,'div',undefined,'explanation-bar');
        add(line,'span',name);const meter=add(line,'meter');meter.min=0;meter.max=1;meter.value=value;
        meter.setAttribute('aria-label',label+'・'+name);add(line,'span',value.toFixed(2));
      });
    });
    add(body,'h3','環境との一致度 × 推薦時の移動条件');
    add(body,'p','一致度は、必要度と環境注釈の5次元ベクトルの向きの近さ（コサイン類似度）です。各棒の単純な平均ではありません。');
    const score=add(body,'p',undefined,'explanation-score');
    score.textContent='一致度 '+spot.match_score.toFixed(3)+' × 適合度 '+spot.feasibility.toFixed(3)+' = 推薦スコア '+spot.final_score.toFixed(3);
    add(body,'p','表示は丸めています。健康への効果や確率を表す数値ではありません。');
    add(body,'p','移動時間の目安 '+number(data.max_accept_min)+'分 ／ 三宮からの基準移動時間 '+number(spot.reference_travel_min)+'分 ／ 研究用の難易度 '+spot.difficulty+'/10');
    add(body,'p','移動時間係数 '+spot.distance_factor.toFixed(3)+' × 難易度・今回の疲労による係数 '+spot.difficulty_penalty.toFixed(3)+' = 適合度 '+spot.feasibility.toFixed(3));
    add(body,'p','移動時間の目安は厳密な上限ではなく、目安を超える候補も表示されます。移動時間係数は目安の1.5倍で0になります。難易度による係数には今回の計算に使った疲労入力を反映します。');
    add(body,'p','推薦時の移動条件は、研究用に設定した基準移動時間を用いています。現在地からの実際の経路時間は Journey 画面で別に確認します。','explanation-travel');
    const p=data.personalization;
    if(p&&Object.values(p.adjustment).some(v=>v!==0)){
      const section=add(body,'section',undefined,'explanation-personalization');
      add(section,'h3','今回おすすめに使った好み');
      [['green_pref','緑'],['water_pref','水辺'],['open_pref','開放感']].forEach(([key,label])=>{
        if(p.adjustment[key]===0)return;
        add(section,'p',label+'：登録 '+number(p.base[key])+' + フィードバック補正 '+number(p.adjustment[key])+' → 今回の基準値 '+number(p.personalized[key]));
      });
      add(section,'p','0〜1の範囲に制限した基準値です。登録値は変更されません。文章による今回限りの補正は、この後に別に適用されます。');
    }
    const text={applied:'自由記述は補助的に解析され、今回の入力値に限定的な補正が適用されました。',
      no_change:'自由記述による追加の補正はありません。',fallback:'自由記述の解析を利用できなかったため、文章による補正はありません。',not_requested:'今回は自由記述による補正はありません。'};
    add(body,'p',text[data.text.status]+' 場所と順位は、その後の決定的な計算で選びます。LLMが場所を選んでいるわけではありません。','explanation-text');
  }
  root.HealingPathExplanation={render};
})(window);
