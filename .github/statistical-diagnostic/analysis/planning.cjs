"use strict";
const config=require("./config.cjs"), stats=require("./statistics.cjs"), {randomStream}=require("./schedule.cjs");
function planning() {
  const rows=[];
  for(const sd of [config.planningLogSd,1])for(const n of [128,120,112,104,96]){
    const se=sd/Math.sqrt(n),critical=stats.tQuantile(1-config.alpha/(2*config.familySize),n-config.shards);
    const z=Math.log(config.practicalRatio)/se-critical;
    rows.push({n,log_sd:sd,critical,se,ratio_half_width:Math.exp(critical*se),
      approximate_per_contrast_power_detect_ratio_1_3:stats.normalCdf(z),
      approximate_per_contrast_power_equivalence_at_ratio_1:Math.max(0,2*stats.normalCdf(z)-1)});
  }
  return {schema:"cli-0170-statistical-planning/v1",approximation:"Normal estimator with fixed planning SD and finite-t critical value; per contrast, not joint family power or guaranteed power",rows};
}
function simulation(repetitions=2500) {
  const random=randomStream("statistical-analysis-validation-v1"), uniform=()=> (random(0x7fffffff)+.5)/0x7fffffff;
  const normal=()=>Math.sqrt(-2*Math.log(uniform()))*Math.cos(2*Math.PI*uniform());
  const results=[];
  for(const distribution of ["normal","two-point"]){
    let covers=0,detects=0,equivalent=0;
    for(let rep=0;rep<repetitions;rep++){
      const groups=Array.from({length:8},()=>Array.from({length:16},()=>.75*(distribution==="normal"?normal():uniform()<.5?-1:1)));
      const fit=stats.stratifiedInterval(groups,.9875),[lo,hi]=fit.interval,margin=Math.log(1.3);
      covers+=Number(lo<=0&&hi>=0);detects+=Number(lo+margin>0);equivalent+=Number(lo>-margin&&hi<margin);
    }
    results.push({distribution,repetitions,seed:"statistical-analysis-validation-v1",individual_coverage:covers/repetitions,detection_at_ratio_1_3:detects/repetitions,equivalence_at_ratio_1:equivalent/repetitions,
      worst_case_monte_carlo_95_half_width:1.96*Math.sqrt(.25/repetitions)});
  }
  return {schema:"cli-0170-statistical-simulation/v1",synthetic_only:true,measured_product:false,
    purpose:"Numerical implementation check under specified independent models, not validation that hosted observations follow them",results};
}
if(require.main===module)process.stdout.write(JSON.stringify(process.argv.includes("--simulate")?simulation():planning(),null,2)+"\n");
module.exports={planning,simulation};
