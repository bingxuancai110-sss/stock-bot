/* 勳章獎勵的畫面：主卡背景八款、成就卡五種材質 (WebGL)；走勢線特效五種、收盤慶祝四種 (canvas)。用到才由 medal-rewards.js 載入。 */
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

/* 走勢線特效五種、收盤慶祝四種。都是 canvas 即時畫，不用圖檔。
   LineFx(kind)  -> draw(ctx, line, t, dt)   line 是走勢線的取樣點
   Party(kind,w,h,rect) -> draw(ctx, t, dt)，演完回 false */
(function () {
  'use strict';
  var TAU = Math.PI * 2, R = Math.random, sprites = {};
  function rnd(a, b) { return a + R() * (b - a); }
  function clamp(v) { return Math.max(0, Math.min(1, v)); }
  function ease(v) { v = clamp(v); return 1 - Math.pow(1 - v, 3); }
  function glow(c) {
    if (sprites[c]) return sprites[c];
    var s = document.createElement('canvas'), x = s.getContext('2d'); s.width = s.height = 64;
    var g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, 'rgba(' + c + ',1)'); g.addColorStop(.22, 'rgba(' + c + ',.62)'); g.addColorStop(.5, 'rgba(' + c + ',.18)'); g.addColorStop(1, 'rgba(' + c + ',0)');
    x.fillStyle = g; x.fillRect(0, 0, 64, 64);
    return (sprites[c] = s);
  }
  function dab(x, c, px, py, r, a) { x.globalAlpha = a; x.drawImage(glow(c), px - r, py - r, r * 2, r * 2); }
  function trace(x, L, a, b) {
    var i = Math.max(0, Math.floor(a * (L.length - 1))), n = Math.min(L.length - 1, Math.ceil(b * (L.length - 1)));
    x.beginPath(); for (; i <= n; i++) x.lineTo(L[i].x, L[i].y);
  }
  function at(L, u) { return L[Math.round(clamp(u) * (L.length - 1))]; }
  function stroke(x, L, a, b, color, w, alpha) { x.globalAlpha = alpha == null ? 1 : alpha; x.strokeStyle = color; x.lineWidth = w; trace(x, L, a, b); x.stroke(); }
  function star4(x, px, py, r, turn) {
    x.save(); x.translate(px, py); x.rotate(turn); x.beginPath();
    for (var i = 0; i < 4; i++) { var a = i * TAU / 4; x.lineTo(Math.cos(a) * r, Math.sin(a) * r); x.lineTo(Math.cos(a + TAU / 8) * r * .22, Math.sin(a + TAU / 8) * r * .22); }
    x.closePath(); x.fill(); x.restore();
  }

  var LINES = {
    fire: function () {
      var bits = [], owed = 0;
      return function (x, L, t, dt) {
        owed += dt * 430;
        while (owed > 1) {
          owed--; var p = L[R() * L.length | 0], big = R() < .3;
          bits.push({ x: p.x + rnd(-2, 2), y: p.y + rnd(-1, 3), v: big ? rnd(56, 104) : rnd(22, 56), s: big ? rnd(9, 14) : rnd(6, 11), l: 1, d: big ? rnd(1, 1.5) : rnd(1.4, 2.6), w: rnd(0, 9) });
        }
        x.globalCompositeOperation = 'lighter';
        stroke(x, L, 0, 1, '#ff3d00', 9, .20);
        bits = bits.filter(function (b) {
          b.l -= dt * b.d; if (b.l <= 0) return false;
          b.y -= b.v * dt; b.x += Math.sin(t * 7 + b.w + b.y * .09) * 13 * dt;
          var c = b.l > .74 ? '255,226,120' : b.l > .46 ? '255,140,30' : '226,44,14';
          dab(x, c, b.x, b.y, b.s * (.45 + b.l * .8), Math.min(1, b.l * 1.5) * .62); return true;
        });
        stroke(x, L, 0, 1, '#ffb347', 4.5, .75); stroke(x, L, 0, 1, '#fffbe6', 2, 1);
        x.globalCompositeOperation = 'source-over';
      };
    },
    phoenix: function () {
      var bits = [];
      function feather(x, a, len, w, c0, c1) {
        x.save(); x.rotate(a); var g = x.createLinearGradient(0, 0, len, 0); g.addColorStop(0, c0); g.addColorStop(1, c1); x.fillStyle = g;
        x.beginPath(); x.moveTo(0, 0); x.quadraticCurveTo(len * .55, -w, len, 0); x.quadraticCurveTo(len * .5, w * .55, 0, 0); x.fill(); x.restore();
      }
      return function (x, L, t, dt) {
        var u = (t * .20) % 1.3 - .06, p = at(L, u), q = at(L, u + .05), dir = Math.atan2(q.y - p.y, q.x - p.x + .01) * .75, on = u > -.02 && u < 1.0;
        stroke(x, L, 0, 1, 'rgba(255,214,170,.95)', 2, 1);
        x.globalCompositeOperation = 'lighter';
        for (var i = 0; i < 26; i++) { var a = u - i * .021; if (a > 0 && a <= 1.02) stroke(x, L, a - .024, Math.min(1, a), i < 8 ? '#ffd257' : '#ff6a1a', 7 - i * .2, .5 * (1 - i / 26)); }
        if (on && R() < dt * 70) bits.push({ x: p.x - 8, y: p.y - 12, vx: rnd(-46, -8), vy: rnd(-12, 26), l: 1, s: rnd(1.6, 4) });
        bits = bits.filter(function (b) { b.l -= dt * .95; if (b.l <= 0) return false; b.x += b.vx * dt; b.y += b.vy * dt; b.vy += 16 * dt; dab(x, b.l > .5 ? '255,205,90' : '255,90,20', b.x, b.y, b.s * 2, b.l); return true; });
        if (on) {
          var cx = p.x, cy = p.y - 15 - Math.sin(t * 9) * 1.6, flap = Math.sin(t * 9);
          dab(x, '255,120,30', cx, cy, 46, .55);
          x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
          x.save(); x.translate(cx, cy); x.rotate(dir); x.scale(1.12, 1.12);
          for (i = 0; i < 5; i++) { // 尾羽
            x.strokeStyle = ['#ff5a1f', '#ffb52e', '#e02a1a', '#ffd76a', '#ff7a1f'][i]; x.lineWidth = 2.6 - i * .2; x.lineCap = 'round'; x.beginPath(); x.moveTo(-8, 1);
            x.bezierCurveTo(-18, 2 + (i - 2) * 3 + Math.sin(t * 5 + i) * 3, -28, (i - 2) * 6 + Math.sin(t * 5 + i + 1) * 5, -38 - i % 2 * 7, (i - 2) * 7 + Math.sin(t * 5 + i + 2) * 6); x.stroke();
            x.fillStyle = '#ffe08a'; x.beginPath(); x.arc(-38 - i % 2 * 7, (i - 2) * 7 + Math.sin(t * 5 + i + 2) * 6, 1.9, 0, TAU); x.fill();
          }
          for (i = 6; i >= 0; i--) feather(x, -1.05 - flap * .72 - i * .19 * (1 + flap * .2), 25 - i * 1.7, 5, '#c81e12', '#ff8a2a'); // 遠翅
          x.fillStyle = '#f2571c'; x.beginPath(); x.ellipse(0, 0, 11, 5, -.12, 0, TAU); x.fill();
          x.fillStyle = '#ffb53a'; x.beginPath(); x.ellipse(2, 1.5, 7, 2.8, -.1, 0, TAU); x.fill();
          x.fillStyle = '#f2571c'; x.beginPath(); x.moveTo(6, -3); x.quadraticCurveTo(12, -10, 16, -9); x.arc(16.5, -6.2, 3.5, -1.8, 1.7); x.quadraticCurveTo(12, -1, 8, 3); x.fill();
          x.fillStyle = '#ffe08a'; x.beginPath(); x.moveTo(19.4, -7.6); x.lineTo(24.5, -5.4); x.lineTo(19.4, -4.6); x.fill();
          x.strokeStyle = '#ffd257'; x.lineWidth = 1.3; [[-2, -7], [-5, -5], [-7, -2]].forEach(function (k) { x.beginPath(); x.moveTo(15.5, -9); x.quadraticCurveTo(14 + k[0] * .5, -13, 15 + k[0], -9 + k[1]); x.stroke(); });
          x.fillStyle = '#2a0a04'; x.beginPath(); x.arc(17.6, -6.8, .95, 0, TAU); x.fill();
          x.translate(-1, -1);
          for (i = 7; i >= 0; i--) feather(x, -1.35 - flap * .85 - i * .20 * (1 + flap * .2), 31 - i * 2, 6, '#ff5a1f', i % 2 ? '#ffd257' : '#ff9d2e'); // 近翅
          x.restore();
        }
        x.globalCompositeOperation = 'source-over';
      };
    },
    bolt: function () {
      var arcs = [], tick = 0, sparks = [];
      function arc(L, a, b, amp) { var out = [], i = a, j = 0; for (; i <= b; i += 3) { var e = Math.sin((i - a) / (b - a || 1) * Math.PI), p = L[i]; out.push({ x: p.x + rnd(-1.5, 1.5), y: p.y + (j++ % 2 ? 1 : -1) * R() * amp * e }); } return out; }
      function fork(p, down) { var out = [{ x: p.x, y: p.y }], a = down ? rnd(1.1, 2) : -rnd(1.1, 2), n = 5 + R() * 4 | 0; for (var i = 0; i < n; i++) { var q = out[i], k = a + rnd(-.75, .75); out.push({ x: q.x + Math.cos(k) * 7, y: q.y + Math.sin(k) * 7 }); } return out; }
      function zap(x, pts, w, al) { ['rgba(80,150,255,.45)', '#ffe45c', '#fff'].forEach(function (c, i) { x.globalAlpha = al; x.strokeStyle = c; x.lineWidth = [w * 5, w * 2, w * .8][i]; x.beginPath(); pts.forEach(function (p) { x.lineTo(p.x, p.y); }); x.stroke(); }); }
      return function (x, L, t, dt) {
        var cyc = t % 2.1, u = cyc / .55, n = L.length - 1;
        tick -= dt;
        if (tick <= 0) {
          tick = .07; arcs = [];
          var a = R() * n * .7 | 0; arcs.push([arc(L, a, Math.min(n, a + 30 + R() * 50 | 0), 9), .7, .55]);
          if (u < 1.5) { var h = clamp(u) * n | 0; arcs.push([arc(L, Math.max(0, h - 80), h, 13), 1.5, 1]); arcs.push([fork(L[h], R() < .7), 1, .95]); arcs.push([fork(L[Math.max(0, h - 14)], R() < .5), .7, .8]); }
          else if (R() < .35) arcs.push([fork(L[R() * n | 0], R() < .5), .7, .7]);
        }
        x.globalCompositeOperation = 'lighter';
        var hot = u < 1 ? .5 : Math.max(.16, .7 - (cyc - .55) * 1.1);
        stroke(x, L, 0, 1, '#3f7dff', 12, hot * .4); stroke(x, L, 0, 1, '#ffd93b', 5, hot * .8); stroke(x, L, 0, 1, '#fffbe0', 2.1, 1);
        arcs.forEach(function (r) { zap(x, r[0], r[1], r[2]); });
        if (u < 1) { var p = at(L, u); dab(x, '255,240,150', p.x, p.y, 34, .9); for (var i = 0; i < 2; i++) sparks.push({ x: p.x, y: p.y, vx: rnd(-90, 90), vy: rnd(-120, 40), l: 1 }); }
        x.strokeStyle = '#ffe98a'; x.lineWidth = 1.4;
        sparks = sparks.filter(function (s) { s.l -= dt * 1.9; if (s.l <= 0) return false; s.vy += 240 * dt; s.x += s.vx * dt; s.y += s.vy * dt; x.globalAlpha = s.l; x.beginPath(); x.moveTo(s.x, s.y); x.lineTo(s.x - s.vx * .04, s.y - s.vy * .04); x.stroke(); return true; });
        x.globalCompositeOperation = 'source-over';
      };
    },
    stardust: function () {
      var bits = [], C = [['255,214,120', '#ffe9ad'], ['140,205,255', '#cfeaff'], ['255,150,214', '#ffd0ec'], ['180,160,255', '#ddd3ff']], owed = 0;
      return function (x, L, t, dt) {
        var u = (t * .34) % 1.35, p = at(L, u), w = L[L.length - 1].x - L[0].x, g = x.createLinearGradient(L[0].x, 0, L[0].x + w, 0), s = t * .12 % 1;
        for (var i = 0; i <= 6; i++) g.addColorStop(i / 6, ['#ffd87a', '#ff9ed8', '#9fb4ff', '#7fe0ff'][Math.floor((i / 6 * 3 + s * 4)) % 4]);
        x.globalCompositeOperation = 'lighter'; stroke(x, L, 0, 1, g, 8, .22); stroke(x, L, 0, 1, g, 2.6, 1);
        owed += dt * (u < 1 ? 95 : 0) + dt * 14;
        while (owed > 1) { owed--; var far = R() < .15 || u >= 1, q = far ? L[R() * L.length | 0] : p; bits.push({ x: q.x + rnd(-4, 4), y: q.y + rnd(-5, 5), vx: rnd(-20, 6), vy: rnd(-8, 26), l: 1, d: rnd(.4, 1), s: Math.pow(R(), 2.4) * 7.5 + 1.6, c: C[R() * 4 | 0], w: R() * 9, r: R() * 2 }); }
        bits = bits.filter(function (b) {
          b.l -= dt * b.d; if (b.l <= 0) return false; b.x += b.vx * dt; b.y += b.vy * dt; b.vx *= .985;
          var k = (.35 + .65 * Math.pow(Math.abs(Math.sin(t * 5 + b.w)), 2)) * Math.min(1, b.l * 2.2); dab(x, b.c[0], b.x, b.y, b.s * 2.1, k * .7);
          x.globalAlpha = k; x.fillStyle = b.c[1]; star4(x, b.x, b.y, b.s, b.r + t * .4); return true;
        });
        if (u < 1) { dab(x, '255,240,200', p.x, p.y, 30, .85); x.globalAlpha = 1; x.fillStyle = '#fff'; star4(x, p.x, p.y, 15 + Math.sin(t * 12) * 2.5, t * 1.4); }
        x.globalCompositeOperation = 'source-over';
      };
    },
    ice: function () {
      var shards = null, snow = [], born = null;
      function flake(x, px, py, r, a) { x.save(); x.translate(px, py); x.rotate(a); x.beginPath(); for (var i = 0; i < 6; i++) { x.rotate(TAU / 6); x.moveTo(0, 0); x.lineTo(r, 0); x.moveTo(r * .55, 0); x.lineTo(r * .8, r * .24); x.moveTo(r * .55, 0); x.lineTo(r * .8, -r * .24); } x.stroke(); x.restore(); }
      return function (x, L, t, dt) {
        if (born == null) born = t;
        if (!shards) {
          shards = [];
          for (var i = 2; i < L.length - 1; i += 2 + R() * 4 | 0) { var cl = .4 + .6 * Math.pow(Math.abs(Math.sin(i * .061 + 1)), 2); shards.push({ i: i, a: (R() < .66 ? -1 : 1) * (Math.PI / 2 + rnd(-.62, .62)), n: rnd(5, 21) * cl, w: rnd(1.6, 4.2), h: R() }); }
          for (i = 0; i < 22; i++) snow.push({ x: R(), y: R(), v: rnd(.025, .07), r: rnd(1.6, 5), w: R() * 9 });
        }
        var grow = (t - born) / 1.7, sheen = (t * .33) % 1.5;
        x.globalCompositeOperation = 'lighter'; stroke(x, L, 0, 1, '#6fd0ff', 10, .22); x.globalCompositeOperation = 'source-over';
        shards.forEach(function (s) {
          var u = s.i / L.length, k = ease((grow - u) * 3.2); if (k <= 0) return;
          var p = L[s.i], len = s.n * k, li = Math.max(0, 1 - Math.abs(u - sheen) * 9);
          x.save(); x.translate(p.x, p.y); x.rotate(s.a); x.globalAlpha = .82 + .18 * li;
          x.fillStyle = li > .3 ? '#f4fcff' : 'rgba(' + (150 + s.h * 60 | 0) + ',' + (215 + s.h * 25 | 0) + ',255,.80)'; x.beginPath(); x.moveTo(0, -s.w); x.lineTo(len * .74, -s.w * .8); x.lineTo(len, 0); x.lineTo(0, 0); x.fill();
          x.fillStyle = li > .3 ? '#c9efff' : 'rgba(' + (62 + s.h * 40 | 0) + ',' + (142 + s.h * 40 | 0) + ',215,.85)'; x.beginPath(); x.moveTo(0, 0); x.lineTo(len, 0); x.lineTo(len * .74, s.w * .8); x.lineTo(0, s.w); x.fill(); x.restore();
        });
        stroke(x, L, 0, 1, '#bfeaff', 3.6, .9); stroke(x, L, 0, 1, '#fff', 1.6, 1);
        var q = at(L, sheen); if (sheen < 1) { x.globalCompositeOperation = 'lighter'; dab(x, '190,235,255', q.x, q.y, 34, .75); x.globalAlpha = 1; x.fillStyle = '#fff'; star4(x, q.x, q.y - 2, 11, .0); x.globalCompositeOperation = 'source-over'; }
        x.strokeStyle = '#e6f7ff'; x.lineWidth = .9; x.lineCap = 'round'; var x0 = L[0].x - 8, w = L[L.length - 1].x - x0 + 34;
        snow.forEach(function (s) { s.y = (s.y + s.v * dt) % 1; x.globalAlpha = .75 * Math.sin(s.y * Math.PI); flake(x, x0 + ((s.x + Math.sin(t * .6 + s.w) * .02 + 1) % 1) * w, 118 + s.y * 160, s.r, t * .4 + s.w); });
      };
    }
  };

  var PARTY = {
    ribbon: function (w, h) {
      var C = ['#ff4d5e', '#ffb52e', '#3fa9ff', '#34c98a', '#ff7ac8', '#fff1c4'], P = [], S = [], i;
      function pop(side) { for (var i = 0; i < 70; i++) { var a = side ? rnd(-2.75, -1.75) : rnd(-1.4, -.4), v = rnd(330, 940); P.push({ x: side ? w + 6 : -6, y: h * .72, vx: Math.cos(a) * v, vy: Math.sin(a) * v, r: R() * 6, q: rnd(4, 13), s: rnd(5, 10), c: C[R() * 6 | 0], round: R() < .25 }); } }
      for (i = 0; i < 15; i++) S.push({ x: rnd(.04, .96) * w, y: rnd(-160, -40), v: rnd(120, 205), n: rnd(9, 15), c: C[i % 5], w: R() * 9, d: rnd(0, .9), a: rnd(7, 12) });
      var fired = 0;
      return function (x, t, dt) {
        if (!fired) { fired = 1; pop(0); pop(1); } if (fired === 1 && t > .75) { fired = 2; pop(0); pop(1); }
        var out = clamp((4.6 - t) / .7);
        S.forEach(function (s) { // 捲起來的彩帶：正反兩面深淺不同
          if (t < s.d) return; s.y += s.v * dt; var n = s.n * 4;
          for (var k = 0; k < n; k++) { var a0 = k * .42 + t * 4 + s.w, a1 = a0 + .44, y0 = s.y + k * 4.1, y1 = y0 + 4.3, sx = s.x + Math.sin(t * 1.4 + s.w + k * .06) * 14; if (y0 < -20 || y0 > h + 10) continue; x.globalAlpha = out * (Math.cos(a0) > 0 ? 1 : .55); x.strokeStyle = s.c; x.lineWidth = 5.4; x.beginPath(); x.moveTo(sx + Math.sin(a0) * s.a, y0); x.lineTo(sx + Math.sin(a1) * s.a, y1); x.stroke(); }
        });
        P.forEach(function (p) {
          var d = Math.pow(.16, dt); p.vx *= d; p.vy = p.vy * d + 330 * dt; p.x += (p.vx + Math.sin(t * 3 + p.r) * 16) * dt; p.y += p.vy * dt; p.r += p.q * dt; if (p.y > h + 12) return;
          x.save(); x.translate(p.x, p.y); x.rotate(p.r * .6); x.scale(1, Math.cos(p.r)); x.globalAlpha = out * (Math.cos(p.r) > 0 ? 1 : .72); x.fillStyle = p.c;
          if (p.round) { x.beginPath(); x.arc(0, 0, p.s * .42, 0, TAU); x.fill(); } else x.fillRect(-p.s / 2, -p.s * .32, p.s, p.s * .64); x.restore();
        });
        return t < 4.6;
      };
    },
    coins: function (w, h) {
      var N = 58, P = [], tw = [];
      for (var i = 0; i < N; i++) P.push({ x: rnd(.06, .94) * w, y: -30, vx: rnd(-34, 34), vy: rnd(20, 160), r: rnd(11, 18), a: R() * 6, q: rnd(5, 12), d: i * .04 + rnd(0, .12), f: h - rnd(8, 30) - Math.max(0, i - 24) * .7, still: false });
      function coin(x, c) {
        var k = Math.cos(c.a), wd = Math.max(.09, Math.abs(k)), th = c.r * .17 * Math.sin(c.a), r = c.r;
        x.save(); x.translate(c.x, c.y); x.rotate(c.tilt || 0);
        x.fillStyle = '#9a5f0c'; x.beginPath(); x.ellipse(th, 0, r * wd, r, 0, 0, TAU); x.fill(); x.fillRect(Math.min(0, th), -r, Math.abs(th), r * 2);
        x.scale(wd, 1); var g = x.createLinearGradient(-r, -r, r, r); g.addColorStop(0, '#fff3b8'); g.addColorStop(.38, '#ffcf4a'); g.addColorStop(.62, '#e79c1c'); g.addColorStop(1, '#ffdf7c');
        x.fillStyle = g; x.beginPath(); x.arc(0, 0, r, 0, TAU); x.fill(); x.strokeStyle = 'rgba(150,90,10,.75)'; x.lineWidth = r * .09; x.beginPath(); x.arc(0, 0, r * .77, 0, TAU); x.stroke();
        x.strokeStyle = '#8f5608'; x.lineWidth = r * .15; x.lineJoin = x.lineCap = 'round'; x.beginPath(); x.moveTo(-r * .46, r * .28); x.lineTo(-r * .14, -r * .04); x.lineTo(r * .08, r * .16); x.lineTo(r * .46, -r * .32); x.stroke(); x.restore();
      }
      return function (x, t, dt) {
        x.globalAlpha = clamp((4.8 - t) / .6);
        P.forEach(function (c) {
          if (t < c.d) return;
          if (!c.still) { c.vy += 1150 * dt; c.x += c.vx * dt; c.y += c.vy * dt; c.a += c.q * dt; if (c.x < c.r || c.x > w - c.r) { c.vx *= -1; c.x = Math.max(c.r, Math.min(w - c.r, c.x)); }
            if (c.y > c.f) { c.y = c.f; if (R() < .6) tw.push({ x: c.x + rnd(-6, 6), y: c.y - c.r * .6, l: 1 }); if (Math.abs(c.vy) < 170) { c.still = true; c.a = rnd(-.75, .75); c.tilt = rnd(-.5, .5); } else { c.vy *= -.42; c.vx *= .8; c.q *= .8; } } }
          coin(x, c);
        });
        var al = x.globalAlpha; if (R() < dt * 9 && t > 1.4) { var c = P[R() * N | 0]; if (c.still) tw.push({ x: c.x + rnd(-8, 8), y: c.y - rnd(0, 10), l: 1 }); }
        x.globalCompositeOperation = 'lighter'; x.fillStyle = '#fff'; tw = tw.filter(function (s) { s.l -= dt * 2.4; if (s.l <= 0) return false; var k = Math.sin(s.l * Math.PI); dab(x, '255,235,160', s.x, s.y, 17 * k, al * .8); x.globalAlpha = al; star4(x, s.x, s.y, 11 * k, .2); return true; }); x.globalCompositeOperation = 'source-over';
        return t < 4.8;
      };
    },
    fireworks: function (w, h) {
      var C = [['255,90,80', '#ff8a78'], ['255,205,90', '#ffe39a'], ['90,185,255', '#a9dcff'], ['255,120,205', '#ffb3e2'], ['110,235,170', '#b4f7d3']], S = [], shells = [], B = [[.28, .30, 0], [.74, .20, .45], [.50, .42, .95], [.17, .50, 1.45], [.83, .46, 1.7], [.42, .17, 2.15], [.64, .30, 2.45], [.5, .36, 2.75]];
      B.forEach(function (b, i) { shells.push({ x: b[0] * w, y: b[1] * h, t: b[2], c: C[i % 5], kind: i === 7 ? 2 : i % 3, done: false }); });
      function burst(b) {
        var n = b.kind === 1 ? 46 : b.kind === 2 ? 130 : 96, v = rnd(150, 200) * (b.kind === 2 ? 1.25 : 1), c = b.kind === 2 ? C[1] : b.c, c2 = C[(C.indexOf(b.c) + 2) % 5];
        for (var i = 0; i < n; i++) { var a = i / n * TAU + rnd(-.04, .04), k = b.kind === 1 ? 1 : Math.sqrt(R()) * .95 + .08, inner = b.kind === 0 && k < .5; S.push({ x: b.x, y: b.y, vx: Math.cos(a) * v * k, vy: Math.sin(a) * v * k * (b.kind === 1 ? .55 : 1), l: 1, d: b.kind === 2 ? rnd(.42, .6) : rnd(.7, 1.05), g: b.kind === 2 ? 62 : 48, c: inner ? c2 : c, tr: [], tw: R() * 9 }); }
      }
      return function (x, t, dt) {
        x.globalAlpha = .62 * Math.min(clamp(t * 4), clamp((5.1 - t) / .6)); x.fillStyle = '#040a18'; x.fillRect(0, 0, w, h);
        x.globalCompositeOperation = 'lighter'; x.lineCap = 'round';
        shells.forEach(function (b) {
          var k = (t - b.t) / .5; if (k < 0) return;
          if (k < 1) { var e = ease(k), y = h + (b.y - h) * e; for (var i = 0; i < 9; i++) dab(x, '255,215,150', b.x + Math.sin(k * 20 + i) * 1.2, y + i * 7 * (1 - k * .6), 6 - i * .5, .8 * (1 - i / 9)); }
          else { if (!b.done) { b.done = true; burst(b); } var f = 1 - (t - b.t - .5) * 3.2; if (f > 0) dab(x, b.c[0], b.x, b.y, 120, f * .6); }
        });
        S = S.filter(function (s) {
          s.l -= dt * s.d; if (s.l <= 0) return false; var d = Math.pow(.17, dt); s.vx *= d; s.vy = s.vy * d + s.g * dt; s.tr.unshift(s.x, s.y); if (s.tr.length > 14) s.tr.length = 14; s.x += s.vx * dt; s.y += s.vy * dt;
          var k = s.l < .4 ? (.35 + .65 * Math.abs(Math.sin(t * 17 + s.tw))) * s.l * 2.5 : 1; k *= clamp((1 - s.l) / s.d * 7); x.globalAlpha = k * .8; x.strokeStyle = s.c[1]; x.lineWidth = 1.7; x.beginPath(); x.moveTo(s.x, s.y); for (var i = 0; i < s.tr.length; i += 2) x.lineTo(s.tr[i], s.tr[i + 1]); x.stroke(); dab(x, s.c[0], s.x, s.y, 6, k); return true;
        });
        x.globalCompositeOperation = 'source-over'; return t < 5.1;
      };
    },
    rocket: function (w, h) {
      var odd = false, puff = [], fire = [], streak = []; for (var i = 0; i < 26; i++) streak.push({ x: R() * w, y: R() * h, v: rnd(500, 1000), n: rnd(18, 60) });
      function ship(x, s, t) {
        x.save(); x.scale(s, s); var g = x.createLinearGradient(-15, 0, 15, 0); g.addColorStop(0, '#b9cbe0'); g.addColorStop(.32, '#fff'); g.addColorStop(.62, '#eef4fb'); g.addColorStop(1, '#8ea6c2');
        x.fillStyle = '#c4202f'; x.beginPath(); x.moveTo(-12, 12); x.quadraticCurveTo(-29, 24, -26, 45); x.lineTo(-11, 34); x.fill(); x.fillStyle = '#8f1522'; x.beginPath(); x.moveTo(12, 12); x.quadraticCurveTo(29, 24, 26, 45); x.lineTo(11, 34); x.fill();
        x.fillStyle = '#4a5b70'; x.beginPath(); x.moveTo(-8, 34); x.lineTo(8, 34); x.lineTo(11, 43); x.lineTo(-11, 43); x.fill();
        x.fillStyle = g; x.beginPath(); x.moveTo(0, -52); x.bezierCurveTo(20, -28, 19, 12, 11, 36); x.lineTo(-11, 36); x.bezierCurveTo(-19, 12, -20, -28, 0, -52); x.fill();
        x.save(); x.clip(); var r = x.createLinearGradient(-15, 0, 15, 0); r.addColorStop(0, '#c4202f'); r.addColorStop(.35, '#ff5a64'); r.addColorStop(1, '#a01826'); x.fillStyle = r; x.fillRect(-20, -56, 40, 25); x.fillStyle = '#1f62c4'; x.fillRect(-20, 21, 40, 6); x.restore();
        x.fillStyle = '#8199b5'; x.beginPath(); x.arc(0, -10, 8.6, 0, TAU); x.fill(); var c = x.createRadialGradient(-2.5, -13, 1, 0, -10, 7); c.addColorStop(0, '#d6f3ff'); c.addColorStop(.5, '#3f9be8'); c.addColorStop(1, '#0f3f80'); x.fillStyle = c; x.beginPath(); x.arc(0, -10, 6.3, 0, TAU); x.fill();
        x.fillStyle = '#d32a39'; x.beginPath(); x.moveTo(-2.4, 14); x.lineTo(2.4, 14); x.lineTo(2.8, 47); x.lineTo(-2.8, 47); x.fill(); x.restore();
      }
      return function (x, t, dt) {
        var out = clamp((4.4 - t) / .6), k = Math.max(0, t - .75), y = h - 66 - 120 * Math.pow(k, 2.5), cx = w * .5 + Math.sin(t * 46) * (t < 1.7 ? 1.7 : .5), nz = y + 50;
        x.globalAlpha = .55 * Math.min(clamp(t * 4), out); x.fillStyle = '#06122a'; x.fillRect(0, 0, w, h);
        if (k > .7) { x.strokeStyle = '#cfe4ff'; x.lineWidth = 1.2; streak.forEach(function (s) { s.y = (s.y + s.v * dt) % (h + 60); x.globalAlpha = .4 * out * clamp((k - .7) * 2); x.beginPath(); x.moveTo(s.x, s.y); x.lineTo(s.x, s.y - s.n); x.stroke(); }); }
        if (t > .25 && nz > -180) {
          for (var i = 0; i < 3; i++) fire.push({ x: cx + rnd(-6, 6), y: nz, vx: rnd(-16, 16), vy: rnd(210, 380), l: 1, s: rnd(9, 15) });
          var low = nz > h - 190; if ((odd = !odd)) for (i = 0; i < 2; i++) puff.push({ x: cx + rnd(-8, 8), y: Math.min(h - 4, nz + rnd(20, 60)), vx: low ? rnd(-190, 190) : rnd(-22, 22), vy: low ? rnd(-22, 6) : rnd(0, 40), r: rnd(8, 15), l: 1, c: 214 + R() * 36 | 0 });
        }
        puff = puff.filter(function (p) { p.l -= dt * .42; if (p.l <= 0) return false; p.vx *= Math.pow(.2, dt); p.x += p.vx * dt; p.y += p.vy * dt; p.r += 21 * dt; dab(x, p.c > 238 ? '240,245,252' : p.c > 226 ? '208,219,233' : '172,188,208', p.x, p.y, p.r * 2.1, Math.min(.95, p.l * 1.3) * out); return true; });
        x.globalCompositeOperation = 'lighter'; if (t > .25) dab(x, '255,150,60', cx, nz + 14, 74, .7 * out);
        fire = fire.filter(function (f) { f.l -= dt * 3.4; if (f.l <= 0) return false; f.x += f.vx * dt; f.y += f.vy * dt; dab(x, f.l > .66 ? '255,240,190' : f.l > .34 ? '255,165,50' : '235,60,20', f.x, f.y, f.s * (.4 + f.l), f.l * .9 * out); return true; });
        x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1; x.save(); x.translate(cx, y); ship(x, 1.12, t); x.restore(); return t < 4.4;
      };
    }
  };
  window.RewardFx = { line: function (k) { return LINES[k](); }, party: function (k, w, h) { return PARTY[k](w, h); } };
})();
