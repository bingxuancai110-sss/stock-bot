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
city:`float sky(float x,float l,out float id,out float fx){float q=x*(17.-l*3.6)+l*17.3;id=floor(q);fx=fract(q);float a=h1(id*1.3+l*11.);float ht=(.115-.018*l)+(.235-.045*l)*a*a+.05*h1(floor(q*.35)+l);float d=abs(fx-.5);if(a>.78)ht+=.030*step(d,.20)+.045*S(.05,.0,d);else if(a>.5)ht+=.012*step(d,.30);return ht*step(d,.485);}
vec3 skin(vec2 u,vec2 p){float hz=.155;float wt=step(u.y,hz);float y=mix(u.y-hz,(hz-u.y)*1.5,wt);float x=p.x+wt*(n(vec2(p.x*5.,u.y*170.+T*1.1))-.5)*.030*(.3+y*7.);
 vec3 c=mix(vec3(.13,.09,.30),vec3(.010,.014,.052),S(.0,.62,y));c+=vec3(.42,.20,.42)*exp(-y*8.)*.42+vec3(.05,.30,.46)*exp(-length(vec2(x-.56,y*1.5))*4.6)*.55;
 vec2 g=floor(p*150.);c+=step(.9950,h(g))*S(.42,.12,length(fract(p*150.)-.5))*1.5*S(.45,.9,u.y)*(.30+.25*sin(T*1.4+h(g+3.)*40.));
 for(int L=0;L<3;L++){float l=float(L),id,fx;float ht=sky(x,l,id,fx);float b=S(ht+.002,ht-.002,y)*step(.001,ht);vec3 bc=mix(vec3(.105,.095,.26),vec3(.012,.016,.050),l*.5);bc+=vec3(.26,.14,.30)*exp(-y*14.)*(.55-.2*l);bc*=1.+.35*S(.35,.5,fx);c=mix(c,bc,b);
  vec2 wq=vec2(fx*(7.+l*2.),y*(150.-l*22.));vec2 wi=floor(wq),wf=fract(wq);float r=h(wi+id*7.+l*31.);float on=step(.74,r)*step(.2,h1(id*3.7+l));float wn=S(.5,.12,abs(wf.x-.5))*S(.46,.10,abs(wf.y-.5));vec3 wc=r>.965?vec3(.55,.85,1.):vec3(1.,.76,.44);c+=wc*wn*on*b*step(y,ht-.010)*step(.004,y)*(.20+.15*l)*(.75+.25*sin(T*.5+r*90.));}
 c=mix(c,c*.50+vec3(.012,.020,.055),wt);c+=vec3(.75,.55,.60)*S(.004,.0,abs(u.y-hz))*.16;c*=1.-.45*wt*S(.0,.2,y);return c;}`,
