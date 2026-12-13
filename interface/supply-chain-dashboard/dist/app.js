(() => {
  'use strict';
  const D = window.DASHBOARD_DATA;
  const $ = id => document.getElementById(id);
  const integerFormat = new Intl.NumberFormat('en', {maximumFractionDigits: 0});
  const compactFormat = new Intl.NumberFormat('en', {notation:'compact', maximumFractionDigits:1});
  const fmt = n => integerFormat.format(n);
  const pct = n => (n * 100).toFixed(1) + '%';
  const compact = n => compactFormat.format(n);
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const colors = {teal:'#0b9285',blue:'#5876bb',pale:'#bfdbd5',amber:'#c18a36'};
  const state = {page:'overview', year:'All years', market:'All markets', capacity:10, forecastMetric:'late'};
  let exportRows = [];
  const metadata = {
    overview:['Overview','DESCRIPTIVE ANALYTICS','Your supply chain, at a glance.','Explore order volume, commercial scale, and the markets behind your business.'],
    delivery:['Delivery performance','DIAGNOSTIC ANALYTICS','Understand delivery performance.','See where late deliveries are concentrated across shipping modes and regions.'],
    risk:['Risk & forecast','PREDICTIVE ANALYTICS','Turn historical patterns into foresight.','Explore held-out order risk and a three-month projection from the historical cutoff.'],
    planning:['Review planning','PRESCRIPTIVE ANALYTICS','Put limited review capacity to work.','Compare risk-based prioritization with arrival order using the same review budget.']
  };
  function metric(label,value,note){return `<div class="metric"><div class="metric-label">${label}</div><div class="metric-value">${value}</div><div class="metric-note">${note}</div></div>`;}
  function panel(title,sub,content,control='',classes=''){return `<section class="panel ${classes}"><div class="panel-head"><div><h2>${title}</h2><div class="panel-subtitle">${sub}</div></div>${control}</div>${content}</section>`;}
  function select(id,label,options,value){return `<label class="field">${label}<select id="${id}">${options.map(x=>`<option value="${esc(x)}" ${String(x)===String(value)?'selected':''}>${esc(x)}</option>`).join('')}</select></label>`;}
  function legend(items){return `<div class="legend">${items.map(([label,color])=>`<span><i class="swatch ${color}" aria-hidden="true"></i>${label}</span>`).join('')}</div>`;}
  function bars(rows,key,label,valueFormat,secondary){
    const max=Math.max(...rows.map(r=>r[key]),1);
    return `<div class="bars">${rows.map(r=>`<div><div class="bar-label"><span>${esc(r[label])}</span><span class="bar-value">${valueFormat(r[key])}</span></div><div class="track"><div class="fill" style="width:${r[key]/max*100}%"></div></div>${secondary?`<div class="market-detail">${secondary(r)}</div>`:''}</div>`).join('')}</div>`;
  }
  function lineChart(rows,series,{unit='Orders',height=250,container='monthly-chart'}={}){
    const width=Math.max(220, $(container).clientWidth);
    const left=48,right=20,top=18,bottom=43,w=width-left-right,h=height-top-bottom;
    const all=rows.flatMap(r=>series.map(s=>r[s.key])).filter(Number.isFinite);
    const rawMax=Math.max(...all,1)*1.12;
    const step=Math.pow(10,Math.floor(Math.log10(rawMax)));
    const max=Math.ceil(rawMax/step*4)/4*step;
    const x=i=>left+(rows.length===1?w/2:i*w/(rows.length-1));
    const y=v=>top+h-v/max*h;
    let svg=`<svg role="img" aria-label="${esc(unit)} by month. ${rows.map(r=>`${r.month}: ${series.filter(s=>Number.isFinite(r[s.key])).map(s=>`${s.label} ${fmt(r[s.key])}`).join(', ')}`).join('; ')}" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}">`;
    for(let i=0;i<=4;i++){const val=max*i/4,yy=y(val);svg+=`<line x1="${left}" x2="${width-right}" y1="${yy}" y2="${yy}" stroke="#eaf0f2"/><text x="${left-9}" y="${yy+4}" text-anchor="end">${compact(val)}</text>`;}
    series.forEach(s=>{
      const valid=rows.map((r,i)=>({r,i})).filter(({r})=>Number.isFinite(r[s.key]));
      if(!valid.length)return;
      const points=valid.map(({r,i})=>`${x(i)},${y(r[s.key])}`).join(' ');
      if(s.area)svg+=`<polygon points="${x(valid[0].i)},${top+h} ${points} ${x(valid.at(-1).i)},${top+h}" fill="${s.color}" opacity="0.08"/>`;
      svg+=`<polyline points="${points}" fill="none" stroke="${s.color}" stroke-width="2.5" ${s.dash?'stroke-dasharray="5 4"':''}/>`;
      valid.forEach(({r,i})=>{svg+=`<circle cx="${x(i)}" cy="${y(r[s.key])}" r="3" fill="${s.color}" tabindex="0"><title>${esc(r.month)} · ${esc(s.label)}: ${fmt(r[s.key])} ${esc(unit.toLowerCase())}</title></circle>`;});
    });
    const tickCount=width<400?3:5;
    const indices=[...new Set(Array.from({length:Math.min(tickCount,rows.length)},(_,i)=>Math.round(i*(rows.length-1)/(Math.min(tickCount,rows.length)-1||1))))];
    for(const i of indices){const date=new Date(rows[i].month+'-01T00:00:00Z');const label=date.toLocaleDateString('en',{month:'short',year:'2-digit',timeZone:'UTC'});svg+=`<text x="${x(i)}" y="${height-13}" text-anchor="middle">${label}</text>`;}
    return `<div class="chart">${svg}</svg></div>`;
  }
  function groupedBars(rows,series,{labelKey='label',unit='Orders',max:fixedMax,container='delivery-chart'}={}){
    const width=Math.max(220, $(container).clientWidth);
    const height=265,left=48,right=15,top=17,bottom=48,w=width-left-right,h=height-top-bottom;
    const max=fixedMax||Math.max(...rows.flatMap(r=>series.map(s=>r[s.key])),1)*1.15;
    const group=w/rows.length,bw=Math.min(38,group/(series.length+1.7));
    let svg=`<svg role="img" aria-label="${esc(rows.map(r=>`${r[labelKey]}: ${series.map(s=>`${s.label} ${unit==='Percent'?pct(r[s.key]):fmt(r[s.key])}`).join(', ')}`).join('; '))}" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}">`;
    for(let i=0;i<=4;i++){const yy=top+h-h*i/4;svg+=`<line x1="${left}" x2="${width-right}" y1="${yy}" y2="${yy}" stroke="#eaf0f2"/><text x="${left-9}" y="${yy+4}" text-anchor="end">${unit==='Percent'?Math.round(max*i/4*100)+'%':compact(max*i/4)}</text>`;}
    rows.forEach((r,i)=>{series.forEach((s,j)=>{const val=r[s.key],x=left+group*(i+.5)+(j-series.length/2)*bw+bw*.1;const bh=val/max*h;svg+=`<rect x="${x}" y="${top+h-bh}" width="${bw*.8}" height="${bh}" rx="3" fill="${s.color}" tabindex="0"><title>${esc(r[labelKey])} · ${s.label}: ${unit==='Percent'?pct(val):fmt(val)}</title></rect>`;});svg+=`<text x="${left+group*(i+.5)}" y="${height-19}" text-anchor="middle">${esc(r[labelKey])}</text>`;});
    return `<div class="chart">${svg}</svg></div>`;
  }
  function overview(){
    const sales=D.markets.reduce((a,r)=>a+r.gross_sales,0),late=D.delivery.reduce((a,r)=>a+r.late,0),orders=+D.summary.orders;
    $('page-content').innerHTML=`<div class="metrics">${metric('Total orders',fmt(orders),'Distinct orders · all history')}${metric('Gross sales',compact(sales),'Source currency units')}${metric('Customers',fmt(+D.summary.customers),'Distinct customer IDs')}${metric('Late-delivery rate',pct(late/orders),`${fmt(late)} orders · includes all statuses`)}</div><div class="grid">${panel('Monthly order volume','Distinct orders by placement month · all markets','<div id="monthly-chart"></div>',select('year','Period',['All years','2015','2016','2017','2018'],state.year))}${panel('Sales by market','Gross item sales · all history',bars([...D.markets].sort((a,b)=>b.gross_sales-a.gross_sales),'gross_sales','market',compact,r=>`<span>${fmt(r.distinct_orders)} orders</span><span>${pct(r.gross_sales/sales)} of sales</span>`))}</div>${panel('Delivery at a glance','Historical delivery outcomes across all shipping modes','<div id="delivery-chart"></div>'+legend([['Late delivery',''],['Other outcomes','pale']]),'','full')}<div class="note">Explore the <strong>delivery view</strong> for shipping and regional patterns, or compare review strategies in <strong>review planning</strong>.</div>`;
    renderMonthly();
    $('year').addEventListener('change',e=>{state.year=e.target.value;renderMonthly();});
    $('delivery-chart').innerHTML=groupedBars(D.delivery.map(r=>({label:r.mode,late:r.late,other:r.orders-r.late})),[{key:'late',label:'Late delivery',color:colors.teal},{key:'other',label:'Other outcomes',color:colors.pale}]);
  }
  function renderMonthly(){const rows=D.monthly.filter(r=>state.year==='All years'||r.month.startsWith(state.year));exportRows=rows;$('monthly-chart').innerHTML=lineChart(rows,[{key:'orders',label:'Orders',color:colors.teal,area:true}]);}
  function delivery(){
    const total=D.delivery.reduce((a,r)=>a+r.orders,0),late=D.delivery.reduce((a,r)=>a+r.late,0),canceled=D.delivery.reduce((a,r)=>a+r.counts['Shipping canceled'],0);
    const regionRows=[...D.regions].map(r=>({...r,rate:r.late/r.orders})).sort((a,b)=>b.rate-a.rate);
    const modeRows=D.delivery.map(r=>({...r,rate:r.late/r.orders}));
    exportRows=regionRows;
    $('page-content').innerHTML=`<div class="metrics">${metric('Late orders',fmt(late),'Distinct orders · all history')}${metric('Late-delivery rate',pct(late/total),'Denominator includes canceled orders')}${metric('Shipping canceled',fmt(canceled),pct(canceled/total)+' of all orders')}${metric('Shipping modes',D.delivery.length,'Compared at distinct-order grain')}</div><div class="grid equal">${panel('Late rate by shipping mode','Late orders ÷ all orders within each mode',bars([...modeRows].sort((a,b)=>b.rate-a.rate),'rate','mode',pct,r=>`<span>${fmt(r.late)} late orders</span><span>${fmt(r.orders)} total orders</span>`))}${panel('Regional delivery hotspots','Eight highest late rates · all history',bars(regionRows.slice(0,8),'rate','region',pct,r=>`<span>${fmt(r.late)} late orders</span><span>${fmt(r.orders)} total orders</span>`))}</div>${panel('Delivery outcomes by shipping mode','All outcomes retained, including shipping canceled',`<div class="table-wrap"><table><thead><tr><th>Shipping mode</th><th class="num">Total orders</th><th class="num">Late</th><th class="num">On time</th><th class="num">Advance</th><th class="num">Canceled</th><th class="num">Late rate</th></tr></thead><tbody>${modeRows.map(r=>`<tr><td>${esc(r.mode)}</td><td class="num">${fmt(r.orders)}</td><td class="num">${fmt(r.late)}</td><td class="num">${fmt(r.counts['Shipping on time'])}</td><td class="num">${fmt(r.counts['Advance shipping'])}</td><td class="num">${fmt(r.counts['Shipping canceled'])}</td><td class="num">${pct(r.rate)}</td></tr>`).join('')}</tbody></table></div>`,'','full')}<div class="note">These comparisons show <strong>historical associations</strong>. Shipping mode and region are not established causes of late delivery. Regional counts come from the local cleaned export.</div>`;
  }
  function risk(){
    const r=D.risk[state.market],m=D.metrics.find(x=>x.model==='random_forest');
    $('page-content').innerHTML=`<div class="risk-filter">${select('market','Order-risk market',Object.keys(D.risk),state.market)}</div><div class="metrics">${metric('Held-out orders',fmt(r.orders),esc(state.market)+' · historical test set')}${metric('Observed late rate',pct(r.late/r.orders),`${fmt(r.late)} actual late orders`)}${metric('Average precision',m.average_precision.toFixed(3),'Overall model · all markets')}${metric('ROC AUC',m.roc_auc.toFixed(3),'Overall model · all markets')}</div><div class="grid equal">${panel('Risk groups & observed outcomes','Market filter applies · fixed probability bins','<div id="risk-chart"></div>'+legend([['All orders','pale'],['Observed late','']]))}${panel('Historical late-order projection','Eligible orders only · Jan 2017–Apr 2018','<div id="forecast-chart"></div>'+legend([['Historical',''],['Projected','blue']]),select('forecast-metric','Measure',['Late orders','Eligible orders'],state.forecastMetric==='late'?'Late orders':'Eligible orders'))}</div><div class="note warning"><strong>Historical demonstration:</strong> February–April 2018 projections start from the dataset cutoff. The selected method underperformed the last-month baseline on the final holdout and is not operationally validated. The market filter affects order risk only.</div>${panel('Highest-risk held-out orders','Top 10 by model probability · historical outcomes shown for comparison',`<div class="table-wrap"><table><thead><tr><th>Order ID</th><th>Market</th><th>Region</th><th>Shipping mode</th><th class="num">Late probability</th><th>Risk</th><th>Observed</th></tr></thead><tbody>${r.top.map(o=>`<tr><td>#${o.order_id}</td><td>${esc(o.market)}</td><td>${esc(o.order_region)}</td><td>${esc(o.shipping_mode)}</td><td class="num">${pct(o.late_probability)}</td><td><span class="tag ${o.risk_band==='High'?'high':''}">${o.risk_band}</span></td><td>${o.actual_late?'Late':'Not late'}</td></tr>`).join('')}</tbody></table></div>`,'','full')}<div class="note">Risk bins: <strong>Low ≤ 33%</strong>, <strong>Medium > 33%–66%</strong>, <strong>High > 66%</strong>. Probabilities are not guaranteed calibrated. Test orders exclude cancellations and suspected fraud retrospectively; this population differs from the overview.</div>`;
    exportRows=r.bands;
    $('risk-chart').innerHTML=groupedBars(r.bands.map(x=>({...x,label:x.band})),[{key:'orders',label:'All orders',color:colors.pale},{key:'late',label:'Observed late',color:colors.teal}],{container:'risk-chart'});
    renderForecast();
    $('market').addEventListener('change',e=>{state.market=e.target.value;risk();});
    $('forecast-metric').addEventListener('change',e=>{state.forecastMetric=e.target.value==='Late orders'?'late':'orders';renderForecast();});
  }
  function renderForecast(){
    const rows=D.forecast.filter(r=>r.month>='2017-01').map((r,i,a)=>({...r,actual:r.projected?null:r[state.forecastMetric],prediction:r.projected||a[i+1]?.projected?r[state.forecastMetric]:null}));
    $('forecast-chart').innerHTML=lineChart(rows,[{key:'actual',label:'Historical',color:colors.teal},{key:'prediction',label:'Projected',color:colors.blue,dash:true}],{unit:state.forecastMetric==='late'?'Late orders':'Eligible orders',container:'forecast-chart'});
  }
  function planning(){
    const rows=D.policies.filter(r=>r.daily_capacity===state.capacity),ranked=rows.find(r=>r.policy==='risk_ranked'),arrival=rows.find(r=>r.policy==='arrival_order');
    exportRows=rows;
    $('page-content').innerHTML=`<section class="panel planning-control"><div><h2>Set your daily review capacity</h2><p>Choose a tested scenario. Both policies use the same capacity.</p></div>${select('capacity','Orders per day',[5,10,20,100],state.capacity)}</section><div class="metrics">${metric('Orders reviewed',fmt(ranked.reviewed_orders),'Same volume under both policies')}${metric('Late orders captured',fmt(ranked.actual_late_in_reviewed),'Risk-ranked review queue')}${metric('Review precision',pct(ranked.review_precision),'Late orders ÷ reviewed orders')}${metric('Late-order capture',pct(ranked.late_capture_rate),'Share of all 6,120 test-set late orders')}</div><div class="grid equal">${panel('Review precision','Among reviewed orders, how many were actually late?','<div id="precision-chart"></div>'+legend([['Arrival order','blue'],['Risk ranked','']]))}${panel('Late-order capture','Share of all test-set late orders included in the queue','<div id="capture-chart"></div>'+legend([['Arrival order','blue'],['Risk ranked','']]))}</div>${panel('Same capacity. Different priorities.',`${state.capacity} reviews/day · historical test-set simulation`,`<div class="table-wrap"><table><thead><tr><th>Review policy</th><th class="num">Reviewed</th><th class="num">Actual late captured</th><th class="num">Precision</th><th class="num">Capture rate</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${r.policy==='risk_ranked'?'Risk ranked':'Arrival order'}</td><td class="num">${fmt(r.reviewed_orders)}</td><td class="num">${fmt(r.actual_late_in_reviewed)}</td><td class="num">${pct(r.review_precision)}</td><td class="num">${pct(r.late_capture_rate)}</td></tr>`).join('')}</tbody></table></div><div class="callout"><span>Additional historically late orders in the risk-ranked queue at equal review volume</span><b>+${fmt(ranked.actual_late_in_reviewed-arrival.actual_late_in_reviewed)}</b></div>`,'','full')}<div class="note"><strong>Review prioritization, not measured prevention.</strong> Captured late orders are orders selected for review. This simulation does not estimate delays prevented, intervention effectiveness, or financial savings. At 100 reviews/day, both policies review the entire test population.</div>`;
    const chartRows=D.policies.filter(r=>r.policy==='arrival_order').map(r=>{const risk=D.policies.find(x=>x.policy==='risk_ranked'&&x.daily_capacity===r.daily_capacity);return {label:String(r.daily_capacity),arrivalPrecision:r.review_precision,riskPrecision:risk.review_precision,arrivalCapture:r.late_capture_rate,riskCapture:risk.late_capture_rate};});
    $('precision-chart').innerHTML=groupedBars(chartRows,[{key:'arrivalPrecision',label:'Arrival order',color:colors.blue},{key:'riskPrecision',label:'Risk ranked',color:colors.teal}],{unit:'Percent',max:1,container:'precision-chart'});
    $('capture-chart').innerHTML=groupedBars(chartRows,[{key:'arrivalCapture',label:'Arrival order',color:colors.blue},{key:'riskCapture',label:'Risk ranked',color:colors.teal}],{unit:'Percent',max:1,container:'capture-chart'});
    document.querySelectorAll('#precision-chart svg,#capture-chart svg').forEach(svg=>svg.setAttribute('aria-label','Daily capacity: 5, 10, 20, and 100 orders. '+svg.getAttribute('aria-label')));
    $('precision-chart').insertAdjacentHTML('beforeend','<div class="panel-subtitle">Daily capacity · orders per day · all tested scenarios</div>');
    $('capture-chart').insertAdjacentHTML('beforeend','<div class="panel-subtitle">Daily capacity · orders per day · all tested scenarios</div>');
    $('capacity').addEventListener('change',e=>{state.capacity=Number(e.target.value);planning();});
  }
  const pages={overview,delivery,risk,planning};
  function render(){const key=location.hash.slice(1);state.page=pages[key]?key:'overview';const [name,eyebrow,title,sub]=metadata[state.page];$('breadcrumb').textContent=name;$('eyebrow').textContent=eyebrow;$('page-title').textContent=title;$('subtitle').textContent=sub;document.title=name+' · Supply Chain Insights';document.querySelectorAll('nav a').forEach(a=>{a.classList.toggle('active',a.dataset.page===state.page);if(a.dataset.page===state.page)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});pages[state.page]();}
  $('source-details').innerHTML=`<p>Overview and delivery: outputs/understanding. Regions: local cleaned CSV, grouped by distinct order ID. Currency is unverified; sales are shown in source units.</p><p>Risk run: ${esc(D.sources.predictive)}. Forecast run: ${esc(D.sources.forecast)}. Review scenarios use the selected risk run. Data is a fixed snapshot and is not connected to a live database.</p><p>Overview: all 65,752 orders. Risk and review planning: 10,609 eligible held-out orders with 6,120 late outcomes. Forecast: monthly eligible orders. These populations are intentionally separate.</p>`;
  $('export').addEventListener('click',()=>{if(!exportRows.length)return;const keys=Object.keys(exportRows[0]);const csv=[keys,...exportRows.map(r=>keys.map(k=>r[k]))].map(row=>row.map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')).join('\r\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8;'}));const a=document.createElement('a');a.href=url;a.download=`supply-chain-${state.page}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
  window.addEventListener('hashchange',render);
  let timer;window.addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(render,150);});
  render();
})();
