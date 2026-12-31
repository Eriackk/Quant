function recoverySummary(plan){
  const closed=plan.note?.includes("休市")||marketClosed;
  const checking=plan.note?.startsWith("重连中");
  const status=checking?plan.note:plan.gap?
    (closed?"开盘后补核行情":!accountReady?"重连后补核行情":"历史行情待核对"):
    plan.recovery_note?"已回放":"";
  const marks=live?(closed&&lastDisplay?lastDisplay.marks:broker.books):{};
  const legs=(plan.legs||[]).map(code=>marks[shortCode(code)]??(live?broker.books[shortCode(code)]:null));
  const fills=plan.entry?.fills;
  let amount="";
  if(["holding","manual"].includes(plan.state)&&!plan.closed?.length&&legs.length===2&&
     fills?.length===2&&legs.every((b,i)=>b?.multiplier>0&&b.valid_last&&
       Number.isFinite(b.last)&&fills[i].lots>0&&Number.isFinite(fills[i].price))){
    const pnl=legs.reduce((sum,b,i)=>sum+(fills[i].price-b.last)*fills[i].lots*b.multiplier,0);
    amount=(pnl>0?"+":"")+pnl.toFixed(2)+" 元 · ";
  }
  return [plan.stage!=null?"风控第 "+plan.stage+" 阶段":"风控阶段待确认",
    plan.pct!=null?(closed?"休市前浮盈亏 ":"浮盈亏 ")+amount+plan.pct.toFixed(2)+"%":"",
    plan.peak!=null?"记录最高 "+plan.peak.toFixed(2)+"%":"",status].filter(Boolean).join(" · ");
}