snow:`vec3 skin(vec2 u,vec2 p){vec3 c=mix(vec3(.17,.33,.48),vec3(.014,.038,.105),S(.12,.95,u.y));vec2 g=floor(p*170.);c+=step(.9950,h(g))*S(.42,.12,length(fract(p*170.)-.5))*1.5*S(.45,.9,u.y)*(.40+.3*sin(T*1.6+h(g+3.)*40.));
 float au=fb(vec2(p.x*2.2+T*.04,T*.04));float ay=.70+.17*(au-.5)+.05*sin(p.x*5.+T*.15);float cu=S(.0,.03,u.y-ay)*exp(-(u.y-ay)*6.)*(.62+.38*n(vec2(p.x*30.+T*.25,1.)));c+=mix(vec3(.10,.78,.60),vec3(.32,.34,.92),S(.0,.25,u.y-ay))*cu*.34;
 float far=.265+.10*ridge(p.x+.3,2.4,7.)-.02;c=mix(c,mix(vec3(.12,.25,.39),vec3(.20,.37,.53),S(.0,.10,far-u.y)),S(far+.002,far-.002,u.y));
 float top=-1.,ri=0.,pk=0.;for(int j=0;j<2;j++){vec3 q=j==0?vec3(.47,.470,.94):vec3(.17,.330,.80);float k=float(j);float dx=p.x-q.x;float ax=abs(dx);float yy=q.y-ax*q.z*(1.-.42*S(.0,.42,ax))+(fb(vec2(p.x*7.+k*3.,k))-.48)*.085*S(.0,.07,ax)+(fb(vec2(p.x*34.,k+4.))-.5)*.014;if(yy>top){top=yy;pk=q.y;ri=dx-(q.y-u.y)*.20+(fb(vec2(u.y*9.+k*5.,k))-.5)*.15*S(.0,.10,q.y-u.y);}}
 float m=S(top+.0016,top-.0016,u.y),dp=pk-u.y;float a1=fb(vec2(p.x*11.+ri*9.,u.y*6.-abs(ri)*16.)),a2=fb(vec2(p.x*30.+ri*26.,u.y*15.-abs(ri)*30.));float lt=S(.010,-.012,ri+(a1-.5)*.12*S(.02,.12,dp));lt=clamp(lt*(.70+.75*(a2-.35))+.10,0.,1.);
 vec3 sn=mix(vec3(.125,.225,.365),vec3(.60,.72,.85),lt);float rk=S(.56,.68,a2+.18*S(.05,.24,dp)-.06*lt);vec3 mc=mix(sn,mix(vec3(.045,.095,.165),vec3(.13,.21,.31),lt),rk*.8);mc=mix(mc,vec3(.13,.27,.41),S(.10,.30,dp)*.80);c=mix(c,mc,m);
 for(int L=0;L<2;L++){float l=float(L);float b=.165-.075*l+.035*sin(p.x*(4.-l)+2.+l*2.4);float x=p.x*(58.-l*20.)+l*9.;float id=floor(x);float fx=abs(fract(x)-.5);float ht=(.024+.016*l)*(.45+.75*h1(id+l*5.));float yy=(u.y-b)/ht;float tr=max(S(.52*(1.-yy)+.04,.52*(1.-yy)-.08,fx)*step(yy,1.),S(b+.002,b-.002,u.y));c=mix(c,mix(vec3(.045,.115,.185),vec3(.012,.040,.075),l),tr);c+=vec3(.15,.28,.40)*S(.055,.0,abs(u.y-b+.02))*fb(vec2(p.x*3.+T*.03,u.y*9.+l*4.))*(.42-.2*l);}
 for(int i=0;i<30;i++){float f=float(i);float y=fract(h1(f)-T*(.025+.03*h1(f+1.)));float x=fract(h1(f+2.)+.03*sin(T*.6+f)+T*.006)*.8;float r=.0011+.0021*h1(f+6.);c+=S(r,r*.2,length(p-vec2(x,y)))*.5;}return c;}`,
onyx:`vec3 skin(vec2 u,vec2 p){vec2 q=p*1.7;vec2 w=vec2(fb(q+T*.02),fb(q+5.2-T*.015));vec2 w2=vec2(fb(q+3.*w+1.7),fb(q+3.*w+9.2));float f=fb(q+3.2*w2);
 vec3 c=mix(vec3(.018,.017,.022),vec3(.085,.078,.082),f*f*1.6);float v=abs(f-.5+.05*sin(w.x*9.));float ln=S(.011,.0,v);float v2=abs(fract(f*7.)-.5);float fine=S(.05,.0,v2)*S(.35,.6,w2.x);
 float sh=.35+.65*pow(.5+.5*sin((p.x+p.y*.7)*5.-T*.7+w.x*6.),3.);vec3 au=mix(vec3(.45,.25,.06),vec3(1.,.83,.45),sh);c=mix(c,au,ln*.95);c+=au*fine*.17;c+=au*exp(-v*42.)*.12;
 vec2 g=p*95.;float sp=step(.988,h(floor(g)))*S(.4,.0,length(fract(g)-.5))*exp(-v*13.);c+=vec3(1.,.85,.5)*sp*(.4+.6*sin(T*3.+h(floor(g)+2.)*50.));return c;}`,
