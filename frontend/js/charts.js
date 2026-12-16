const CHART_REG=new Map();let chartSeq=0;
const chartRO=new ResizeObserver(es=>es.forEach(e=>{
  const el=e.target,w=Math.round(el.clientWidth);
  if(!w||el._w===w)return;el._w=w;
  const r=CHART_REG.get(el.dataset.ch);if(r)el.innerHTML=r(w);
}));
function chartHost(render,height){
  const id='ch'+(++chartSeq);CHART_REG.set(id,render);
  return `<div class="chart-host" data-ch="${id}" style="min-height:${height}px"></div>`;
}
new MutationObserver(recs=>{
  recs.forEach(r=>r.removedNodes.forEach(n=>{if(n.querySelectorAll)[...(n.matches?.('.chart-host')?[n]:[]),...n.querySelectorAll('.chart-host')].forEach(el=>{chartRO.unobserve(el);CHART_REG.delete(el.dataset.ch)})}));
  document.querySelectorAll('.chart-host:not([data-obs])').forEach(el=>{el.dataset.obs=1;chartRO.observe(el)});
}).observe(document.documentElement,{childList:true,subtree:true});

const CH_COL={ok:'var(--ok)',bad:'var(--bad)',warn:'var(--warn)',info:'var(--info)',mute:'#9aa3b5',lamp:'var(--lamp)'};

function barChart(rows,series,{height=220,unit='',fmtVal=v=>num(v,1)}={}){
  if(!rows.length)return emptyState('activity','Немає даних за період');
  const legend=series.length>1?`<div class="chart-legend">${series.map(s=>`<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`:'';
  return chartHost(W=>barSvg(W,rows,series,{height,unit,fmtVal}),height)+legend;
}
function barSvg(W,rows,series,{height,unit,fmtVal}){
  const H=height,pl=44,pr=8,pt=10,pb=26;
  const totals=rows.map(r=>r.values.reduce((a,b)=>a+(+b||0),0));
  const max=niceMax(Math.max(...totals,0));
  const step=(W-pl-pr)/rows.length,bw=Math.max(4,Math.min(36,step*0.62));
  const y=v=>pt+(H-pt-pb)*(1-v/max);
  const ticks=[0,.2,.4,.6,.8,1].map(t=>t*max);
  const every=Math.ceil(rows.length/Math.max(2,Math.floor((W-pl)/46)));
  let g=ticks.map(t=>`<line class="grid-l" x1="${pl}" x2="${W-pr}" y1="${y(t)}" y2="${y(t)}"/><text x="${pl-6}" y="${y(t)+4}" text-anchor="end">${esc(shortNum(t))}</text>`).join('');
  rows.forEach((r,i)=>{
    const x=pl+step*i+(step-bw)/2;let acc=0;
    const tip=`${r.label}\n`+series.map((s,k)=>`${s.name}: ${fmtVal(r.values[k])}${unit?' '+unit:''}`).join('\n');
    let segs='';
    r.values.forEach((v,k)=>{
      v=+v||0;if(v<=0)return;
      const y1=y(acc+v),y0=y(acc);acc+=v;
      const h=Math.max(0,y0-y1-(k>0?2:0));
      const top=k===r.values.length-1||r.values.slice(k+1).every(x=>!(+x>0));
      segs+=top?`<path d="${roundTop(x,y1,bw,h,Math.min(4,bw/2,h))}" fill="${series[k].color}"/>`
               :`<rect x="${x}" y="${y1+(k>0?0:0)}" width="${bw}" height="${h}" fill="${series[k].color}"/>`;
    });
    g+=`<g class="bar-g"><rect x="${pl+step*i}" y="${pt}" width="${step}" height="${H-pt-pb}" fill="transparent"><title>${esc(tip)}</title></rect>${segs}</g>`;
    if(i%every===0)g+=`<text x="${x+bw/2}" y="${H-8}" text-anchor="middle">${esc(r.short||r.label)}</text>`;
  });
  g+=`<line x1="${pl}" x2="${W-pr}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line)"/>`;
  return `<svg class="chart bar-chart" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img">${g}</svg>`;
}
const roundTop=(x,y,w,h,r)=>`M${x},${y+h}V${y+r}Q${x},${y} ${x+r},${y}H${x+w-r}Q${x+w},${y} ${x+w},${y+r}V${y+h}Z`;
function niceMax(v){if(v<=0)return 1;const p=10**Math.floor(Math.log10(v)),n=v/p;return (n<=1?1:n<=2?2:n<=2.5?2.5:n<=5?5:10)*p}
const shortNum=v=>v>=1e6?num(v/1e6,1)+'M':v>=1e3?num(v/1e3,1)+'k':num(v,v<10?1:0);

