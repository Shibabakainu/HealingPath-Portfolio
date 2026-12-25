const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const messages=require('../localization-messages.js'),display=require('../spot-display.js'),i18n=require('../localization.js');
function session(initial){
 const saved=new Map(initial?[['healingPathLocale',initial]]:[]),writes=[];
 const context={window:{HealingPathMessages:messages,HealingPathSpotDisplay:display,sessionStorage:{getItem:k=>saved.get(k),setItem:(k,v)=>{writes.push([k,v]);saved.set(k,v);}}}};
 vm.runInNewContext(fs.readFileSync('localization.js','utf8'),context);return {api:context.window.HealingPathI18n,saved,writes};
}
test('Japanese is default; only valid locale identifier is persisted and reused',()=>{
 const x=session();assert.equal(x.api.getLocale(),'ja');assert.equal(x.writes.length,0);
 assert.equal(x.api.t('auth.login'),'ログイン');x.api.setLocale('en');assert.equal(x.api.t('auth.login'),'Log In');
 assert.equal(x.saved.size,1);assert.equal(x.saved.get('healingPathLocale'),'en');assert.equal(session('en').api.getLocale(),'en');
 x.api.setLocale('ja');assert.equal(x.api.t('auth.login'),'ログイン');assert.equal(session('invalid').api.getLocale(),'ja');
});
test('catalogue has both languages and identical interpolation fields for every key',()=>{
 const sources=new Map();
 for(const [key,[ja,en]]of Object.entries(i18n.catalog)){
  assert(ja&&en,key);const fields=s=>[...s.matchAll(/\{(\w+)\}/g)].map(m=>m[1]).sort();assert.deepEqual(fields(ja),fields(en),key);
  assert(!/[\u3040-\u9fff]/.test(en),key);
  if(sources.has(ja))assert.equal(en,sources.get(ja),'ambiguous source translation: '+key);sources.set(ja,en);
 }
 assert.throws(()=>i18n.t('missing.key'));assert.throws(()=>i18n.t('common.minutes'));
});
test('static/dynamic source inventory and all reviewed display metadata are covered',()=>{
 const result=require('../scripts/audit_localization.cjs').audit();assert.deepEqual(result.missing,[]);assert.equal(result.counts.spots,18);assert(result.counts.static>150&&result.counts.dynamic>200);
});
test('dynamic summaries translate without rounding or changing canonical input',()=>{
 const input=Object.freeze({green_pref:.55123456789,water_pref:.6,open_pref:.65});const before=JSON.stringify(input);
 assert.equal(i18n.translateText('緑：登録した好み 0.55123456789 ／ フィードバックによる補正 +0.0125 ／ おすすめに使う好み 0.56373456789','en'),'Greenery: Your Preferences 0.55123456789 / Feedback Adjustment +0.0125 / Preference Used 0.56373456789');
 assert.equal(JSON.stringify(input),before);
 assert.equal(i18n.translateText('移動時間の目安 60分 ／ 三宮からの基準移動時間 15分 ／ 研究用の難易度 1/10','en'),'Travel-Time Reference 60 min / Sannomiya Reference 15 min / Research Difficulty 1/10');
 assert.equal(i18n.translateText('1e+22分','en'),'1e+22 min');
});
test('untranslated private or machine input is never rewritten by keyed translation',()=>{
 for(const value of ['ok','partial','no_match','insufficient_need','environment-feedback-aggregate-v1','synthetic-experience-123'])assert.equal(i18n.translateText(value,'en'),value);
 assert.equal(i18n.translateText('任意の個人的な入力','ja'),'任意の個人的な入力');
});
test('canonical spot identifiers and Japanese sources remain intact',()=>{
 assert.equal(Object.keys(display.spots).length,18);
 for(const [id,row]of Object.entries(display.spots)){assert(row.ja.name&&row.en.name&&row.en.description);assert.equal(i18n.translateText(row.ja.name,'en'),row.en.name);assert(!('latitude'in row)&&!('greenery'in row));assert(id===id.toLowerCase());}
});
test('composed text adjustments and rationales translate as complete messages',()=>{
 const summary='入力した文章の補助情報から、今回は疲労度を8から9、人との過ごし方を-2から-3、水辺の希望を0.63から0.88に調整して推薦を計算しました。スライダーの表示値と保存済み設定は変更していません。';
 const rationale='現在の状態との環境適合度が高いスポットです。環境との適合度は高いですが、移動時間や難易度により実行可能性が下がっています。今回の水辺ニーズは0.89、このスポットの水辺の研究注釈は0.50です。順位は環境マッチと移動時間・難易度による実行可能性を合わせて算出しています。';
 for(const source of [summary,rationale])assert(!/[\u3040-\u9fff]/.test(i18n.translateText(source,'en')));
 assert.match(i18n.translateText(summary,'en'),/Fatigue from 8 to 9, Social Preference from -2 to -3, Water Preference from 0.63 to 0.88/);
});
