// Behavioural tests for the rebuilt VOD Coach workspace (jsdom + live local API).
const { JSDOM, VirtualConsole } = require("jsdom");
const [base, scenario, demo] = process.argv.slice(2);
const checks=[], errors=[];
const check=(name,ok,extra="")=>checks.push({name,ok:!!ok,extra});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function waitFor(fn,ms=25000,what="condition"){const start=Date.now();while(Date.now()-start<ms){try{if(fn())return true}catch{}await sleep(100)}throw Error("timeout waiting for "+what)}
(async()=>{
 const vc=new VirtualConsole();vc.on("jsdomError",e=>errors.push(e.stack||e.message));
 const dom=await JSDOM.fromURL(base,{runScripts:"dangerously",resources:"usable",pretendToBeVisual:true,virtualConsole:vc,beforeParse(w){w.scrollTo=()=>{};w.fetch=(u,o={})=>{const controller=new AbortController();if(o.signal){if(o.signal.aborted)controller.abort();else o.signal.addEventListener("abort",()=>controller.abort(),{once:true})}return fetch(new URL(u,base),{...o,signal:controller.signal})}}});
 const w=dom.window,d=w.document;
 await waitFor(()=>w.tactical&&d.querySelector("#demoPath")&&d.querySelector("#scanBtn"),15000,"new workspace");
 check("modern workspace and primary navigation render",d.querySelectorAll("#nav button").length>=5&&!!d.querySelector("#page-review"));
 const mainStyle=w.getComputedStyle(d.querySelector("main"));
 const layoutStyle=w.getComputedStyle(d.querySelector(".layout"));
 const paneStyle=w.getComputedStyle(d.querySelector("#page-review"));
 check("workspace scrolls internally below the fixed context bar",mainStyle.display==="grid"&&mainStyle.overflow==="hidden"&&layoutStyle.display==="grid"&&paneStyle.overflow==="auto");
 check("active tab fills its grid cell without clipping content",parseFloat(paneStyle.minWidth)===0&&paneStyle.maxWidth==="100%");
 check("Training, AI Coach and Goals have separate routes",
   d.querySelector('[data-page="training"]')?.dataset.page!==d.querySelector('[data-page="coach"]')?.dataset.page&&
   d.querySelector('[data-page="goals"]')?.dataset.page!==d.querySelector('[data-page="coach"]')?.dataset.page);
 check("Weapons & Utility is a single subtab inside the current demo",!!d.querySelector('[data-page="demo"]')&&!!d.querySelector('[data-sub="utility"]')&&!!d.querySelector("#sub-utility"));
 check("2D Replay exposes playback and round clock",!!d.querySelector("#play2d")&&!!d.querySelector("#tickLabel"));
 check("both radar floors belong to the same grid",d.querySelector("#mapUpperPanel")?.parentElement===d.querySelector("#mapFloorPair")&&d.querySelector("#mapLowerPanel")?.parentElement===d.querySelector("#mapFloorPair"));
 check("radar HUD and kill feed belong to replay card",d.querySelector("#mapHud")?.closest(".map-card")===d.querySelector("#mapFloorPair")?.closest(".map-card")&&d.querySelector("#replayKillFeed")?.closest(".map-card")===d.querySelector("#mapFloorPair")?.closest(".map-card"));
 if(scenario.startsWith("transfer-")){
  const done=Number(scenario.split("-")[1]);
  const history=async()=> (await (await w.fetch("/api/analyses")).json()).map(row=>row.match_id).sort().join(",");
  w.confirm=()=>true;
  d.querySelector('[data-page="history"]').click();
  const panel=()=>d.querySelector("#profile-transfer");
  await waitFor(panel,5000,"transfer panel");
  panel().open=true;
  panel().querySelector("input").value=demo;
  const submit=()=>panel().querySelector('[data-bundle="import"]').click();
  submit();
  await waitFor(()=>!panel().querySelector("[data-import-cancel]").hidden &&
    panel().querySelector("output").textContent.includes("отчётов "+done+" ·"),5000,"cancel import");
  check("import progress",panel().querySelector("output").textContent.includes("прочитано"));
  const duplicate=await w.fetch("/api/import",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({path:demo})});
  check("concurrent import refused",duplicate.status===409);
  const stale=await w.fetch("/api/import/cancel?operation=obsolete",{method:"POST"});
  check("wrong operation refused",stale.status===409);
  panel().querySelector("[data-import-cancel]").click();
  await waitFor(()=>panel().querySelector("output").textContent.includes("отменён"),5000,"cancel import result");
  check("cancel preserved history",(await history())==="existing");
  submit();
  await waitFor(()=>d.querySelector('#historyList [data-match="ui"]'),5000,"retry transfer");
  check("archived proof warning visible",panel().open&&panel().querySelector("output").textContent.includes("эпизоды занятий: 1"));
  check("retry publishes once",(await history())==="existing,ui");
  check("no unexpected JavaScript errors",errors.length===0,errors.join(" | "));
  console.log(JSON.stringify({scenario,checks}));process.exit(checks.some(x=>!x.ok)?1:0);
 }
 d.querySelector("#demoPath").value=demo;
 if(scenario!=="ok"){
  w.page("knowledge");
  check("ordinary workspace cannot enter Captain",!d.querySelector('[data-page="knowledge"]')&&d.querySelector("#page-knowledge").classList.contains("hidden"));
 }
 const preAnalysisRoutes=[
  ["tactical","#roundStrip"],["episodes","#deathReviews"],["compare","#compareResult"],
  ["replay","#mapInner"],["coach","#coachOutput"],["performance","#performanceMetrics"],
  ["training","#trainingPlan"],["goals","#goalContent"]
 ];
 for(const [route,selector] of preAnalysisRoutes){d.querySelector('[data-page="'+route+'"]').click();check("pre-analysis "+route+" page explains required data",d.querySelector(selector).textContent.trim().length>0)}
 d.querySelector('[data-page="3d"]').click();
 for(const route of ["review","demo","profile","weapons","utility","economy","tactical","replay","3d","coach","episodes","compare","performance","training","goals","history",...(scenario==="ok"?["knowledge"]:[]),"settings"]){
  d.querySelector('[data-page="'+route+'"]').click();
  const visible=[...d.querySelectorAll("main > section[id^='page-']")].filter(x=>!x.hidden&&!x.classList.contains("hidden"));
  check("navigation selects exactly one workspace: "+route,visible.length===1&&visible[0].id==="page-"+route);
 }
 d.querySelector('[data-page="3d"]').click();
 check("3D Replay page opens with a selected demo before analysis",!d.querySelector("#page-3d").classList.contains("hidden")&&d.querySelector("#viewerFrame").getAttribute("src").startsWith("/3d-viewer/?demo="));
 d.querySelector("#scanBtn").click();
 if(scenario==="slow"){
  await waitFor(()=>d.querySelector("#cancelJob"),20000,"cancel control");
  check("running scan exposes a cancel action",!!d.querySelector("#cancelJob"));
  check("scan start button is disabled while parsing",d.querySelector("#scanBtn").disabled);
  d.querySelector("#cancelJob").click();
  await waitFor(()=>d.querySelector("#retryJob"),20000,"retry after cancel");
  check("cancelled scan offers retry",!!d.querySelector("#retryJob"));
  d.querySelector("#retryJob").click();
  await waitFor(()=>d.querySelector("#cancelJob"),20000,"retry running");
  check("retry starts another worker job",!!d.querySelector("#cancelJob"));
  check("start remains disabled during retry",d.querySelector("#scanBtn").disabled);
  d.querySelector("#cancelJob").click();
  await waitFor(()=>d.querySelector("#retryJob"),20000,"second cancellation");
  check("second cancellation returns to retryable state",!!d.querySelector("#retryJob"));
  check("retry action remains enabled after cancellation",!d.querySelector("#retryJob").disabled);
 }else{
  await waitFor(()=>d.querySelector("#jobStatus").textContent.includes("Демка прочитана"),35000,"scan completion");
  check("scan starts and returns demo roster",d.querySelectorAll("#players .player").length===10);
  const first=d.querySelector("#players .player");if(!first)throw Error("player list empty");
  first.click();
  check("player selection is interactive",first.classList.contains("active"));
  d.querySelector("#analyzeSelected").click();
  await waitFor(()=>!d.querySelector("#analysisOverview").classList.contains("hidden")&&!d.querySelector("#page-demo").classList.contains("hidden"),35000,"analysis completion");
  check("analysis opens the dedicated Demo Review workspace",!d.querySelector("#page-demo").classList.contains("hidden")&&!!d.querySelector("#matchKpis .kpi")&&!!d.querySelector("#matchSummary"));
  check("current report has no legacy alert",!d.querySelector("#legacyReport"));
  const oldHistory=w.tactical.history([{version:2,source_available:false,analyzed_at:1}]);
  check("old offline report stays openable",oldHistory.includes("Устаревшая статистика")&&oldHistory.includes("data-match")&&!oldHistory.includes("data-repeat"));
  check("old available demo can be imported again",w.tactical.history([{version:2,source_available:true,analyzed_at:1}]).includes("data-repeat"));
  check("match centre shows a final-score panel",!!d.querySelector("#matchSummary .match-final-score"));
  check("match overview shows two five-player team tables",d.querySelectorAll("#matchSummary .match-team-tables tbody tr").length===10&&d.querySelectorAll("#matchSummary .match-team-tables table").length===2);
  check("player table remains in match overview without a separate Players tab",!d.querySelector('[data-sub="player"]')&&d.querySelectorAll("#matchSummary .match-team-tables tbody tr").length===10);
  check("HS percentage is a visible table column",Array.from(d.querySelectorAll("#matchSummary th")).some(x=>x.textContent.trim()==="HS%"));
  check("round rows expand to show individual buys for all ten players",d.querySelector("#matchRoundHistory details.match-round-disclosure .round-buy-grid").querySelectorAll(".round-player-buy").length===10&&d.querySelector('#matchRoundHistory .gear-icon[alt="ak47"][src$="/ak47.svg"]')!==null&&d.querySelector("#matchRoundHistory").textContent.includes("2500$"));
  check("ADR is always rendered with at most one decimal",d.querySelector("#matchSummary").textContent.includes("87.6")&&!d.querySelector("#matchSummary").textContent.includes("87.56"));
  d.querySelector('[data-sub="kills"]').click();
  check("kill feed tab renders a non-empty event state",d.querySelector("#matchKillFeed").textContent.trim().length>0);
  d.querySelector('[data-sub="rounds"]').click();
  check("rounds tab renders round results",d.querySelector("#matchRoundHistory").textContent.trim().length>0);
  check("Demo Review hides technical telemetry quality details",!d.querySelector("#dataQuality")&&!!d.querySelector("#matchSummary"));
  d.querySelector('[data-page="tactical"]').click();
  check("tactical analysis renders round buttons and details",!d.querySelector("#page-tactical").classList.contains("hidden")&&d.querySelectorAll("#roundStrip .round").length>0&&d.querySelector("#roundDetails").textContent.trim().length>0);
  d.querySelector('[data-page="performance"]').click();
  check("Performance is separate from the current demo detail",!d.querySelector("#page-performance").classList.contains("hidden")&&!d.querySelector("#page-performance #playerStats"));
  check("Performance page shows current-match metrics",d.querySelector("#performanceMetrics .kpi")!==null);
  check("obsolete Events navigation is removed",!Array.from(d.querySelectorAll("#nav button")).some(b=>b.textContent.includes("Events")||b.textContent.includes("Analytics")));
  d.querySelector('[data-page="review"]:not([data-subnav])').click();
  check("Dashboard navigation returns to the summary",!d.querySelector("#page-review").classList.contains("hidden"));
  d.querySelector('[data-page="history"]').click();
  await waitFor(()=>!d.querySelector("#historyList").textContent.includes("Загрузка"),10000,"history");
  check("history page loads local analyses",!d.querySelector("#historyList").textContent.includes("Загрузка"));
  d.querySelector('[data-page="settings"]').click();
  await waitFor(()=>d.querySelector("#systemInfo").textContent.length>0,10000,"settings");
  check("settings page loads provider and system information",!!d.querySelector("#provider")&&d.querySelector("#systemInfo").textContent.length>0);
  d.querySelector('[data-page="replay"]').click();
  await waitFor(()=>d.querySelector("#replayTitle").textContent.length>0,15000,"replay");
  check("2D replay page opens with timeline and map viewport",!!d.querySelector("#mapInner")&&!!d.querySelector("#tickSlider"));
  d.querySelector('[data-page="3d"]').click();
  check("3D Replay stays inside the app",!d.querySelector("#page-3d").classList.contains("hidden")&&d.querySelector("#viewerFrame").src.includes("/3d-viewer/?demo=")&&d.querySelector("#viewerFrame").src.includes(encodeURIComponent(demo)));
  d.querySelector('[data-page="training"]').click();
  check("Training opens its own section",!d.querySelector("#page-training").classList.contains("hidden"));
  d.querySelector('[data-page="goals"]').click();
  check("Goals opens its own section",!d.querySelector("#page-goals").classList.contains("hidden"));
  d.querySelector('[data-page="demo"]').click();
  d.querySelector('[data-sub="utility"]').click();
  check("Weapons & Utility opens inside Demo Review",!d.querySelector("#page-demo").classList.contains("hidden")&&!d.querySelector("#sub-utility").classList.contains("hidden"));
  check("Utility panel identifies selected-player scope",!!d.querySelector("#utilityBreakdown")&&d.querySelector("#utilityBreakdown").textContent.includes("выбранного игрока"));
  d.querySelector('[data-page="compare"]').click();
  check("Compare is a standalone sidebar page",!d.querySelector("#page-compare").classList.contains("hidden"));
  check("Compare offers every player in the loaded demo fixture",d.querySelectorAll("#compareA option").length>=2&&d.querySelectorAll("#compareB option").length===d.querySelectorAll("#compareA option").length);
  const pairCheck=w.eval(`(()=>{
   const saved=analysis, owner=selected;
   const a=$("#compareA"), b=$("#compareB"), out=$("#compareResult");
   const board={scoreboard_tick:19,kills:2,deaths:1,assists:0,total_damage:105,adr:52.5};
   const stats={...board,scoreboard:board,rounds_played:2,kast:50,kast_rounds:1};
   try{
    selected="1";
    analysis={analysis_version:REPORT_VERSION,match_id:"pair",steamid:selected,
     players:{"1":{name:"same"},"2":{name:"same"}},rounds:[{start_tick:1,end_tick:10},{start_tick:11,end_tick:20}],
     player_stats:{"1":stats,"2":{...stats}},kills:[]};
    renderComparePage();
    const bars=()=>out.querySelectorAll(".aq-pair i").length;
    const ok=a.value==="1"&&b.value==="2"&&bars()>0&&!out.textContent.includes("Рейтинг")&&
      out.querySelectorAll(".aq-kda")[1].textContent==="2 / 1 / 0";
    b.value="1"; b.onchange();
    const same=!out.querySelector(".aq-matchup");
    b.value="2"; b.onchange();
    const stale=b.onchange;
    const bad=[{}, {...stats,steamid:"1"}, {...stats,kills:3}, {...stats,scoreboard_tick:21}].every(row=>{
     analysis={...analysis,player_stats:{"1":stats,"2":row}};
     renderComparePage();stale();
     return !bars()&&out.querySelectorAll(".aq-kda")[1].textContent==="— / — / —";
    });
    analysis.player_stats["2"]={...stats,rounds_played:1};
    renderComparePage();
    const unequal=!bars();
    analysis.player_stats["2"]=stats;
    analysis.analysis_version=0;
    renderComparePage();
    const legacy=!bars()&&out.textContent.includes("Старая версия");
    analysis=null;renderComparePage();stale();
    return {ok,same,bad,unequal,legacy,cleared:a.disabled&&b.disabled&&!out.querySelector(".aq-matchup")};
   }finally{analysis=saved;selected=owner;renderComparePage()}
  })()`);
  for(const [key,value] of Object.entries(pairCheck))check("Comparison scope and sources: "+key,value);
  d.querySelector('[data-page="episodes"]').click();
  for(const name of ["profile","weapons","utility"]){
   d.querySelector('#nav [data-page="'+name+'"]').click();
   check("report feeds "+name,!!d.querySelector("#ti-"+name+" .ti-grid")&&d.querySelector('#nav [aria-current=page]').dataset.page===name);
  }
  d.querySelector('#nav [data-page=episodes]').click();
  check("Key moments page renders evidence for the selected player",d.querySelector("#deathReviews").textContent.trim().length>0);
  d.querySelector('[data-page="coach"]').click();
  check("AI Coach page exposes its analysis action",!!d.querySelector("#coachBtn")&&d.querySelector("#coachOutput").textContent.trim().length>0);
  // Exercise the real render path with deterministic layered radar metadata.
  const roster={"1":{name:"same"},"2":{name:"same"}};
  const hit={attacker_name:"same",dmg_health:44};
  check("trend rejects ambiguous names, conflicting SteamID and friendly fire",
    w.attributedDamage(hit,"1",roster)===null&&
    w.attributedDamage({...hit,attacker_steamid:"2"},"1",roster)===null&&
    w.attributedDamage({...hit,attacker_steamid:"1",attacker_side:"T",victim_side:"T"},"1",roster)===null&&
    w.attributedDamage({...hit,attacker_steamid:"1"},"1",roster)===44);
  const layerCheck=await w.eval(`(async()=>{
    stopReplay2D();
    const original=api;
    const radar={map:"de_layers",has_lower_level:true,image:"fixture",verticalsections:{lower:{AltitudeMax:0}}};
    try {
      api=async url=>{if(url.includes("?"))throw Error("lower");return radar};
      const first=await loadReplayLayers("de_layers");
      api=async url=>{if(!url.includes("?"))throw Error("upper");return radar};
      const second=await loadReplayLayers("de_layers");
      return first.upper===radar&&!first.lower&&!second.upper&&second.lower===radar;
    }finally{api=original}
  })()`);
  check("independent radar layers survive either request failing",layerCheck);
  const frames=w.eval(`(()=>{
    const radar={map:"de_layers",image:"fixture",verticalsections:{lower:{AltitudeMax:0}}};
    mapInfoUpper=mapInfoLower=radar;
    roundNum=1;frameTicks=[100];frameTick=0;replaySelected="42";
    const observations=[];
    const previousRounds=analysis.rounds;
    analysis.rounds=[{round:1,start_tick:100,end_tick:1000}];
    analysis.tick_rate=64;
    const clip=episodeWindow({round:1,tick:500});
    if(clip.start!==116||clip.end!==820||clip.player!==String(selected))throw Error("episode mismatch");
    analysis.rounds=previousRounds;
    frameTicks=[100,108];frameTick=.5;
    const a={steamid:"42",side:"CT",is_alive:true,x:10,y:20};
    snapshotsByTick=new Map([[100,[a]],[108,[{...a,steamid:"43",x:90},{...a,x:20}]]]);
    if(currentFrame()[0].x!==15)throw Error("interpolation by wrong player");
    snapshotsByTick.get(108)[1].x=1000;
    if(currentFrame()[0].x!==10)throw Error("teleport interpolated");
    const raf=window.requestAnimationFrame,caf=window.cancelAnimationFrame;
    let pending=0;
    window.requestAnimationFrame=()=>++pending;
    window.cancelAnimationFrame=()=>pending--;
    try{
      startReplay2D();startReplay2D();
      if(pending!==1)throw Error("duplicate animation loop");
      stopReplay2D();
      if(pending!==0)throw Error("animation not stopped");
    }finally{window.requestAnimationFrame=raf;window.cancelAnimationFrame=caf}
    frameTicks=[100];frameTick=0;
    for(const z of [-5,5]){
      snapshotsByTick=new Map([[100,[
        {steamid:"42",name:"Selected",is_alive:true,side:"CT",x:1,y:1,z},
        {steamid:"43",name:"Opponent",is_alive:true,side:"T",x:2,y:2,z:-z}
      ]]]);
      drawMap();
      replayRadarImages.upper.onload();replayRadarImages.lower.onload();
      observations.push([$("#mapHud").textContent,$("#mapInner").textContent,$("#mapInnerLower").textContent]);
    }
    mapInfoUpper={...radar,verticalsections:{lower:{AltitudeMax:"invalid"}}};
    mapInfoLower={...radar,verticalsections:{lower:{altitude_max:0}}};
    $("#floorMode").value="auto";
    for(const [z,upperHidden,lowerHidden] of [[-1,true,false],[0,false,true],[null,false,false]]){
      snapshotsByTick.get(100)[0].z=z;
      drawMap();
      if($("#mapUpperPanel").hidden!==upperHidden||$("#mapLowerPanel").hidden!==lowerHidden||replaySelected!=="42")
        throw Error("automatic floor mismatch at "+z);
    }
    mapInfoUpper=mapInfoLower=radar;
    const roster=[
      {steamid:"44",name:"Duplicate",side:"CT",is_alive:true},
      {steamid:"42",name:"Duplicate",side:"CT",is_alive:true}
    ];
    drawGlobalHud(roster,100,100);
    const order=()=>Array.from(document.querySelectorAll("#mapHud [data-sid]"),x=>x.dataset.sid).join("/");
    const before=order();
    roster[1].is_alive=false;
    drawGlobalHud(roster.reverse(),101,100);
    if(before!=="42/44" || order()!==before)throw Error("unstable dead-player HUD");
    document.querySelector('#mapHud [data-sid="44"]').click();
    if(replaySelected!=="44")throw Error("HUD name collision");
    analysis.rounds=[{round:13,winner_side:"CT"}];
    snapshotsByRound=new Map([[13,[{side:"CT",steamid:"42"}]]]);
    initialReplaySides=new Map([["42",{side:"t"}]]);
    const score=replayScoreBefore(14);
    if(score.A!==1||score.B!==0)throw Error("score switched teams at halftime");
    analysis.rounds=[{round:12,winner_side:"T",end_tick:90},{round:13,winner_side:"CT",end_tick:200}];
    const switched=[{steamid:"42",side:"CT"}];
    snapshotsByRound=new Map([[12,[{steamid:"42",side:"T"}]],[13,switched]]);
    for(const [tick,expected] of [[199,1],[200,2],[199,1]]){
      const hud=replaySideScore(13,tick,switched);
      if(hud.ct!==expected||hud.t!==0)throw Error("score drift after seek across round end");
    }
    analysis.rounds[0].winner_side=null;
    snapshotsByRound=new Map(snapshotsByRound);
    if(replaySideScore(13,199,switched).ct!=="—")throw Error("unknown winner counted as zero");
    analysis.rounds=[{round:12,score:[4,8]},{round:13,player_side:"T",end_tick:200,score:[4,9]}];
    for(const [t,ct] of [[199,8],[200,9],[199,8]]){
      const shown=replaySideScore(13,t,switched);
      if(shown.ct!==ct||shown.t!==4)throw Error("stale halftime frame overrode round score");
    }
    return observations;
  })()`);
  check("HUD counts both teams and retains selection across floors",
    frames.every(([hud])=>hud.includes("T 1")&&hud.includes("CT 1")&&hud.includes("Selected"))&&
    frames[0][2].includes("Selected")&&!frames[0][1].includes("Selected")&&
    frames[1][1].includes("Selected")&&!frames[1][2].includes("Selected"),JSON.stringify(frames));
 }
 check("no unexpected JavaScript errors",errors.length===0,errors.join(" | "));
 const failed=checks.filter(x=>!x.ok);console.log(JSON.stringify({scenario,checks,jsdomErrors:errors}));process.exit(failed.length?1:0);
})().catch(e=>{console.log(JSON.stringify({scenario,checks,jsdomErrors:errors,fatal:String(e)}));process.exit(2)});
