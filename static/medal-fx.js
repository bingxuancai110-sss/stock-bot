/* 勳章獎勵的畫面：主卡背景八款、成就卡五種材質 (WebGL)；走勢線質感八種 (canvas)。用到才由 medal-rewards.js 載入。 */
(function(){
var HEAD=`precision highp float;uniform vec2 R;uniform float T;uniform vec2 M;
#define S smoothstep
float h1(float n){return fract(sin(n*127.1)*43758.5453);}
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float fb(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*n(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}
float ridge(float x,float f,float s){float v=0.,a=.5;for(int i=0;i<5;i++){v+=a*(1.-abs(2.*n(vec2(x*f+s,s*3.1))-1.));f*=2.07;a*=.47;}return v;}
vec3 skin(vec2 u,vec2 p);
void main(){vec2 u=gl_FragCoord.xy/R;vec2 p=vec2(u.x*R.x/R.y,u.y);vec3 c=skin(u,p);c+=(h(gl_FragCoord.xy+T)-.5)/110.;gl_FragColor=vec4(c,1);}
`;
var K={
sea:`vec3 skin(vec2 u,vec2 p){vec3 c=mix(vec3(.005,.05,.12),vec3(.01,.27,.38),pow(u.y,1.5));
 vec2 o=vec2(.62,1.25);vec2 d=p-o;float a=atan(d.x,-d.y);float sh=0.;sh+=S(.45,.8,n(vec2(a*9.+T*.10,T*.12)))*.7;sh+=S(.5,.85,n(vec2(a*21.-T*.13,3.+T*.1)))*.5;
 c+=vec3(.10,.42,.46)*sh*S(.0,1.,u.y)*.62;
 vec2 q=p*7.;q.y*=2.6;float ca=pow(1.-abs(2.*n(q+vec2(T*.3,T*.2)+n(q*.7-T*.2)*2.)-1.),7.);c+=vec3(.25,.75,.75)*ca*S(.80,1.05,u.y)*.55;
 for(int i=0;i<3;i++){float f=float(i);float y=.16-f*.05+.10*(fb(vec2(p.x*(2.6-f*.5)+f*7.,f))-.5);float m=S(y+.004,y-.004,u.y);c=mix(c,mix(vec3(.01,.14,.20),vec3(.0,.03,.06),f/2.),m);}
 for(int i=0;i<9;i++){float f=float(i);float x=.06+f*.098+.01*sin(f*9.);float ht=.10+.13*h1(f+2.);float sw=sin(u.y*13.-T*.9+f)*.012*u.y*8.;float w=.0065*S(ht,.0,u.y)+.0015;float m=S(w,w*.4,abs(p.x-x-sw))*step(u.y,ht);c=mix(c,vec3(.0,.05,.075),m*.9);}
 for(int i=0;i<26;i++){float f=float(i);float sp=.03+.05*h1(f);float y=fract(h1(f+9.)+T*sp);float x=h1(f+3.)*.8+.012*sin(T*1.3+f*4.+y*14.);float r=.0025+.0075*pow(h1(f+5.),3.);float dd=length(p-vec2(x,y));float ring=S(.0016,.0,abs(dd-r))+.22*S(r,.0,dd)+.9*S(r*.35,.0,length(p-vec2(x-r*.35,y+r*.35)));c+=vec3(.55,.95,1.)*ring*.5*S(1.,.8,y);}
 return c;}`,
rain:`vec3 skin(vec2 u,vec2 p){vec3 c=mix(vec3(.06,.10,.22),vec3(.025,.04,.10),u.y);float hz=.20;
 for(int i=0;i<15;i++){float f=float(i);vec2 q=vec2(h1(f)*.86-.04,hz+.03+.17*pow(h1(f+7.),1.5));float r=.016+.032*h1(f+2.);float d=length(p-q);vec3 k=h1(f+4.)<.33?vec3(1.,.35,.32):h1(f+4.)<.66?vec3(1.,.72,.35):vec3(.35,.68,1.);float bo=S(r,r-.004,d)*(.20+.20*S(r*.6,r,d));c+=k*bo*(.8+.2*sin(T*.6+f));
  if(u.y<hz){float dx=abs(p.x-q.x+(.012*sin(u.y*190.+T*2.2)+.01*n(vec2(u.y*60.,T)))*(hz-u.y)*8.);c+=k*S(.03,.0,dx)*.36*S(hz-.21,hz,u.y);}}
 for(int i=0;i<4;i++){float f=float(i);float sc=26.+f*17.;vec2 q=vec2(p.x+u.y*.07,p.y)*vec2(sc,1.);float id=floor(q.x);float sp=1.5+h1(id+f*31.)*.9;float y=fract(q.y*(1.05+f*.18)+T*sp+h1(id*1.7+f));float x=abs(fract(q.x)-.5);float s=S(.055,.0,x)*S(.82,.99,y)*step(y,.995);c+=vec3(.55,.72,1.)*s*(.62-f*.10)*step(.35,h1(id+f*9.));}
 if(u.y<hz){for(int i=0;i<8;i++){float f=float(i);float ph=fract(T*.65+h1(f));float cyc=floor(T*.65+h1(f));vec2 q=vec2(h1(f*3.+cyc)*.8,h1(f*5.+cyc*2.)*hz*.9);vec2 d=(p-q)*vec2(1.,3.3);float r=ph*.075;c+=vec3(.55,.75,1.)*S(.004,.0,abs(length(d)-r))*(1.-ph)*.55;}}
 c+=vec3(.10,.16,.30)*S(.05,.0,abs(u.y-hz))*.35;return c;}`,
dawn:`vec3 skin(vec2 u,vec2 p){float hz=.21;vec2 s=vec2(.39,hz+.045);vec3 a=vec3(.055,.05,.16),b=vec3(.36,.09,.20),d=vec3(.95,.36,.13);float y=max(u.y,2.*hz-u.y);float t=(y-hz)/(1.-hz);
 vec3 c=mix(d,b,S(.0,.26,t));c=mix(c,a,S(.12,.72,t));vec2 q=vec2(p.x,y);float dd=length(q-s);c+=vec3(1.,.45,.15)*exp(-dd*7.)*.7;
 float cl=fb(vec2(p.x*2.2+T*.02,y*13.));c=mix(c,vec3(.17,.05,.15),S(.5,.75,cl)*S(.0,.12,t)*S(.62,.2,t)*.75);c+=vec3(1.,.45,.2)*S(.46,.52,cl)*S(.60,.52,cl)*S(.45,.05,t)*.22;
 float disc=S(.083,.080,dd);if(u.y>=hz)c=mix(c,mix(vec3(1.,.55,.2),vec3(1.,.90,.62),S(-.06,.08,q.y-s.y)),disc);
 if(u.y<hz){float dp=(hz-u.y)/hz;c*=mix(.72,.22,dp);float w=n(vec2(p.x*9./(dp+.12)*.6,u.y*230.*(1.-dp*.6)+T*1.6));float gl=S(.52,.80,w)*S(.05+dp*.17,.0,abs(p.x-s.x));c+=vec3(1.,.62,.28)*gl;c+=vec3(.7,.25,.2)*S(.62,.9,w)*.18;}
 float m1=hz+.055*ridge(p.x,2.6,3.)-.018;c=mix(c,vec3(.20,.05,.13),S(m1+.002,m1-.002,u.y)*step(hz,u.y)*S(.16,.42,abs(p.x-s.x)));
 return c;}`,
city:`vec3 skin(vec2 u,vec2 p){vec3 c=mix(vec3(.10,.09,.30),vec3(.012,.018,.065),S(.0,.75,u.y));c+=vec3(.0,.35,.55)*exp(-u.y*5.5)*.7;
 vec2 g=floor(p*150.);float st=step(.9965,h(g))*S(.4,.9,u.y);c+=st*(.35+.35*sin(T*2.+h(g+3.)*40.));
 for(int L=0;L<3;L++){float l=float(L);float sc=9.-l*1.9;float x=p.x*sc+l*17.3+T*.010*(l+1.);float id=floor(x);float fx=fract(x);float w=.42+.07*h1(id+l*5.);float ht=(.50-.105*l)*(.50+.62*h1(id*1.3+l*11.));float inb=S(w,w-.01,abs(fx-.5));float top=ht;
  if(h1(id*2.1+l)>.6)top+=.022*step(abs(fx-.5),.16);float body=inb*S(top+.001,top-.001,u.y);vec3 bc=mix(vec3(.055,.085,.22),vec3(.012,.018,.055),l/2.);c=mix(c,bc+vec3(.0,.10,.16)*(1.-u.y*1.8)*.5,body);
  vec2 wq=vec2(fx*(5.+l),u.y*(58.-l*10.));vec2 wi=floor(wq),wf=fract(wq);float on=step(.60,h(wi+id*7.+l*31.));float win=S(.12,.22,wf.x)*S(.88,.78,wf.x)*S(.2,.32,wf.y)*S(.8,.68,wf.y);vec3 wc=h(wi+id)>.72?vec3(.35,.9,1.):h(wi+id)>.12?vec3(1.,.78,.42):vec3(1.,.4,.6);c+=wc*win*on*body*step(u.y,ht-.008)*(.30+.24*l);
  float an=S(.012*sc*.12,.0,abs(fx-.5))*step(top,u.y)*step(u.y,top+.035)*step(.72,h1(id+l*3.));c=mix(c,bc,an);c+=vec3(1.,.15,.2)*S(.007,.0,length(vec2((fx-.5)/sc,u.y-top-.036)))*step(.72,h1(id+l*3.))*(.5+.5*sin(T*2.4+id));}
 return c;}`,
snow:`vec3 skin(vec2 u,vec2 p){vec3 c=mix(vec3(.16,.34,.50),vec3(.018,.045,.12),S(.1,.95,u.y));vec2 g=floor(p*170.);c+=step(.9968,h(g))*S(.45,.9,u.y)*(.45+.35*sin(T*1.6+h(g+3.)*40.));
 float au=fb(vec2(p.x*3.+T*.05,T*.05));float ay=.66+.16*(au-.5)+.05*sin(p.x*7.+T*.2);float cu=S(.0,.02,u.y-ay)*exp(-(u.y-ay)*7.)*(.55+.45*n(vec2(p.x*46.+T*.3,1.)));c+=mix(vec3(.10,.85,.62),vec3(.35,.35,.95),S(.0,.25,u.y-ay))*cu*.36;
 for(int L=0;L<3;L++){float l=float(L);float bs=.20-.085*l;float top=-1.,side=0.,pk=0.;
  for(int j=0;j<5;j++){float k=float(j)+l*7.;float cx=-.02+.21*float(j)+.10*(h1(k+1.)-.5)+l*.07;float ht=(.25-.055*l)*(.45+.6*h1(k*1.7+4.));float dx=p.x-cx;float wob=(fb(vec2(p.x*9.+k,k))-.5)*.05+(n(vec2(p.x*60.,k))-.5)*.010;float yy=bs+ht-abs(dx)*(1.05-.1*l)+wob*S(.0,.05,abs(dx));if(yy>top){top=yy;pk=bs+ht;side=dx+(fb(vec2(u.y*17.+k,k*3.))-.5)*.10*S(.0,.08,pk-u.y);}}
  float m=S(top+.0015,top-.0015,u.y);float lit=S(-.004,.004,side);float dep=pk-u.y;float cr=fb(vec2(p.x*24.-side*18.,u.y*30.+l*9.));float snowy=S(.02,-.02,dep-.085+(cr-.5)*.26);
  vec3 rock=mix(vec3(.16,.28,.42),vec3(.03,.07,.13),l/2.)*mix(1.25,.72,lit);vec3 sn=mix(vec3(.93,.97,1.),vec3(.36,.54,.74),lit);vec3 mc=mix(rock,sn,snowy);mc=mix(mc,vec3(.17,.35,.52),(1.-l/2.)*.38+.0);mc=mix(mc,mix(vec3(.15,.32,.48),vec3(.05,.12,.20),l/2.),S(.05,.17-.02*l,dep));c=mix(c,mc,m);}
 for(int i=0;i<40;i++){float f=float(i);float y=fract(h1(f)-T*(.03+.04*h1(f+1.)));float x=fract(h1(f+2.)+.03*sin(T*.7+f)+T*.008)*.8;float r=.0012+.0024*h1(f+6.);c+=S(r,r*.2,length(p-vec2(x,y)))*.6;}return c;}`,
onyx:`vec3 skin(vec2 u,vec2 p){vec2 q=p*1.7;vec2 w=vec2(fb(q+T*.02),fb(q+5.2-T*.015));vec2 w2=vec2(fb(q+3.*w+1.7),fb(q+3.*w+9.2));float f=fb(q+3.2*w2);
 vec3 c=mix(vec3(.018,.017,.022),vec3(.085,.078,.082),f*f*1.6);float v=abs(f-.5+.05*sin(w.x*9.));float ln=S(.011,.0,v);float v2=abs(fract(f*7.)-.5);float fine=S(.05,.0,v2)*S(.35,.6,w2.x);
 float sh=.35+.65*pow(.5+.5*sin((p.x+p.y*.7)*5.-T*.7+w.x*6.),3.);vec3 au=mix(vec3(.45,.25,.06),vec3(1.,.83,.45),sh);c=mix(c,au,ln*.95);c+=au*fine*.17;c+=au*exp(-v*42.)*.12;
 vec2 g=p*95.;float sp=step(.988,h(floor(g)))*S(.4,.0,length(fract(g)-.5))*exp(-v*13.);c+=vec3(1.,.85,.5)*sp*(.4+.6*sin(T*3.+h(floor(g)+2.)*50.));return c;}`,
mint:`vec3 skin(vec2 u,vec2 p){vec2 o=p-vec2(.62,.30);float r=length(o),a=atan(o.y,o.x);vec3 c=mix(vec3(.008,.085,.065),vec3(.012,.20,.15),S(.9,.0,r));float g=0.;
 for(int i=0;i<7;i++){float k=float(i);float rr=.085+.050*k+.016*sin(a*(12.+k*2.)+T*.10*(mod(k,2.)*2.-1.));g+=S(.0034,.0005,abs(r-rr));float rs=.085+.050*k-.016*sin(a*(12.+k*2.)-T*.10*(mod(k,2.)*2.-1.));g+=S(.0034,.0005,abs(r-rs));float rq=.085+.050*k+.022*cos(a*(18.+k*3.)+T*.05);g+=.6*S(.0028,.0004,abs(r-rq));}
 float sw=pow(.5+.5*cos(a*2.+r*5.-T*.7),4.);vec3 au=mix(vec3(.30,.38,.16),vec3(1.,.86,.48),sw);c+=au*g*(.22+.62*sw)*S(.0,.06,r);
 float cn=S(.071,.069,r);float rim=S(.004,.0,abs(r-.064))+S(.0025,.0,abs(r-.054));vec3 coin=mix(vec3(.46,.29,.07),vec3(1.,.84,.45),.5+.5*sin(a+1.1+.5*sin(T*.6)));coin*=.72+.35*S(.0,.07,r);coin=mix(coin,vec3(1.,.93,.68),rim*.7);vec2 e=o/.05;float ln=1e3;vec2 A=vec2(-.72,-.42);for(int i=0;i<3;i++){vec2 B=i==0?vec2(-.24,.08):i==1?vec2(.10,-.20):vec2(.66,.50);vec2 pa=e-A,ba=B-A;ln=min(ln,length(pa-ba*clamp(dot(pa,ba)/dot(ba,ba),0.,1.)));A=B;}coin=mix(coin,vec3(.33,.18,.03),S(.12,.07,ln));c=mix(c,coin,cn);c*=1.-.35*S(.085,.069,r)*(1.-cn);return c;}`,
forest:`vec3 skin(vec2 u,vec2 p){vec3 c=mix(vec3(.30,.44,.30),vec3(.012,.055,.065),S(.12,.85,u.y));vec2 mo=p-vec2(.60,.60);c+=vec3(.75,.9,.65)*exp(-length(mo)*6.5)*.30;
 for(int L=0;L<5;L++){float l=float(L);float sc=19.-l*3.2;float x=p.x*sc+l*13.7;float y0=.40-.085*l+.035*n(vec2(p.x*3.+l*4.,l));float m=0.;for(int j=-1;j<=1;j++){float id=floor(x)+float(j);float cx=id+.5+.35*(h1(id+l*7.)-.5);float ht=(.115+.02*l)*(.55+.75*h1(id*1.9+l*3.));float yy=(u.y-(y0-.06))/(ht+.06);float dx=abs(x-cx-.02*sin(T*.7+id)*yy);float saw=fract(yy*7.);float w=(1.-yy)*.56*(.62+.38*(1.-saw))+.012;m=max(m,S(w,w-.05,dx)*step(yy,1.)*step(0.,yy));}m=max(m,S(y0-.05,y0-.06,u.y));vec3 tc=mix(vec3(.17,.31,.25),vec3(.006,.030,.034),pow(l/4.,.7));c=mix(c,tc,m);float fg=fb(vec2(p.x*2.6+T*.03*(1.+l*.4)+l*3.,u.y*7.));c+=mix(vec3(.42,.56,.40),vec3(.08,.16,.14),l/4.)*S(.10,.0,abs(u.y-(y0-.07)))*fg*.42;}
 for(int i=0;i<22;i++){float f=float(i);vec2 q=vec2(h1(f)*.8+.035*sin(T*.31+f*2.),.04+.36*h1(f+4.)+.02*sin(T*.5+f*3.));float d=length(p-q);float b=pow(.5+.5*sin(T*1.1+f*5.),2.);c+=vec3(1.,.90,.42)*(S(.0035,.0,d)+.30*exp(-d*95.))*b;}return c;}`
};
var CARD=`uniform float L;vec3 pal(float t){return .62+.38*cos(6.283*(t+vec3(0.,.33,.67)));}
vec3 skin(vec2 u,vec2 p){float as=R.x/R.y;float br=n(vec2(p.x*3.,p.y*420.))*.5+n(vec2(p.x*9.,p.y*900.))*.5;
 float d=1e3;vec2 A=vec2(-.05*as,.20);for(int i=1;i<7;i++){vec2 B=i==1?vec2(.22,.36):i==2?vec2(.36,.27):i==3?vec2(.56,.58):i==4?vec2(.69,.47):i==5?vec2(.88,.80):vec2(1.06,.92);B.x*=as;vec2 pa=p-A,ba=B-A;d=min(d,length(pa-ba*clamp(dot(pa,ba)/dot(ba,ba),0.,1.)));A=B;}
 float bev=S(.050,.030,d)-S(.030,.016,d);float gr=S(.034,.026,d);
 float li=p.x*.62-p.y*.5-M.x*1.4+M.y*.6;float hl=pow(.5+.5*cos(li*3.1+br*.35),7.)+.45*pow(.5+.5*cos(li*7.3+1.7),18.);
 vec3 c,ink;
 if(L<.5){c=mix(vec3(.04,.20,.52),vec3(.13,.48,.92),u.y*.6+u.x*.3)+vec3(.25,.4,.55)*hl*.30;ink=vec3(.94,.26,.30);}
 else if(L<1.5){c=mix(vec3(.44,.49,.56),vec3(.80,.84,.89),.35+.4*u.y+.25*(br-.5))+hl*.38;ink=vec3(.30,.36,.45);}
 else if(L<2.5){c=mix(vec3(.50,.29,.06),vec3(.93,.70,.28),.4+.42*u.y+.25*(br-.5))+vec3(1.,.85,.5)*hl*.5;ink=vec3(.36,.18,.02);}
 else if(L<3.5){vec3 i=pal(li*.62+u.y*.25+.12*br);c=mix(vec3(.52,.56,.68),i,.62)*(.72+.25*br)+hl*.34;ink=vec3(.16,.12,.32);}
 else {c=vec3(.028,.028,.034)+.03*br+vec3(.24,.25,.29)*hl*.55;ink=vec3(.95,.72,.32)*(.55+.9*hl);}
 c=mix(c,ink,gr*(L<.5?.42:L>3.5?.7:.4));c+=bev*(L>3.5?vec3(.35,.26,.1):vec3(.25))*.4;
 return c;}`;
function make(cv,src,extra){var gl=cv.getContext('webgl',{preserveDrawingBuffer:true,antialias:false}),pr=gl.createProgram();
 [[gl.VERTEX_SHADER,'attribute vec2 a;void main(){gl_Position=vec4(a,0,1);}'],[gl.FRAGMENT_SHADER,HEAD+src]].forEach(function(s){var o=gl.createShader(s[0]);gl.shaderSource(o,s[1]);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))console.log('SHADER '+gl.getShaderInfoLog(o));gl.attachShader(pr,o);});
 gl.linkProgram(pr);gl.useProgram(pr);gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);var at=gl.getAttribLocation(pr,'a');gl.enableVertexAttribArray(at);gl.vertexAttribPointer(at,2,gl.FLOAT,false,0,0);
 var U=function(k){return gl.getUniformLocation(pr,k)};
 return function(t,m){gl.viewport(0,0,cv.width,cv.height);gl.uniform2f(U('R'),cv.width,cv.height);gl.uniform1f(U('T'),t);gl.uniform2f(U('M'),m?m[0]:0,m?m[1]:0);if(extra!=null)gl.uniform1f(U('L'),extra);gl.drawArrays(gl.TRIANGLES,0,3);};}
