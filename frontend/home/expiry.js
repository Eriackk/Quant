const phases={manual:"人工接管",off:"动态预览",armed:"等待开盘",opening:"开仓中",holding:"持仓监控",closing:"平仓中",done:"已平仓",review:"需人工核对",missed:"本期不再开仓",legacy:"仅预览"};
let planTimer,planVersion=0;
function showProducts(groups){
  const productsByCode=new Map();
  for(const g of groups){
    const code=productCode(g.series);
    const main=mains.find(m=>m.code===code && m.exchange===g.series.split(".")[0]);
    if(!productsByCode.has(code)||main?.symbol===g.series)
      productsByCode.set(code,{...g,title:main?.name||code,books:[]});
  }
  contracts=[...productsByCode.values()];
  $("when").textContent=$("date").textContent;
  $("total").textContent=contracts.length+" 个品种到期";
  $("calendarHint").textContent="日期下方为到期品种数";
  $("filters").textContent="策略按品种保存";
  $("list").innerHTML=contracts.length?
    '<table class="seriesList"><thead><tr><th>品种 / 月份</th><th>标的期货</th><th>开仓时间 · 北京</th><th>自动双卖</th><th></th></tr></thead><tbody>'+
    contracts.map((g,i)=>'<tr tabindex="0" onclick="openChart('+i+')" onkeydown="if(event.target===this&&event.key===&quot;Enter&quot;)openChart('+i+')"><td><b>'+g.title+'</b><small>'+shortCode(g.series)+'</small></td><td>'+(g.underlying?shortCode(g.underlying):'—')+'</td><td class="openTime">读取中</td><td><button class="productSwitch" role="switch" aria-label="'+g.title+' 自动双卖" aria-checked="false" disabled><span>—</span></button></td><td>↗</td></tr>').join("")+'</tbody></table>':
    '<div id="empty">当日无到期品种</div>';
  document.querySelectorAll(".productSwitch").forEach((button,i)=>{
    button.onclick=e=>{e.stopPropagation();toggleProduct(button,contracts[i])};
  });
  syncSwitches();
}
let switchRequest=0;
async function syncSwitches(){
  const request=++switchRequest;
  const items=await api("expiry-switches").then(r=>r.items).catch(()=>null);
  if(request!==switchRequest)return;
  $("filters").textContent=items?"策略按品种保存":"重启 Quant 服务后可设置策略";
  document.querySelectorAll(".productSwitch").forEach((button,i)=>{
    const g=contracts[i],plan=items?.[g.series];
    if(button.dataset.saving)return;
    button.disabled=!plan;
    button.dataset.plannedAt=plan?.at||"";
    button.setAttribute("aria-checked",String(!!plan?.enabled));
    button.firstElementChild.textContent=plan?(plan.enabled?"开":"关"):"—";
    button.closest("tr").querySelector(".openTime").textContent=!plan?"—":
      ["off","armed"].includes(plan.state)?plan.at.slice(5):plan.review_label||phases[plan.state];
    button.title=plan?.once?"取消单次测试":plan?.enabled?"关闭后不再自动开新仓，已有持仓仍受管理":"开启后后续月份自动沿用";
  });
}
async function toggleProduct(button,g){
  const on=button.getAttribute("aria-checked")!=="true";
  const when=button.dataset.plannedAt;
  if(on&&!confirm("开启 "+g.title+"（"+productCode(g.series)+"）的 "+(simulated?"本地模拟":"SimNow")+" 自动双卖？后续月份持续生效。"+(when?"本期计划 "+when+"（北京时间）。":"")+"按买一价卖开 C、P 各一手。两腿可能分别成交，到期日不开新仓。"))return;
  button.dataset.saving="1";
  button.disabled=true;
  try{
    await api("expiry-plan?brief=1&series="+encodeURIComponent(g.series),{action:on?"arm":"stop"});
  }catch(e){alert(e.message)}
  finally{delete button.dataset.saving;syncSwitches()}
}
if(served)setInterval(()=>{if(!prepared&&!document.hidden&&document.querySelector(".productSwitch"))syncSwitches()},10000);
function resetPlan(){
  clearTimeout(planTimer);planVersion++;
  terminal.classList.remove("fixedPair");
  $("strategy").hidden=true;
  $("simControls").hidden=true;
  $("connection").style.display="";
  $("v").hidden=false;
  $("back").textContent="← 合约";
  chartLoading($("plot"),null);chartVersion++;chartPending=false;chartKey="";chartBars=[];
  desk.removeAttribute("src");loaded=false;
  current=null;
  syncSwitches();
}
function leavePlan(){

  go(1);
}
function loadUnderlyingPreview(g){
  $("code").textContent=g.underlying?shortCode(g.underlying):"暂无标的合约";
  g.full=g.underlying;
  g.future=true;
  if(g.full)switchMode("k");
  else{
    $("quote").textContent="";
    $("note").textContent="缺少对应标的合约";chartLoading($("plot"),null);
    draw();
  }
}
function openPlan(g){
  if(prepared)closeDesk();
  current={...g,books:[],legs:[],symbol:shortCode(g.series)};
  prepared=true;
  terminal.classList.add("fixedPair");
  $("strategy").hidden=false;
  $("productName").textContent=g.title+" · "+current.symbol;
  $("timing").textContent=g.expiry+" 到期";
  $("phaseName").textContent="筛选虚值 C / P";
  $("simSupport").hidden=true;
  $("planInfo").textContent="10 < 最新价 < 100，保留较低侧最高价，另一侧选最近价";
  $("armPlan").hidden=true;
  $("reviewPlan").hidden=true;
  document.body.style.height="300dvh";
  $("home").hidden=true;
  $("detail").hidden=false;
  $("back").textContent="← 品种";
  $("name").textContent=g.title+" · 标的期货";
  $("v").hidden=true;
  loadUnderlyingPreview(current);
  report(simulated?"模拟数据 · 本地成交":"SimNow · 正在读取策略状态");
  selectBooks();expandDesk(0,true);
  loaded=false;
  desk.src="desk.html?fixed=1"+(simulated?"&practice=1":"");
  refreshPlan(++planVersion);
}
function pairReason(g,quotes){
  const u=quotes[g.underlying]?.price;
  if(!Number.isFinite(u)||u<=0)return "等待标的期货报价";
  const reasons=[],highs=[];
  for(const side of ["C","P"]){
    const options=g.options.filter(([,k,x])=>k===side&&(side==="C"?x>u:x<u));
    const prices=options.map(([s])=>quotes[s]?.price).filter(v=>Number.isFinite(v)&&v>=0);
    if(prices.some(v=>v>10&&v<100))continue;
    if(!options.length)reasons.push(side+" 暂无虚值合约");
    else if(!prices.length)reasons.push(side+" 暂无有效报价");
    else if(Math.max(...prices)<=10)highs.push(side+" 最高 "+Math.max(...prices).toFixed(2));
    else if(Math.min(...prices)>=100)reasons.push(side+" 最低报价 "+Math.min(...prices).toFixed(2)+"，需低于 100");
    else reasons.push(side+" 暂无报价满足 10 < 权利金 < 100");
  }
  if(highs.length)reasons.unshift((highs.length===1?highs[0][0]+" 侧":"")+"虚值报价未超过 10 · "+highs.join(" / "));
  return reasons.join("\n")||"正在匹配虚值组合";
}
// Same ranking as strategies/expiry_options/selection.py. Compare integer price units.
function balancedLegs(g,quotes){
  const u=quotes[g.underlying]?.price;
  if(!Number.isFinite(u)||u<=0)return [];
  const pools=["C","P"].map(side=>g.options.filter(([s,k,x])=>k===side&&
    (side==="C"?x>u:x<u)&&quotes[s]?.price>10&&quotes[s].price<100)
    .map(([symbol])=>({symbol,price:Math.round(quotes[symbol].price*1e8)})));
  if(pools.some(pool=>!pool.length))return [];
  const target=Math.min(...pools.map(pool=>Math.max(...pool.map(x=>x.price))));
  return pools.map(pool=>pool.sort((a,b)=>Math.abs(a.price-target)-Math.abs(b.price-target)
    ||b.price-a.price||(a.symbol<b.symbol?1:a.symbol>b.symbol?-1:0))[0].symbol);
}
async function legacyPreview(g){
  const {quotes}=await api("catalog/volume?symbol="+g.series);
  const legs=balancedLegs(g,quotes);
  return {legs,premiums:legs.map(s=>quotes[s].price),state:"legacy",note:"重启 Quant 服务后可启用策略"};
}
// Display only. Never feed historical prices into the broker or strategy.
const historyPreviews=new WeakMap();
function previewHistory(g){
  let record=historyPreviews.get(g);
  if(record&&Date.now()<record.until)return record;
  record={until:Infinity,message:"正在读取历史收盘价"};
  historyPreviews.set(g,record);
  const active=()=>current===g&&marketClosed&&historyPreviews.get(g)===record;
  async function last(symbol){
    const data=await api("bars?preview=1&days=7&period=300&symbol="+encodeURIComponent(symbol));
    return data.bars.at(-1);
  }
  (async()=>{
    const base=await last(g.underlying);
    if(!active())return;
    if(!base?.ts||!(base.close>0))throw Error();
    const stamp=new Date((base.ts+28800)*1000).toISOString();
    if(stamp.slice(11,16)!=="14:55")throw Error();
    const label="历史报价预览 "+stamp.slice(0,10);
    const quotes={[g.underlying]:{price:base.close}};
    const pool=g.options.filter(([,side,x])=>side==="C"?x>base.close:x<base.close);
    await Promise.all(Array.from({length:4},async()=>{
      while(active()&&pool.length){
        const [symbol]=pool.pop();
        const bar=await last(symbol).catch(()=>null);
        if(bar?.ts===base.ts&&bar.close>0)quotes[symbol]={price:bar.close};
      }
    }));
    if(!active())return;
    const legs=balancedLegs(g,quotes);
    record.message=label+" · "+pairReason(g,quotes);
    if(legs.length)Object.assign(record,{legs,label,premiums:legs.map(s=>quotes[s].price)});
    record.until=Date.now()+(legs.length?300000:60000);
  })().catch(()=>{
    record.message="暂无同一收盘时段的历史报价";
    record.until=Date.now()+60000;
  });
  return record;
}
async function refreshPlan(version,action){
  const g=current;
  clearTimeout(planTimer);
  const button=$("armPlan");
  try{
    const plan=await api("expiry-plan?series="+encodeURIComponent(g.series),action?{action}:null)
      .catch(e=>{if(!action&&e instanceof SyntaxError)return legacyPreview(g);throw e});
    if(version!==planVersion)return;
    const support=$("simSupport");
    support.hidden=simulated||!plan.support||!!(plan.entry&&plan.support.includes("未连接"));
    support.textContent=plan.support||"";
    support.style.color=plan.support?.includes("不支持")?"#ffad88":"#bdbdbd";
    if(g.title===productCode(g.series)){
      const item=mains.find(m=>m.code===g.title&&m.exchange===g.series.split(".")[0]);
      if(item){g.title=item.name;$("name").textContent=g.title+" · 标的期货"}
    }
    g.managed=["armed","holding","opening","closing"].includes(plan.state);
    if(g.state!==plan.state||g.reviewLabel!==plan.review_label){
      g.reviewLabel=plan.review_label;
      g.state=plan.state;
      report(simulated?"模拟数据 · 本地成交":g.managed?"SimNow · 自动管理中，已锁定手动点价":
        plan.state==="review"?"SimNow · "+(plan.review_label||"请核对持仓和挂单"):"SimNow · 手动点价会发送模拟委托");
    }
    let legs=plan.legs||[],historyLabel="";
    g.waitingPair=!legs.length&&!plan.note&&["off","armed","missed"].includes(plan.state);
    g.waitReason=plan.waitReason||"";
    if(g.waitingPair&&!simulated&&!g.waitReason){
      if(!g.reasonUntil||Date.now()>=g.reasonUntil){
        const data=await api("catalog/volume?symbol="+encodeURIComponent(g.series)).catch(()=>null);
        if(version!==planVersion)return;
        const q=data?.quotes||{};
        g.missingQuotes=!(q[g.underlying]?.price>0)||["C","P"].some(side=>
          !g.options.some(([symbol,k,x])=>k===side&&(k==="C"?x>q[g.underlying].price:x<q[g.underlying].price)&&q[symbol]?.price>0));
        g.quoteReason=data?.quotes?pairReason(g,data.quotes):"暂时无法获取期权报价";
        g.reasonUntil=Date.now()+5000;
      }
      g.waitReason=g.quoteReason;
    }else g.reasonUntil=0;
    if(g.waitingPair&&marketClosed&&!simulated&&g.missingQuotes&&g.underlying&&!plan.entry){
      const preview=previewHistory(g);
      g.waitReason=preview.message;
      if(preview.legs){
        legs=preview.legs;
        plan.premiums=preview.premiums;
        historyLabel=preview.label;
        g.waitingPair=false;
      }
    }else historyPreviews.delete(g);
    const changed=g.books.join()!==legs.join();
    Object.assign(g,{books:legs,legs,entry:plan.entry,exit:plan.exit});
    if(changed)selectBooks();
    if(simulated){g.tape=plan.tape;simulation.controls(g,plan)}
    $("period").value=$("interval").value/60;
    sendPreset();
    $("timing").textContent=(plan.at?plan.at.slice(5)+" 开仓 · ":"")+g.expiry.slice(5)+" 到期";
    $("phaseName").textContent=plan.state==="holding"?
      (plan.reason?"等待平仓":plan.note?.includes("休市")?"休市等待":"持仓监控")
      :plan.review_label||(plan.state==="done"&&!plan.entry?"核对完成":phases[plan.state]||"等待同步");
    $("phaseName").style.color=plan.state==="review"?"#ffad88":"";
    if(plan.entry && ["holding","manual","closing","review"].includes(plan.state)){
      const badge=document.createElement("span");
      badge.className="riskStage";
      badge.classList.toggle("uncertain",!!plan.gap);
      badge.textContent=recoverySummary(plan);
      badge.title=plan.gap?"先前有行情缺口，当前保留已记录阶段，恢复交易后核对。":plan.recovery_note||"收益按开仓权利金计算";
      if(live&&marketClosed)badge.title+=" · 报价时间 "+legs.map(code=>(lastDisplay?.marks?.[shortCode(code)]??broker.books[shortCode(code)])?.stamp?.slice(0,19)||"—").join(" / ");$("phaseName").append(badge);
    }
    $("phaseName").title="卖开 C、P 各一手 · 收益按成交合计计算 · 达 10% 回落至 2%、达 30% 回落至 0%、单腿归零、−50% 或 +80% 平仓";
    $("planInfo").textContent=[historyLabel,
      !g.underlying?"标的期货暂缺":"",
      legs.length?legs.map(shortCode).join(" + "):g.waitReason||"暂无符合条件的虚值组合",
      !plan.entry&&plan.premiums?.length===2?
        "C "+plan.premiums[0]+" · P "+plan.premiums[1]+" · 合计 "+Number((plan.premiums[0]+plan.premiums[1]).toFixed(8)):"",
      plan.entry?"入场 "+plan.entry.price:"",
      plan.pct!=null&&plan.state==="done"?"权利金收益率 "+plan.pct.toFixed(2)+"%":"",
      plan.exit?.price!=null?"出场 "+plan.exit.price:"",plan.reason,plan.entry&&(plan.note==="休市等待"||plan.note?.startsWith("重连中")||plan.note?.startsWith("历史行情不完整"))?"":plan.note,plan.state==="review"&&plan.checked_at?"上次核对 "+plan.checked_at:""
    ].filter(Boolean).join(" · ");
    const takeover=plan.state==="holding",resume=plan.state==="manual";
    const review=$("reviewPlan");
    review.hidden=simulated||plan.state!=="review";
    review.disabled=false;
    review.textContent="立即核对";
    review.onclick=()=>{
      review.disabled=true;
      review.textContent="核对中…";
      refreshPlan(++planVersion,"review");
    };
    button.hidden=["opening","closing","legacy"].includes(plan.state);
    const testing=plan.once&&plan.state==="armed";
    button.textContent=testing?"取消单次测试":resume?"恢复策略":takeover?"人工接管":plan.enabled?"关闭品种策略":"开启品种策略";
    button.disabled=false;
    button.onclick=()=>{
      if(resume){button.disabled=true;refreshPlan(++planVersion,"resume");return}
      const prompt=testing?"取消本合约的单次开仓测试？":takeover?"停止本次持仓的自动平仓管理？品种开关保持原设置。":plan.enabled?
        "关闭此品种后续自动开仓？已有委托与持仓不变。":
        "开启 "+g.title+" 的 "+(simulated?"本地模拟":"SimNow")+" 自动双卖，后续月份沿用。"+(plan.at?"本期计划 "+plan.at+"，买一价卖开 C、P 各一手。":"本期不会重复开仓。")+"两腿可能分别成交。确认开启？";
      if(takeover||confirm(prompt)){button.disabled=true;refreshPlan(++planVersion,takeover?"takeover":plan.enabled?"stop":"arm")}
    };
  }catch(e){
    if(version!==planVersion)return;
    if(action==="review"){
      $("reviewPlan").disabled=false;
      $("reviewPlan").textContent="重新核对";
      $("planInfo").textContent=e.message;
      return;
    }
    if(action==="resume"){
      button.disabled=false;
      $("planInfo").textContent=e.message;
      report(e.message);
      return;
    }
    g.waitingPair=false;
    sendPreset();
    $("phaseName").textContent="同步失败";
    $("simSupport").hidden=true;
    $("planInfo").textContent=e.message;
    button.hidden=true;
    if(action)report(e.message);
  }finally{
    if(version===planVersion)planTimer=setTimeout(()=>refreshPlan(version),2500);
  }
}
$("period").addEventListener("change",()=>{
  if(current?.series)$("interval").value=+$("period").value*60;
});
$("interval").onchange=()=>{
  $("period").value=$("interval").value/60;
  loadChart();sendPreset();
};
