/* 勳章獎勵的主卡和走勢線：集滿一套換上，或在今日頁試用、在獎勵視窗預覽。由 medal-rewards.js 載入。
   背景是先算好的影片 (scripts/medal_scenes/bake.js)，走勢線和碎片照真實資料即時畫。
   時間表 T0、T1、X0、X1、LIVE 要和 bake.js 一致，光走到哪、世界才會長到哪。 */
(function(){
'use strict';
if(window.MedalScene)return;
const V='1',DIR='/static/medal-scenes/',X0=.067,X1=.812,LIVE=12.2,IDLE=60000;
const TAU=Math.PI*2,T0=1.25,T1=5.6,TB=T1+.42,cl=v=>Math.max(0,Math.min(1,v)),io=v=>(v=cl(v),v*v*(3-2*v)),ez=v=>1-Math.pow(1-cl(v),3),rnd=i=>{const v=Math.sin(i*127.1+311.7)*43758.5453;return v-Math.floor(v)};
const still=matchMedia('(prefers-reduced-motion: reduce)');
// 每一套：小標、亮起來的字色和光色、下半部壓暗多少 (字才看得清楚)
const LOOK={forest:['抱得住','#e4ffb0','190,240,110',.25],onyx:['贏大盤','#ffe2a6','255,190,80',.42],city:['排行榜','#ffc4ec','255,90,200',.25],snow:['守得穩','#dff5ff','130,210,255',.34],dawn:['衝上去','#ffd9a0','255,120,40',.24],sea:['賣得好','#d2fbff','80,220,235',.10],rain:['不硬凹','#fff','200,190,255',.24],mint:['存大錢','#ffeab0','255,195,80',.40]};

/* ---------- 走勢線 ---------- */
// 光點先畫成小圖再貼，每一格不用重做漸層。
const dots={};
function glow(x,px,py,r,rgb,a){if(a<=.01||r<=0)return;let c=dots[rgb];if(!c){c=dots[rgb]=document.createElement('canvas');c.width=c.height=96;const p=c.getContext('2d'),g=p.createRadialGradient(48,48,0,48,48,48);g.addColorStop(0,`rgba(${rgb},1)`);g.addColorStop(.35,`rgba(${rgb},.35)`);g.addColorStop(1,`rgba(${rgb},0)`);p.fillStyle=g;p.fillRect(0,0,96,96);}const was=x.globalAlpha;x.globalAlpha=was*Math.min(1,a);x.drawImage(c,px-r,py-r,r*2,r*2);x.globalAlpha=was;}
const SETS={stardust:{a:'170,255,120',b:'255,250,205',c:['#d9ff9a','#fff3b0','#9df07a']},bolt:{a:'90,160,255',b:'240,248,255',c:['#fff','#9fd0ff','#ffd98a']},neon:{a:'255,80,190',b:'255,240,255',c:['#ff63c4','#55d8ff','#fff']},ice:{a:'120,210,255',b:'240,252,255',c:['#fff','#bfeaff','#8fd6f7']},fire:{a:'255,100,30',b:'255,244,200',c:['#ffd27a','#ff8a3c','#ff5a1c']},water:{a:'70,220,235',b:'225,255,255',c:['#d7fbff','#7fe6f2','#fff']},rainbow:{a:'190,205,255',b:'255,255,255',c:['#ff7f86','#ffb765','#ffec86','#86e2a4','#78b9ff','#b797ff']},gold:{a:'255,185,60',b:'255,250,225',c:['#ffe08a','#fff3c4','#e0a02e']}};
function ring(x,px,py,r,c,a,w,sy){if(a<=.01)return;x.save();x.translate(px,py);x.scale(1,sy||1);x.globalAlpha=a;x.strokeStyle=c;x.lineWidth=w;x.beginPath();x.arc(0,0,r,0,TAU);x.stroke();x.restore();}
function star(x,r,n,k){x.beginPath();for(let i=0;i<n*2;i++){const q=i*Math.PI/n,e=i%2?r*k:r;x.lineTo(Math.sin(q)*e,-Math.cos(q)*e);}x.closePath();x.fill();}
// 每一種線有自己的碎片：葉子、電花、方塊光、雪花、火星、氣泡、水珠、金幣
function bit(x,k,px,py,s,a,rot,col){if(a<=.02)return;x.save();x.translate(px,py);x.globalAlpha=Math.min(1,a);x.fillStyle=x.strokeStyle=col;
 if(k==='stardust'){x.rotate(rot);x.scale(1,.35+.65*Math.abs(Math.cos(rot*1.7)));x.beginPath();x.moveTo(0,-s*1.5);x.quadraticCurveTo(s*1.1,-s*.2,0,s*1.5);x.quadraticCurveTo(-s*1.1,-s*.2,0,-s*1.5);x.fill();}
 else if(k==='bolt'){x.rotate(rot);x.lineWidth=1.1;x.beginPath();x.moveTo(-s*2,0);x.lineTo(-s*.5,-s*.7);x.lineTo(s*.4,s*.6);x.lineTo(s*2,-s*.1);x.stroke();}
 else if(k==='neon'){x.rotate(Math.PI/4+rot*.2);x.fillRect(-s*.8,-s*.8,s*1.6,s*1.6);}
 else if(k==='ice'){x.rotate(rot*.4);x.lineWidth=.9;x.beginPath();for(let i=0;i<6;i++){const c=Math.cos(i*TAU/6),d=Math.sin(i*TAU/6);x.moveTo(0,0);x.lineTo(c*s*1.7,d*s*1.7);x.moveTo(c*s-d*s*.5,d*s+c*s*.5);x.lineTo(c*s*.75,d*s*.75);x.lineTo(c*s+d*s*.5,d*s-c*s*.5);}x.stroke();}
 else if(k==='water'){x.lineWidth=.9;x.beginPath();x.arc(0,0,s*1.25,0,TAU);x.stroke();x.beginPath();x.arc(-s*.4,-s*.4,s*.3,0,TAU);x.fill();}
 else if(k==='gold'){const w=Math.cos(rot*2.2);x.rotate(.3);x.scale(Math.max(.12,Math.abs(w)),1);x.fillStyle='#8a5508';x.beginPath();x.arc(.5,.5,s*1.5,0,TAU);x.fill();x.fillStyle=w>.7?'#fffbe0':col;x.beginPath();x.arc(0,0,s*1.4,0,TAU);x.fill();x.strokeStyle='rgba(120,70,5,.55)';x.lineWidth=.6;x.beginPath();x.arc(0,0,s*.9,0,TAU);x.stroke();}
 else if(k==='rainbow'){x.beginPath();x.moveTo(0,-s*1.9);x.bezierCurveTo(s*.5,-s*.6,s*1.1,0,s*.95,s*.5);x.arc(0,s*.45,s*.95,0,Math.PI);x.bezierCurveTo(-s*1.1,0,-s*.5,-s*.6,0,-s*1.9);x.fill();}
 else {x.beginPath();x.arc(0,0,s*.8,0,TAU);x.fill();}
 x.restore();}
function zig(x,a,b,seed,amp,w,col,al){x.globalAlpha=al;x.strokeStyle=col;x.lineWidth=w;x.beginPath();x.moveTo(a.x,a.y);const n=13,dx=b.x-a.x,dy=b.y-a.y,l=Math.hypot(dx,dy)||1;for(let i=1;i<n;i++){const k=i/n,j=(rnd(seed+i*3.1)-.5)*amp*Math.sin(k*Math.PI);x.lineTo(a.x+dx*k-dy/l*j,a.y+dy*k+dx/l*j);}x.lineTo(b.x,b.y);x.stroke();x.globalAlpha=1;}
const ENTER={
 stardust(x,o,t,W,S){for(let i=0;i<9;i++){const k=cl((t-.05-i*.03)/(1.1)),e=io(k),r=(1-e)*(70+rnd(i)*150),a=rnd(i+4)*TAU+e*5;for(let j=0;j<7;j++){const e2=io(cl(k-j*.018)),r2=(1-e2)*(70+rnd(i)*150),a2=rnd(i+4)*TAU+e2*5;glow(x,o.x+90*(1-e2)+Math.cos(a2)*r2,o.y+Math.sin(a2)*r2*.7,(j?3:9),j?S.a:S.b,Math.min(1,k*6)*(j?.35*(1-j/7):.9));}}},
 bolt(x,o,t,W){[[.42,.09,.5],[.72,.10,.7],[.98,.27,1]].forEach((q,n)=>{const k=(t-q[0])/q[1];if(k<0||k>1)return;const f=(1-k)*q[2],b=Math.floor(t*30);zig(x,{x:W*(.25+.12*n),y:-10},o,n*9+b%3,52,5,'rgba(90,160,255,.5)',f*.8);zig(x,{x:W*(.25+.12*n),y:-10},o,n*9+b%3,52,1.8,'#fff',f);glow(x,o.x,o.y,90*q[2],'140,190,255',f);});},
 neon(x,o,t,W){[['255,80,190',-1],['80,215,255',1]].forEach(q=>{const k=cl((t-.2)/1.02),at=v=>({x:o.x+(1-v)*W*.95,y:o.y+q[1]*Math.sin(v*Math.PI)*88});for(let j=0;j<26;j++){const v=io(k)-j*.012;if(v<0)break;const p=at(v),n=at(Math.max(0,v-.014));x.strokeStyle=`rgba(${q[0]},${(1-j/26)*.8})`;x.lineWidth=4*(1-j/26)+.5;x.beginPath();x.moveTo(p.x,p.y);x.lineTo(n.x,n.y);x.stroke();}const p=at(io(k));glow(x,p.x,p.y,22,q[0],.8);glow(x,p.x,p.y,6,'255,255,255',1);});},
 ice(x,o,t,W,S){const k=cl((t-.1)/1.12),e=k*k,px=o.x+60*(1-e)+Math.sin(k*7)*14*(1-k),py=-30+(o.y+30)*e;glow(x,px,py,46,S.a,.55);bit(x,'ice',px,py,13-5*k,1,k*9,'#fff');for(let i=0;i<22;i++){const q=e-rnd(i)*.35;if(q<0)continue;bit(x,'ice',o.x+60*(1-q)+(rnd(i+5)-.5)*40,-30+(o.y+30)*q,1.6,(1-(e-q)/.35)*.8,i,'#cdeeff');}},
 fire(x,o,t,W,S){const k=cl((t-.12)/1.1),e=k*k*(1.6-.6*k),at=v=>({x:W*1.05+(o.x-W*1.05)*v,y:-24+(o.y+24)*(v*.7+v*v*.3)});for(let i=0;i<54;i++){const q=e-i*.0075;if(q<0)break;const p=at(q),a=1-i/54;glow(x,p.x+(rnd(i+Math.floor(t*30))-.5)*9*(1-a),p.y+(rnd(i+9)-.6)*8*(1-a),3+15*a*a,a>.6?'255,205,110':'255,90,25',a*a*.75);}for(let i=0;i<34;i++){const q=e-rnd(i)*.4;if(q<0)continue;const p=at(q),a=(e-q)/.4;glow(x,p.x+(rnd(i+4)-.5)*34*a,p.y+(rnd(i+8)-.6)*34*a,1.6+1.5*(1-a),'255,150,60',1-a);}const p=at(e);glow(x,p.x,p.y,40,'255,130,45',.9);glow(x,p.x,p.y,12,'255,250,220',1);},
 water(x,o,t,W,S){const k=cl((t-.15)/1.07),e=k*k,y=-20+(o.y+20)*e;glow(x,o.x,y,34,S.a,.7);x.globalCompositeOperation='source-over';bit(x,'rainbow',o.x,y,8,1,0,'#d9fbff');x.globalCompositeOperation='lighter';glow(x,o.x-2,y,5,'255,255,255',.9);for(let i=0;i<12;i++)bit(x,'water',o.x+(rnd(i)-.5)*26,y-14-rnd(i+3)*70*k,1.2+rnd(i+6)*2,.7*k,0,'#c9f8ff');},
 rainbow(x,o,t,W,S){for(let i=0;i<26;i++){const k=((t*1.3+rnd(i)))%1,pull=io((t-.2)/1.),px=o.x+(rnd(i+3)-.15)*190*(1-pull),y=-20+(o.y+20)*k*k;x.strokeStyle=`rgba(215,228,255,${.65*k*cl(t*5)})`;x.lineWidth=1.2;x.beginPath();x.moveTo(px,y);x.lineTo(px+1.5,y-26*k);x.stroke();}glow(x,o.x,o.y,40*io(t/1.2),S.a,.8*io(t/1.2));},
 gold(x,o,t){const k=cl((t-.12)/1.1),v=k<.72?Math.pow(k/.72,2):1-Math.sin((k-.72)/.28*Math.PI)*.16,y=-24+(o.y+24-9)*v;glow(x,o.x+2,y,44,'255,190,70',.6);x.globalCompositeOperation='source-over';bit(x,'gold',o.x+2,y,8.5,1,k*9,'#f5c451');x.globalCompositeOperation='lighter';if(k>.72){const q=(k-.72)/.28;ring(x,o.x,o.y,q*60,'#ffe08a',(1-q)*.8,1.6,.5);}}
};
function trace(x,L,a,b,dy){x.beginPath();for(let i=a;i<=b;i++)i===a?x.moveTo(L[i].x,L[i].y+dy):x.lineTo(L[i].x,L[i].y+dy);}
const lineShow=kind=>{const S=SETS[kind],eff=RewardFx.line(kind),C=S.c;
 const reach=(L,t)=>{const p=cl((t-T0)/(T1-T0)),s=.45*p+.55*io(p),X=L[0].x+(L[L.length-1].x-L[0].x)*s;if(s>=1)return L.length-1;let i=0;while(i<L.length-1&&L[i].x<X)i++;return i;};
 const G=kind==='fire'?-1:kind==='water'?-.9:kind==='stardust'||kind==='ice'?.35:1;// 碎片往上飄還是往下掉
 return (x,L,t,W,H)=>{const N=L.length,o=L[0],end=L[N-1];
  if(t<T0){x.globalCompositeOperation='lighter';ENTER[kind](x,o,t,W,S);x.globalAlpha=1;x.globalCompositeOperation='source-over';return;}
  const at=reach(L,t),head=L[at];x.save();x.beginPath();
  if(kind==='rainbow'){ // 雨裡是一條銀線；放晴那一刻，彩虹從終點往回染上去
   const k=io((t-TB)/1.1),cut=end.x+16-(end.x-o.x+40)*k;x.save();x.beginPath();x.rect(0,0,Math.min(cut,head.x+1),H);x.clip();trace(x,L,0,N-1,0);x.strokeStyle='rgba(150,180,235,.25)';x.lineWidth=9;x.stroke();x.strokeStyle='#3b4a72';x.lineWidth=4.8;x.stroke();x.strokeStyle='#e8eefc';x.lineWidth=3;x.stroke();x.restore();x.beginPath();if(t>TB)x.rect(cut,0,W,H);else x.rect(0,0,0,0);
  }else x.rect(0,0,t<T1?head.x+1:W,H);x.clip();eff(x,L,t<T1?1.21+(t-T0)*.001:1.21+Math.max(0,t-TB-1.4));x.restore();
  x.globalCompositeOperation='lighter';let k=t-T0,i,a,r;
  if(k<1){glow(x,o.x,o.y,140*(.5+ez(k)*.5),S.a,Math.pow(1-k,2)*.9);ring(x,o.x,o.y,5+ez(k)*110,`rgb(${S.b})`,Math.pow(1-k,2)*.7,2*(1-k)+.3,kind==='water'||kind==='gold'?.42:1);if(kind==='water')ring(x,o.x,o.y,3+ez(k)*66,`rgb(${S.b})`,Math.pow(1-k,2)*.7,1.4,.42);
   for(i=0;i<34;i++){a=rnd(i+3)*TAU;r=ez(k)*(18+rnd(i)*80);bit(x,kind,o.x+Math.cos(a)*r,o.y+Math.sin(a)*r+34*G*k*k,1.2+2*rnd(i+6),(1-k)*.95,a+k*5,C[i%C.length]);}}
  if(t<T1+.25){k=t<T1?1:1-(t-T1)/.25;
   for(i=Math.max(1,at-62);i<=at;i++){a=1-(at-i)/62;x.strokeStyle=`rgba(${S.b},${a*a*.8*k})`;x.lineWidth=1.4+3.4*a;x.beginPath();x.moveTo(L[i-1].x,L[i-1].y);x.lineTo(L[i].x,L[i].y);x.stroke();}
   glow(x,head.x,head.y,38,S.a,.8*k);glow(x,head.x,head.y,11,S.b,k);r=24+5*Math.sin(t*23);x.fillStyle=`rgba(${S.b},${.8*k})`;x.fillRect(head.x-r,head.y-.4,r*2,.8);x.fillRect(head.x-.4,head.y-r*.6,.8,r*1.2);
   if(kind==='bolt')for(i=0;i<3;i++){const b=Math.floor(t*15)+i*7,q=L[Math.max(0,at-20-Math.floor(rnd(b)*70))];zig(x,head,{x:q.x+(rnd(b+2)-.5)*10,y:q.y+(rnd(b+4)-.5)*34},b,16,1,'#d5e9ff',.75*k);}
   for(i=0;i<46;i++){const q=t-((t*.8+rnd(i))%1)*1.25;if(q<T0||q>T1)continue;a=(t-q)/1.25;const p=L[reach(L,q)];bit(x,kind,p.x+(rnd(i+9)-.5)*36*a+Math.sin(a*6+i)*3,p.y+(rnd(i+40)-.5)*20*a+38*G*a*a,1+1.7*rnd(i+2),(1-a)*k*.95,i+a*6,C[i%C.length]);}}
  if(t>T1-.05&&t<TB){k=cl((t-T1+.05)/.45);for(i=0;i<40;i++){a=rnd(i+7)*TAU+k;r=(1-k*k)*(36+rnd(i+2)*100);bit(x,kind,end.x+Math.cos(a)*r,end.y+Math.sin(a)*r,1+1.4*rnd(i),k,a+k*4,C[i%C.length]);}glow(x,end.x,end.y,10+34*k,S.a,k);}
  if(t>TB&&t<TB+3){const tb=t-TB;[0,.18].forEach((d,n)=>{const v=(tb-d)/1.6;if(v>0&&v<1)ring(x,end.x,end.y,6+ez(v)*(360-n*90),kind==='rainbow'?C[n*3]:`rgb(${S.b})`,Math.pow(1-v,2)*(.45-n*.14),1.2);});glow(x,end.x,end.y,210*(.4+.6*ez(tb*2)),S.a,Math.exp(-tb*3.2)*.85);
   if(kind==='bolt')for(i=0;i<9;i++){k=tb*2.2-rnd(i)*.6;if(k<0||k>1)continue;a=i/9*TAU+rnd(i);zig(x,end,{x:end.x+Math.cos(a)*(60+80*rnd(i+3)),y:end.y+Math.sin(a)*(50+70*rnd(i+5))},i*5+Math.floor(t*20),24,1.4,'#eaf4ff',1-k);}
   for(i=0;i<74;i++){k=tb/(1.1+rnd(i)*1.5);if(k>1)continue;a=rnd(i+7)*TAU;r=ez(k)*(26+rnd(i+2)*150);bit(x,kind,end.x+Math.cos(a)*r,end.y+Math.sin(a)*r+58*G*k*k,1.3+2.6*rnd(i+5),1-k,a+k*7,C[i%C.length]);}
   const f=Math.exp(-tb*1.5);trace(x,L,0,N-1,0);x.lineWidth=15;x.strokeStyle=`rgba(${S.a},${.24*f})`;x.stroke();x.lineWidth=4.4;x.strokeStyle=`rgba(${S.b},${.85*f})`;x.stroke();}
  if(t>T1){glow(x,end.x,end.y,24,S.a,.5+.18*Math.sin(t*3.2));k=(t-TB-1.4)/2.3;if(k>0){k=(k%1)*1.35;i=Math.round(k*(N-1));for(let j=Math.max(1,i-80);j<=i&&j<N;j++){a=1-(i-j)/80;x.strokeStyle=`rgba(${S.b},${a*a*.6})`;x.lineWidth=1.2+3*a;x.beginPath();x.moveTo(L[j-1].x,L[j-1].y);x.lineTo(L[j].x,L[j].y);x.stroke();}if(k<1){glow(x,L[i].x,L[i].y,18,S.a,.7);glow(x,L[i].x,L[i].y,5,'255,255,255',.95);}
    for(let j=0;j<16;j++){const q=k-rnd(j)*.22;if(q<0||q>1)continue;a=(k-q)/.22;const p=L[Math.round(q*(N-1))];bit(x,kind,p.x+(rnd(j+9)-.5)*20*a,p.y+(rnd(j+4)-.5)*12*a+16*G*a*a,.9+1.2*rnd(j+2),(1-a)*.85,j+a*5,C[j%C.length]);}}}
  x.globalAlpha=1;x.globalCompositeOperation='source-over';};};

/* ---------- 背景影片 ---------- */
// 整支抓下來再播：之後每次進今日頁都用手上這份，不會重複下載 (Safari 直接播網址會一直重抓)。
const files={};
function file(name){if(!files[name])files[name]=fetch(DIR+name+'.mp4?v='+V).then(r=>{if(!r.ok)throw new Error(r.status);return r.blob();}).then(b=>URL.createObjectURL(b.type==='video/mp4'?b:new Blob([b],{type:'video/mp4'}))).catch(e=>{files[name]=null;throw e;});return files[name];}

/* want: {bg, line, intro}。bg 和 line 可以混搭，也可以只有一種；intro 才從頭演。 */
function mount(card,points,want){
  const look=LOOK[want.bg],bg=look&&want.bg,intro=want.intro&&!still.matches,line=want.line&&!still.matches?lineShow(want.line):null,videos={};
  let stage=null,fx=null,tag=null,mode=bg?'wait':'intro',t=intro?0:LIVE,raf=0,before=0,drawn=0,tries=0,tried=0,touched=performance.now(),seen=true,dead=false,w=0,h=0,path=null;
  if(bg){
    stage=document.createElement('div');stage.className='ms-stage';stage.setAttribute('aria-hidden','true');stage.style.setProperty('--v',look[3]);
    stage.innerHTML=`<img alt="" src="${DIR}${bg}-${intro?'night':'day'}.webp?v=${V}"><i></i>`;
    card.classList.add('mr-bg','ms-on');card.prepend(stage);
    tag=document.createElement('span');tag.className='ms-tag';tag.textContent=look[0];tag.style.setProperty('--ink',look[1]);tag.style.setProperty('--rgb',look[2]);card.append(tag);
  }
  if(line){fx=document.createElement('canvas');fx.className='mr-fx';fx.setAttribute('aria-hidden','true');card.classList.add('mr-line');card.append(fx);}
  function place(){
    if(!tag)return;
    const box=card.getBoundingClientRect(),eye=card.querySelector('.hv2-eye svg:not([hidden])'),chip=card.querySelector('.duel-chip'),dates=card.querySelector('.duel-dates'),k=box.width/card.offsetWidth||1,wide=tag.offsetWidth,tall=tag.offsetHeight;
    let e=eye&&eye.getBoundingClientRect();if(e&&!e.width){e=card.querySelector('.hv2-eye').getBoundingClientRect();e={right:e.right-12,top:e.top,height:e.height};}
    const c=chip&&chip.getBoundingClientRect();
    // 平常放在眼睛右邊；右邊的「贏大盤」太長就改放在日期那一行中間。
    if(e&&c&&(c.left-e.right)/k>=wide+14){tag.style.left=(e.right-box.left)/k+8+'px';tag.style.top=(e.top+e.height/2-box.top)/k-tall/2+'px';}
    else if(dates){const d=dates.getBoundingClientRect();tag.style.left=(card.offsetWidth-wide)/2+'px';tag.style.top=(d.top+d.height/2-box.top)/k-tall/2+'px';}
    else return;
    tag.classList.add('is-on');
  }
  // 兩條線中間那片顏色調淡，背景才看得清楚。寫在元素上：樣式表裡的分層蓋不過去。
  function soften(){const now=card.querySelector('.duel-me');if(now===path)return;path=now;if(bg)card.querySelectorAll('path.duel-win,path.duel-lose,path.duel-glow').forEach(el=>el.style.setProperty('opacity',el.classList.contains('duel-glow')?'0':'.09','important'));}

  function video(name){const v=document.createElement('video');v.muted=v.defaultMuted=true;v.playsInline=true;v.setAttribute('muted','');v.setAttribute('playsinline','');v.setAttribute('disableremoteplayback','');v.preload='auto';stage.insertBefore(v,stage.lastChild);v.ready=file(bg+'-'+name).then(src=>{if(!dead&&v.isConnected)v.src=src;});return v;}
  // 回傳 false：這支手機現在不給自動播放 (省電模式)，或檔案抓不到。
  function play(v){return v.ready.then(()=>{if(!dead&&v.src)return v.play();}).then(()=>true,()=>false);}
  function free(v){v.pause();v.removeAttribute('src');v.load();v.remove();}
  function roll(on){const v=mode==='live'?videos.loop:videos.intro;if(!v)return;if(on){if(v.paused&&!v.ended)play(v);}else v.pause();}
  function live(){
    if(dead||mode==='live')return;
    mode='live';t=Math.max(t,LIVE);if(!bg)return;
    tag.classList.add('is-lit');stage.querySelector('img').src=`${DIR}${bg}-day.webp?v=${V}`;
    // 循環段真的在播了才收掉開場那段，中間不會閃。
    play(videos.loop).then(()=>setTimeout(()=>{if(videos.intro){free(videos.intro);videos.intro=null;}},180));
    wake();
  }
  const watch=window.IntersectionObserver&&new IntersectionObserver(e=>{seen=e[e.length-1].isIntersecting;if(seen)wake();else roll(false);});
  function wake(){if(dead)return;touched=performance.now();if(!raf&&card.isConnected&&!still.matches){before=0;roll(true);raf=requestAnimationFrame(tick);}}
  function tick(now){
    raf=0;if(dead)return;
    if(!card.isConnected){stop();return;}
    if(document.hidden||!seen){roll(false);return;}
    // 沒人動手機一分鐘就停在原地，省電；碰一下再動。
    if(mode==='live'&&now-touched>IDLE){roll(false);return;}
    raf=requestAnimationFrame(tick);
    const dt=Math.min(.1,(now-(before||now))/1000);before=now;soften();
    if(mode==='wait')return;
    t+=dt;
    if(mode==='intro'){if(videos.intro){const real=videos.intro.currentTime;if(Math.abs(real-t)>.09)t=real;}else if(!bg&&t>=LIVE)live();}
    // 播放偶爾會被瀏覽器打斷 (剛好在換畫面)，隔一秒再試，最多五次。
    if(mode==='live'&&bg&&videos.loop.paused&&tries<5&&now-tried>1000){tried=now;tries++;play(videos.loop);}
    if(t>LIVE&&now-drawn<30)return; // 開場之後一秒 30 格就夠
    drawn=now;draw();
  }
  function draw(){
    const W=card.clientWidth,H=card.clientHeight;if(!W||!H)return; // 正在換頁，卡片已經收起來
    if(W!==w||H!==h){w=W;h=H;if(fx){fx.k=Math.min(2,devicePixelRatio||1);fx.width=Math.round(W*fx.k);fx.height=Math.round(H*fx.k);}place();}
    if(tag&&t>TB)tag.classList.add('is-lit');
    if(!fx)return;
    const x=fx.getContext('2d'),L=points();x.setTransform(1,0,0,1,0,0);x.clearRect(0,0,fx.width,fx.height);x.setTransform(fx.k,0,0,fx.k,0,0);x.globalAlpha=1;x.lineJoin=x.lineCap='round';
    if(L&&L.length>1)line(x,L,t,W,H);
  }
  function stop(){
    if(dead)return;dead=true;cancelAnimationFrame(raf);raf=0;if(watch)watch.disconnect();
    document.removeEventListener('visibilitychange',wake);removeEventListener('pointerdown',wake);
    Object.keys(videos).forEach(k=>{if(videos[k])free(videos[k]);});
    [stage,fx,tag].forEach(el=>{if(el)el.remove();});card.classList.remove('mr-bg','ms-on','mr-line');
    card.querySelectorAll('path.duel-win,path.duel-lose,path.duel-glow').forEach(el=>el.style.removeProperty('opacity'));
  }
  if(watch)watch.observe(card);
  soften();requestAnimationFrame(()=>{if(!dead)place();});
  if(still.matches){if(tag)tag.classList.add('is-lit');return {stop,wake:place};}
  if(bg){
    videos.loop=video('loop');videos.loop.loop=true;videos.loop.addEventListener('playing',()=>videos.loop.classList.add('is-on'));
    if(intro){
      const v=videos.intro=video('intro');
      v.addEventListener('playing',()=>{if(mode==='wait'){mode='intro';t=v.currentTime;v.classList.add('is-on');wake();}});
      v.addEventListener('ended',live);v.addEventListener('error',live);
      // 省電模式不給自動播放、或網路太慢：直接給開場後的畫面，不讓人等。
      play(v).then(ok=>{if(!ok&&mode==='wait'&&!document.hidden)live();});
      setTimeout(()=>{if(mode==='wait')live();},4500);
    }else live();
  }else if(!intro)mode='live';
  document.addEventListener('visibilitychange',wake);addEventListener('pointerdown',wake,{passive:true});wake();
  return {stop,wake,now:()=>({mode,t})};
}
window.MedalScene={mount,X0,X1};
})();