function donutChart(segs,{center='',sub='',size=150}={}){
  const total=segs.reduce((a,s)=>a+s.value,0);
  const R=size/2,r=R-16,C=2*Math.PI*r;
  let off=0;
  const arcs=total?segs.filter(s=>s.value>0).map(s=>{
    const len=C*s.value/total,gap=segs.filter(x=>x.value>0).length>1?2:0;
    const a=`<circle cx="${R}" cy="${R}" r="${r}" fill="none" stroke="${s.color}" stroke-width="16" stroke-dasharray="${Math.max(0,len-gap)} ${C}" stroke-dashoffset="${-off}" transform="rotate(-90 ${R} ${R})"><title>${esc(s.label)}: ${s.value}</title></circle>`;
    off+=len;return a;
  }).join(''):`<circle cx="${R}" cy="${R}" r="${r}" fill="none" stroke="var(--line)" stroke-width="16"/>`;
  return `<div class="donut-wrap">
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img">${arcs}
      <text x="${R}" y="${R+2}" text-anchor="middle" style="font-size:24px;font-weight:700;fill:var(--ink)">${esc(center)}</text>
      <text x="${R}" y="${R+20}" text-anchor="middle" style="font-size:11px;fill:var(--mute)">${esc(sub)}</text></svg>
    <div class="donut-legend">${segs.map((s,i)=>`<div ${s.onclick?`style="cursor:pointer" data-dl="${i}"`:''}><i style="background:${s.color}"></i>${esc(s.label)}<b>${s.value}</b><span class="mut small" style="min-width:38px;text-align:right">${total?Math.round(s.value/total*100):0}%</span></div>`).join('')}</div>
  </div>`;
}
function bindDonut(root,segs){root.querySelectorAll('[data-dl]').forEach(el=>el.onclick=()=>segs[+el.dataset.dl].onclick())}

function hBars(items,{max}={}){
  const m=max||Math.max(1,...items.map(i=>i.value));
  return `<div class="bars-h">${items.map(i=>`<div class="row"><span class="nowrap" style="overflow:hidden;text-overflow:ellipsis">${esc(i.label)}</span><span class="track"><i style="width:${(i.value/m*100).toFixed(1)}%;background:${i.color||'var(--info)'}"></i></span><b class="num" style="text-align:right">${num(i.value)}</b></div>`).join('')}</div>`;
}

function lineChart(labels,series,{height=140,unit=''}={}){
  if(labels.length<2)return '';
  return chartHost(W=>lineSvg(W,labels,series,{height,unit}),height)+`<div class="chart-legend">${series.map(s=>`<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`;
}
function lineSvg(W,labels,series,{height,unit}){
  const H=height,pl=40,pr=8,pt=8,pb=20;
  const all=series.flatMap(s=>s.values.filter(v=>v!=null).map(Number));
  let lo=Math.min(...all),hi=Math.max(...all);if(lo===hi){lo-=1;hi+=1}
  const pad=(hi-lo)*.1;lo-=pad;hi+=pad;
  const x=i=>pl+(W-pl-pr)*i/(labels.length-1),y=v=>pt+(H-pt-pb)*(1-(v-lo)/(hi-lo));
  const ticks=[lo,(lo+hi)/2,hi];
  let g=ticks.map(t=>`<line class="grid-l" x1="${pl}" x2="${W-pr}" y1="${y(t)}" y2="${y(t)}"/><text x="${pl-6}" y="${y(t)+4}" text-anchor="end">${esc(num(t,0))}</text>`).join('');
  series.forEach(s=>{
    const pts=s.values.map((v,i)=>v==null?null:`${x(i).toFixed(1)},${y(v).toFixed(1)}`).filter(Boolean).join(' ');
    g+=`<polyline fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" points="${pts}"/>`;
  });
  labels.forEach((l,i)=>{
    const tip=`${l}\n`+series.map(s=>`${s.name}: ${num(s.values[i],1)}${unit?' '+unit:''}`).join('\n');
    g+=`<rect x="${x(i)-(W-pl-pr)/labels.length/2}" y="${pt}" width="${(W-pl-pr)/labels.length}" height="${H-pt-pb}" fill="transparent"><title>${esc(tip)}</title></rect>`;
  });
  return `<svg class="chart" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${g}</svg>`;
}