function free(cv){var g=cv.getContext('webgl'),e=g&&g.getExtension('WEBGL_lose_context');if(e)e.loseContext();}
window.Skins={free:free,list:Object.keys(K),skin:function(cv,id){return make(cv,K[id])},card:function(cv,l){return make(cv,CARD,l)}};
})();

/* 走勢線的質感八種。只畫在線的旁邊幾個像素內，線的位置和形狀不變，數字和圖例都不蓋到。
   RewardFx.line(kind) -> draw(ctx, 取樣點, 秒)；不動的部分先畫成一張圖，每格只補一點光。 */
(function () {
  'use strict';
  var LOOKS = {
    stardust: { ink: ['#b9c8ff', '#ffffff', '#ffe7ae', '#ffffff'], halo: '#9fb4ff' },
    bolt: { ink: ['#8fd0ff', '#f2fbff', '#a9c4ff'], halo: '#4da3ff' },
    neon: { ink: ['#ff8ad2', '#ffd7f1', '#9fe9ff'], halo: '#ff5cc0', halo2: '#36c9ff' },
    ice: { ink: ['#ffffff', '#bfe9ff', '#ffffff', '#cfeeff'], halo: '#8fd8ff' },
    fire: { ink: ['#ff8a3c', '#ffd27a', '#ff9a45', '#ffe3a0'], halo: '#ff5a1f' },
    water: { ink: ['#7fe3f0', '#e6fdff', '#79c8ff'], halo: '#2cb7d8' },
    rainbow: { ink: ['#ffffff', '#ffffff'], halo: '#ffffff' },
    gold: { ink: ['#c98f1c', '#ffe9a6', '#dca431', '#fff3c8', '#c98f1c'], halo: '#e0a62e' }
  };
  var BANDS = ['#ff8d8d', '#ffc27a', '#fff09a', '#9be8b0', '#8cc6ff', '#c3a6ff'];
  function trace(x, L, a, b, dy) { x.beginPath(); for (var i = a; i <= b; i++) { if (i === a) x.moveTo(L[i].x, L[i].y + dy); else x.lineTo(L[i].x, L[i].y + dy); } }
  function blend(x, L, colors) { var g = x.createLinearGradient(L[0].x, 0, L[L.length - 1].x, 0); colors.forEach(function (c, i) { g.addColorStop(i / (colors.length - 1), c); }); return g; }
  function glint(x, px, py, r, a) {
    x.globalAlpha = a; x.beginPath();
    for (var i = 0; i < 8; i++) { var q = i * Math.PI / 4, k = i % 2 ? r * .24 : r; x.lineTo(px + Math.cos(q) * k, py + Math.sin(q) * k); }
    x.closePath(); x.fill();
  }
  function fixed(x, L, kind, look) {
    var end = L.length - 1, halo = look.halo2 ? blend(x, L, [look.halo, look.halo2]) : look.halo;
    [[11, .07], [7.5, .10], [5, .16]].forEach(function (w) { x.lineWidth = w[0]; x.globalAlpha = w[1]; x.strokeStyle = halo; trace(x, L, 0, end, 0); x.stroke(); });
    if (kind === 'rainbow') BANDS.forEach(function (c, i) { x.lineWidth = 1.5; x.globalAlpha = .8 - i * .07; x.strokeStyle = c; trace(x, L, 0, end, 2.2 + i * 1.35); x.stroke(); });
    if (kind === 'gold') { x.lineWidth = 4; x.globalAlpha = .9; x.strokeStyle = '#6b4708'; trace(x, L, 0, end, .6); x.stroke(); }
    x.lineWidth = 2.6; x.globalAlpha = 1; x.strokeStyle = blend(x, L, look.ink); trace(x, L, 0, end, 0); x.stroke();
    if (kind === 'gold' || kind === 'neon') { x.lineWidth = .9; x.globalAlpha = .75; x.strokeStyle = '#fff'; trace(x, L, 0, end, -.5); x.stroke(); }
    if (kind === 'ice') {
      // 線上方結的霜：長短固定，看起來像結在上面，不會飄。
      x.lineWidth = 1; x.strokeStyle = '#e4f7ff';
      for (var i = 6; i < end - 4; i += 5) { var h = 2 + (i * 37 % 11) * .42, lean = (i * 13 % 5 - 2) * .7; x.globalAlpha = .55; x.beginPath(); x.moveTo(L[i].x, L[i].y - 1); x.lineTo(L[i].x + lean, L[i].y - 1 - h); x.stroke(); }
    }
  }
  // 一段柔和的亮光沿著線走過去，走完停幾秒。
  function sheen(x, L, t, every, color, width) {
    var end = L.length - 1, at = (t % every) / 2.6 * (end + 80) - 40, half = 34;
    if (at > end + half) return;
    x.strokeStyle = color; x.lineWidth = width;
    for (var i = Math.max(0, Math.ceil(at - half)); i < Math.min(end, at + half); i += 2) {
      var k = 1 - Math.abs(i - at) / half; x.globalAlpha = k * k * .9; trace(x, L, i, Math.min(end, i + 2), 0); x.stroke();
    }
  }
  var MOVES = {
    stardust: function (x, L, t) {
      x.fillStyle = '#fff';
      for (var i = 0; i < 13; i++) { var p = L[Math.round((i + .5) / 13 * (L.length - 1))], a = Math.max(0, Math.sin(t * .9 + i * 2.4)); glint(x, p.x, p.y + (i * 5 % 9 - 4), 2.2 + i * 7 % 4 * .7, a * a * .95); }
    },
    bolt: function (x, L, t) {
      var end = L.length - 1, at = (t % 5) / 1.6 * (end + 60), beat = Math.floor(t * 14);
      if (at > end + 60) return;
      x.strokeStyle = '#e8f6ff'; x.lineWidth = 1; x.globalAlpha = .8; x.beginPath();
      for (var i = Math.max(0, Math.round(at - 60)), first = true; i <= Math.min(end, at); i += 4) { var j = Math.sin(i * 12.9 + beat * 7.3) * 4; if (first) x.moveTo(L[i].x, L[i].y + j); else x.lineTo(L[i].x, L[i].y + j); first = false; }
      x.stroke();
    },
    neon: function (x, L, t) { x.lineWidth = 7; x.strokeStyle = blend(x, L, ['#ff5cc0', '#36c9ff']); x.globalAlpha = .10 + .08 * Math.sin(t * 1.1); trace(x, L, 0, L.length - 1, 0); x.stroke(); },
    ice: function (x, L, t) { sheen(x, L, t, 6, '#ffffff', 3.4); },
    fire: function (x, L, t) {
      // 貼著線的一層矮火，最高 8px。
      var end = L.length - 1; x.fillStyle = '#ff9a3c'; x.globalAlpha = .38; x.beginPath(); x.moveTo(L[0].x, L[0].y);
      for (var i = 0; i <= end; i += 2) { var h = Math.sin(i * .31 + t * 2.1) + Math.sin(i * .83 - t * 3.3) * .7 + Math.sin(i * .11 + t * 1.2); x.lineTo(L[i].x, L[i].y - 1 - Math.max(0, h + .7) * 2.4); }
      for (i = end; i >= 0; i -= 2) x.lineTo(L[i].x, L[i].y);
      x.fill(); sheen(x, L, t, 6, '#fff0c0', 2.6);
    },
    water: function (x, L, t) {
      x.strokeStyle = '#c9f8ff'; x.lineWidth = 1; x.globalAlpha = .5; x.beginPath();
      for (var i = 0; i < L.length; i += 2) { var y = L[i].y + 4 + Math.sin(i * .16 - t * 1.5) * 2; if (i) x.lineTo(L[i].x, y); else x.moveTo(L[i].x, y); }
      x.stroke(); sheen(x, L, t, 6, '#ffffff', 3);
    },
    rainbow: function (x, L, t) { sheen(x, L, t, 7, '#ffffff', 4); },
    gold: function (x, L, t) { sheen(x, L, t, 5, '#fffbe6', 4); }
  };
  window.RewardFx = { line: function (kind) {
    var look = LOOKS[kind], base = null, made = null, scale = 0, wide = 0;
    return function (x, L, t) {
      var c = x.canvas, k = x.getTransform().a;
      if (made !== L || scale !== k || wide !== c.width) {
        base = document.createElement('canvas'); base.width = c.width; base.height = c.height; made = L; scale = k; wide = c.width;
        var pen = base.getContext('2d'); pen.scale(k, k); pen.lineJoin = pen.lineCap = 'round'; fixed(pen, L, kind, look);
      }
      x.save(); x.globalAlpha = Math.min(1, t / .6); x.drawImage(base, 0, 0, c.width / k, c.height / k); x.restore();
      if (t > .6) { MOVES[kind](x, L, t - .6); x.globalAlpha = 1; }
    };
  } };
})();