mint:`vec3 skin(vec2 u,vec2 p){float si=fb(vec2(p.x*1.5+p.y*1.1,p.y*.7-p.x*.5)+T*.012);float fo=.5+.5*sin((p.x*.9+p.y*1.5)*4.6+si*5.);
 vec3 c=mix(vec3(.004,.042,.034),vec3(.018,.165,.122),fo*fo*.8+.12*u.y);c+=vec3(.05,.20,.14)*pow(fo,9.)*.55;
 float w=.150,gd=0.,tn=0.;vec2 q=p+vec2(.02,.0);
 for(int k=0;k<4;k++){float row=floor(q.y/(w*.5))-1.+float(3-k);float sh=mod(row,2.)*.5;float cx=(floor(q.x/w-sh)+.5+sh)*w;float d=length(q-vec2(cx,row*w*.5));if(d<w*.5){float r=d/w;gd=S(.0105,.0,abs(r-.490))+.75*S(.008,.0,abs(r-.375))+.55*S(.007,.0,abs(r-.265))+.4*S(.006,.0,abs(r-.160));tn=r;}}
 float li=pow(.5+.5*cos(p.x*4.2-p.y*3.-T*.42+si*2.),5.);float ed=S(.62,-.02,u.y)*.55+S(.15,1.1,u.x)*.45;
 vec3 au=mix(vec3(.40,.27,.08),vec3(1.,.86,.52),li);c+=au*gd*(.17+.60*li)*ed;c*=.92+.16*tn;return c;}`,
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

/* 走勢線的質感八種。線的位置和形狀不變，加工只在線旁邊幾個像素和線下一小段漸層，數字和圖例都不蓋到。
   RewardFx.line(kind) -> draw(ctx, 取樣點, 秒)；不動的部分先畫成一張圖，每格只補光。 */
