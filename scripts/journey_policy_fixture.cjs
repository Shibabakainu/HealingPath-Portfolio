// Component-policy coverage only, NOT canonical recommendation exposure.
// Some destinations can never be Top 6 for a given profile. Keep all 18 Journey/
// activity policy cases without relaxing production eligibility or selection.
// Canonical end-to-end selection is separately tested by experience/eligibility UI.
const {execFileSync}=require('node:child_process'),path=require('node:path');
const source=`import json,sys
from healingpath.models import CurrentState,Preferences
from healingpath.sample_spots import SAMPLE_SPOTS
from healingpath.recommendation import rank_spots
p=json.loads(sys.argv[1]);samples={s.spot.spot_id:s for s in SAMPLE_SPOTS}
rows=[]
for r in rank_spots(CurrentState(**p['state']),Preferences(**p['profile']),[s.spot for s in SAMPLE_SPOTS],p['max_accept_min']):
 s=samples[r.spot_id]
 rows.append(dict(**r.__dict__,description=s.description,area=s.area,travel_time_min=s.spot.distance_min,difficulty=s.spot.difficulty))
print(json.dumps(rows))`;
async function selectPolicyFixture(browser,id){
 if(!await browser.evaluate('currentRecommendations.some(r=>r.spot_id==='+JSON.stringify(id)+')')){
  if(!await browser.evaluate('HealingPathAuth.demo()'))throw new Error('Policy fixture is demo/component-only');
  const input=await browser.evaluate('({state:currentAnalysis.effective_state,profile:currentAnalysis.effective_profile,max_accept_min:recommendationContext.max_accept_min})');
  const rows=JSON.parse(execFileSync(path.resolve('.venv/Scripts/python.exe'),['-B','-c',source,JSON.stringify(input)],{encoding:'utf8',windowsHide:true}));
  const row=rows.find(r=>r.spot_id===id);if(!row)throw new Error('Unknown policy fixture');
  await browser.evaluate('currentRecommendations.push('+JSON.stringify(row)+')');
 }
 await browser.evaluate('selectRecommendation({spot_id:'+JSON.stringify(id)+'})');
}
module.exports={selectPolicyFixture};