(function () {
  'use strict';
  // edge 線的暗邊、ink 線身 (左到右)、pool 線下的光、lit 走過去那道光
  var LOOKS = {
    stardust: { edge: '#39407c', ink: ['#aebcff', '#fff', '#ffe3a1', '#fff', '#c5ccff'], pool: '150,170,255', lit: '#fff' },
    bolt: { edge: '#123a72', ink: ['#5db4ff', '#eaf7ff', '#7fb2ff', '#eaf7ff'], pool: '64,150,255', lit: '#fff' },
    neon: { edge: '#5a1450', ink: ['#ff63c4', '#f29bff', '#55d8ff'], pool: '225,90,215', lit: '#fff' },
    ice: { edge: '#2c6f9b', ink: ['#d9f3ff', '#8fd6f7', '#f6fdff', '#a5def8'], pool: '130,215,255', lit: '#fff' },
    fire: { edge: '#7a1c05', ink: ['#ff7a2a', '#ffc35a', '#ff8430', '#ffd27a'], pool: '255,96,30', lit: '#fff3c4' },
    water: { edge: '#0a5a78', ink: ['#5fdcec', '#d7fbff', '#63bdf5'], pool: '40,190,220', lit: '#fff' },
    rainbow: { edge: '#39406a', ink: ['#fff', '#fff'], pool: '170,190,255', lit: '#fff' },
    gold: { edge: '#5c3a04', ink: ['#d59a24', '#ffe08a', '#d59a24'], pool: '240,180,60', lit: '#fffbe6' }
  };
  var BANDS = ['#ff7f86', '#ffb765', '#ffec86', '#86e2a4', '#78b9ff', '#b797ff'], POOL = 58, COAT = 1.2;
  function trace(x, L, a, b, dy) { x.beginPath(); for (var i = a; i <= b; i++) { if (i === a) x.moveTo(L[i].x, L[i].y + dy); else x.lineTo(L[i].x, L[i].y + dy); } }
  function line(x, L, width, color, alpha, dy) { x.lineWidth = width; x.globalAlpha = alpha; x.strokeStyle = color; trace(x, L, 0, L.length - 1, dy || 0); x.stroke(); }
  function blend(x, L, colors) { var g = x.createLinearGradient(L[0].x, 0, L[L.length - 1].x, 0); colors.forEach(function (c, i) { g.addColorStop(i / (colors.length - 1), c); }); return g; }
  function star(x, px, py, r, points, thin, turn) {
    x.beginPath();
    for (var i = 0; i < points * 2; i++) { var q = i * Math.PI / points + (turn || 0), k = i % 2 ? r * thin : r; x.lineTo(px + Math.sin(q) * k, py - Math.cos(q) * k); }
    x.closePath();
  }
  function dab(x, px, py, r, rgb, a) { var g = x.createRadialGradient(px, py, 0, px, py, r); g.addColorStop(0, 'rgba(' + rgb + ',' + a + ')'); g.addColorStop(1, 'rgba(' + rgb + ',0)'); x.globalAlpha = 1; x.fillStyle = g; x.fillRect(px - r, py - r, r * 2, r * 2); }
  function mix(a, b, k) { return 'rgb(' + a.map(function (v, i) { return Math.round(v + (b[i] - v) * k); }).join(',') + ')'; }

  function fixed(x, L, kind, look) {
    var end = L.length - 1, i, g;
    // 線下的光：每一直條從線往下淡掉，像材質把光映在下面。
    for (i = 0; i < end; i++) {
      var y = L[i].y, fade = Math.min(1, i / 16, (end - i) / 16), k = kind === 'water' ? .75 + .25 * Math.sin(i * .21) * Math.sin(i * .083) : kind === 'ice' ? .72 + .28 * ((i * 53 % 17) / 17) : 1;
      g = x.createLinearGradient(0, y, 0, y + POOL); g.addColorStop(0, 'rgba(' + look.pool + ',' + .46 * k * fade + ')'); g.addColorStop(.35, 'rgba(' + look.pool + ',' + .17 * k * fade + ')'); g.addColorStop(1, 'rgba(' + look.pool + ',0)');
      x.globalAlpha = 1; x.fillStyle = g; x.fillRect(L[i].x, y, L[i + 1].x - L[i].x + .02, POOL);
    }
    [[13, .06], [9, .10], [6.5, .16]].forEach(function (w) { line(x, L, w[0], 'rgb(' + look.pool + ')', w[1]); });
    if (kind === 'rainbow') { line(x, L, 11, look.edge, .35, 4.6); BANDS.forEach(function (c, n) { line(x, L, 1.75, c, .95 - n * .07, 2.3 + n * 1.5); }); }
    else line(x, L, 5, '#020814', .4, 1.6);
    line(x, L, 4.6, look.edge, 1, .3);
    if (kind === 'gold' || kind === 'ice') {
      // 金屬和冰有平面感：每一小段照角度決定亮或暗。
      var dark = kind === 'gold' ? [176, 116, 18] : [104, 184, 224], light = kind === 'gold' ? [255, 240, 178] : [255, 255, 255];
      x.lineWidth = 3.4; x.globalAlpha = 1;
      for (i = 0; i < end; i += 2) { var b = L[Math.min(end, i + 3)], tilt = Math.atan2(b.y - L[i].y, b.x - L[i].x); x.strokeStyle = mix(dark, light, Math.pow(.5 + .5 * Math.cos(tilt * 2.6 + .9 + i * .012), 1.4)); trace(x, L, i, Math.min(end, i + 2), 0); x.stroke(); }
    } else line(x, L, 3.4, blend(x, L, look.ink), 1);
    line(x, L, 1, '#fff', kind === 'neon' ? .95 : .7, kind === 'neon' ? 0 : -.9);
    if (kind === 'ice') {
      // 結在線上的霜，長短固定，不會飄。
      x.strokeStyle = '#eefaff'; x.lineWidth = .9;
      for (i = 5; i < end - 10; i += 3) { var h = 1.6 + (i * 37 % 13) * .24, lean = (i * 13 % 7 - 3) * .5; x.globalAlpha = .6; x.beginPath(); x.moveTo(L[i].x, L[i].y - 2); x.lineTo(L[i].x + lean, L[i].y - 2 - h); x.stroke(); }
    }
  }
  // 一道光沿著線走過去，線下的影子跟著亮，走完停幾秒。
  function sheen(x, L, t, every, look, width) {
    var end = L.length - 1, at = (t % every) / 2.4 * (end + 90) - 45, half = 40, mid = L[Math.max(0, Math.min(end, Math.round(at)))];
    if (at > end + half) return;
    if (at > 0 && at < end) { x.save(); x.beginPath(); trace(x, L, Math.max(0, Math.round(at - half)), Math.min(end, Math.round(at + half)), 0); x.lineTo(Math.min(L[end].x, mid.x + 60), mid.y + 90); x.lineTo(Math.max(L[0].x, mid.x - 60), mid.y + 90); x.clip(); dab(x, mid.x, mid.y, 44, look.pool, .42); x.restore(); }
    x.strokeStyle = look.lit; x.lineWidth = width;
    for (var i = Math.max(0, Math.ceil(at - half)); i < Math.min(end, at + half); i += 2) { var k = 1 - Math.abs(i - at) / half; x.globalAlpha = k * k; trace(x, L, i, Math.min(end, i + 2), 0); x.stroke(); }
  }
  function flames(x, L, t, tall, color, alpha, seed) {
    var end = L.length - 1, i; x.fillStyle = color; x.globalAlpha = alpha; x.beginPath(); x.moveTo(L[0].x, L[0].y);
    for (i = 0; i <= end; i += 2) { var h = Math.sin(i * .33 + t * 2.3 + seed) + Math.sin(i * .87 - t * 3.6 + seed) * .7 + Math.sin(i * .12 + t * 1.3); x.lineTo(L[i].x + Math.sin(i * .5 + t * 2) * .8, L[i].y - 1 - Math.max(0, h + .8) * tall); }
    for (i = end; i >= 0; i -= 2) x.lineTo(L[i].x, L[i].y); x.closePath(); x.fill();
  }
  var MOVES = {
    stardust: function (x, L, t, look) {
      for (var i = 0; i < 15; i++) {
        var p = L[Math.round((i + .5) / 15 * (L.length - 1))], a = Math.max(0, Math.sin(t * .85 + i * 2.4)), dy = i * 5 % 11 - 5, r = 2.6 + i * 7 % 5 * .75;
        if (a < .05) continue; x.fillStyle = i % 3 ? '#fff' : '#ffe7a8'; x.globalAlpha = a * a; star(x, p.x, p.y + dy, r * (.6 + .4 * a), 4, .2); x.fill();
      }
      sheen(x, L, t, 6, look, 3.6);
    },
    bolt: function (x, L, t, look) {
      sheen(x, L, t, 5, look, 3.6);
      var end = L.length - 1, at = (t % 5) / 2.4 * (end + 90) - 20, beat = Math.floor(t * 13);
      if (at > end + 70) return;
      for (var n = 0; n < 2; n++) {
        x.strokeStyle = n ? '#8fc8ff' : '#f4fbff'; x.lineWidth = n ? .9 : 1.2; x.globalAlpha = n ? .7 : .95; x.beginPath();
        for (var i = Math.max(0, Math.round(at - 75)), first = true; i <= Math.min(end, at); i += 4) { var j = Math.sin(i * 12.9 + beat * 7.3 + n * 40) * 5.5; if (first) x.moveTo(L[i].x, L[i].y + j); else x.lineTo(L[i].x, L[i].y + j); first = false; }
        x.stroke();
      }
    },
    neon: function (x, L, t, look) { line(x, L, 9, blend(x, L, ['#ff5cc0', '#36c9ff']), .12 + .09 * Math.sin(t * 1.2)); sheen(x, L, t, 6, look, 3.4); },
    ice: function (x, L, t, look) {
      sheen(x, L, t, 6, look, 3.6); x.fillStyle = '#fff';
      for (var i = 0; i < 6; i++) { var p = L[Math.round((i + .5) / 6 * (L.length - 1))], a = Math.max(0, Math.sin(t * .8 + i * 1.9)); x.globalAlpha = a * a * a; star(x, p.x, p.y - 4, 3.2, 4, .16); x.fill(); }
    },
    fire: function (x, L, t, look) {
      flames(x, L, t, 3.1, '#ff5a1c', .42, 0); flames(x, L, t * 1.15, 1.9, '#ffc04a', .5, 2);
      line(x, L, 2.6, blend(x, L, look.ink), 1);
      for (var i = 0; i < 9; i++) { var c = t * .45 + i * .37, a = c % 1, p = L[Math.floor(Math.abs(Math.sin((Math.floor(c) + 1) * 12.7 + i * 5.1)) * (L.length - 1))]; x.globalAlpha = (1 - a) * .9; x.fillStyle = a < .4 ? '#ffe09a' : '#ff8a3c'; x.beginPath(); x.arc(p.x + Math.sin(a * 5 + i) * 3, p.y - 4 - a * 15, 1.1 * (1 - a * .5), 0, 7); x.fill(); }
      sheen(x, L, t, 6, look, 3);
    },
    water: function (x, L, t, look) {
      x.save(); trace(x, L, 0, L.length - 1, 0); x.lineTo(L[L.length - 1].x, 9999); x.lineTo(L[0].x, 9999); x.clip();
      for (var n = 0; n < 3; n++) { x.strokeStyle = '#c9f8ff'; x.lineWidth = 1.1 - n * .2; x.globalAlpha = .55 - n * .15; x.beginPath(); for (var i = 0; i < L.length; i += 2) { var y = L[i].y + 6 + n * 7 + Math.sin(i * (.15 - n * .02) - t * (1.5 - n * .3) + n * 2) * (2 + n * .4); if (i) x.lineTo(L[i].x, y); else x.moveTo(L[i].x, y); } x.stroke(); }
      x.restore(); sheen(x, L, t, 6, look, 3.4);
    },
    rainbow: function (x, L, t, look) { sheen(x, L, t, 6, look, 4); },
    gold: function (x, L, t, look) {
      sheen(x, L, t, 5, look, 3.8); var at = (t % 5) / 2.4 * (L.length + 89) - 45, p = L[Math.round(at)];
      if (p) { x.fillStyle = '#fffbe6'; x.globalAlpha = Math.min(1, at / 20, (L.length - at) / 20); star(x, p.x, p.y, 8, 4, .1); x.fill(); }
    }
  };
  // 線尾的小圖案，6px 以內，蓋在原本的圓點上。
  function badge(x, p, kind, look, t) {
    var X = p.x, Y = p.y, i, a = .5 + .5 * Math.sin(t * 1.7);
    dab(x, X, Y, 13 + a * 3, look.pool, .55 + a * .25);
    x.globalAlpha = 1; x.lineWidth = 1.2; x.strokeStyle = look.edge; x.fillStyle = look.ink[1] || '#fff';
    if (kind === 'stardust') { star(x, X, Y, 6.6, 5, .5, 0); x.fillStyle = '#fff1c2'; }
    else if (kind === 'bolt') { x.beginPath(); [[1.4, -7], [-4, 1], [-.6, 1], [-1.6, 7], [4.2, -1.6], [.8, -1.6]].forEach(function (q) { x.lineTo(X + q[0], Y + q[1]); }); x.closePath(); x.fillStyle = '#fff'; }
    else if (kind === 'fire' || kind === 'water') { var up = kind === 'fire' ? 7.4 : 7; x.beginPath(); x.moveTo(X, Y - up); x.bezierCurveTo(X + 1.5, Y - 3.4, X + 5, Y - 1, X + 4.6, Y + 1.8); x.arc(X, Y + 1.6, 4.6, 0, Math.PI); x.bezierCurveTo(X - 5, Y - 1, X - 1.5, Y - 3.4, X, Y - up); x.closePath(); }
    else if (kind === 'ice') {
      x.strokeStyle = '#fff'; x.lineWidth = 1.5; x.beginPath();
      for (i = 0; i < 6; i++) { var c = Math.cos(i * Math.PI / 3 + .52), s = Math.sin(i * Math.PI / 3 + .52); x.moveTo(X, Y); x.lineTo(X + c * 6.6, Y + s * 6.6); x.moveTo(X + c * 4 - s * 2, Y + s * 4 + c * 2); x.lineTo(X + c * 3, Y + s * 3); x.lineTo(X + c * 4 + s * 2, Y + s * 4 - c * 2); }
      x.stroke(); return;
    } else if (kind === 'rainbow') { x.lineWidth = 1.6; BANDS.forEach(function (c, n) { x.strokeStyle = c; x.beginPath(); x.arc(X, Y, 5.2, n * 1.047 - 1.57, n * 1.047 - .5); x.stroke(); }); x.fillStyle = '#fff'; x.beginPath(); x.arc(X, Y, 3.3, 0, 7); x.fill(); return; }
    else if (kind === 'neon') { x.strokeStyle = '#6fe0ff'; x.lineWidth = 1.8; x.beginPath(); x.arc(X, Y, 5.2, 0, 7); x.stroke(); x.fillStyle = '#fff'; x.beginPath(); x.arc(X, Y, 2.3, 0, 7); x.fill(); return; }
    else { var g = x.createLinearGradient(X - 5, Y - 5, X + 5, Y + 5); g.addColorStop(0, '#fff6cf'); g.addColorStop(.5, '#f0bd48'); g.addColorStop(1, '#a96d0c'); x.beginPath(); x.moveTo(X, Y - 6.6); x.lineTo(X + 6.2, Y); x.lineTo(X, Y + 6.6); x.lineTo(X - 6.2, Y); x.closePath(); x.fillStyle = g; }
    x.stroke(); x.fill();
    if (kind === 'fire') { x.fillStyle = '#fff6c9'; x.beginPath(); x.arc(X, Y + 2.4, 2, 0, 7); x.fill(); }
    if (kind === 'water') { x.fillStyle = '#fff'; x.beginPath(); x.arc(X - 1.6, Y + 1.4, 1.3, 0, 7); x.fill(); }
  }
  window.RewardFx = { line: function (kind) {
    var look = LOOKS[kind], base = null, made = null, scale = 0, wide = 0;
    return function (x, L, t) {
      var c = x.canvas, k = x.getTransform().a, end = L.length - 1, w = c.width / k, h = c.height / k;
      if (made !== L || scale !== k || wide !== c.width) {
        base = document.createElement('canvas'); base.width = c.width; base.height = c.height; made = L; scale = k; wide = c.width;
        var pen = base.getContext('2d'); pen.scale(k, k); pen.lineJoin = pen.lineCap = 'round'; fixed(pen, L, kind, look);
      }
      if (t >= COAT) { x.globalAlpha = 1; x.drawImage(base, 0, 0, w, h); MOVES[kind](x, L, t - COAT, look); badge(x, L[end], kind, look, t); x.globalAlpha = 1; return; }
      // 進場：一個亮點把材質沿著原本的白線塗上去。
      var go = t / COAT, p = L[Math.round((go < .5 ? 2 * go * go : 1 - 2 * (1 - go) * (1 - go)) * end)];
      line(x, L, 2.6, '#fff', 1); x.globalAlpha = 1;
      x.save(); x.beginPath(); x.rect(0, 0, p.x, h); x.clip(); x.drawImage(base, 0, 0, w, h); x.restore();
      dab(x, p.x, p.y, 20, look.pool, .9); dab(x, p.x, p.y, 7, '255,255,255', 1);
    };
  } };
})();
