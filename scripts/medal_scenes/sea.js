SCENES.sea=`
const float F=1.0,HZ=.30;vec3 RO;
float bed(vec2 q){float side=S(1.0,5.5,abs(q.x-.2-.04*q.y));return .55*fb(q*.45)+.10*n2(q*2.6)+side*(.8+1.6*fb(q*.55+4.))*S(2.,5.,q.y)-.30;}
float sX(vec3 p){return (p.x-RO.x)/max(p.z-RO.z,.1)/F+.5;}
// 海床上的珊瑚和海草 (圓柱叢)
float coral(vec3 p,out float id){float d=9.;id=0.;vec2 b=floor(p.xz/.9);for(int i=0;i<=1;i++)for(int j=0;j<=1;j++){vec2 c=b+vec2(float(i),float(j))-step(fract(p.xz/.9),vec2(.5));float r=h2(c+2.);vec2 o=(c+.5+.5*(vec2(h2(c+5.),h2(c+7.))-.5))*.9;if(r<.38||abs(o.x-.2)<.75&&o.y<5.)continue;float g=growX((o.x-RO.x)/max(o.y-RO.z,.4)/F+.5);float y=p.y-bed(o)+.05;
  if(r<.74){float hh=(.30+.75*h2(c+9.))*g;vec2 q=p.xz-o;float a=atan(q.y,q.x);float e=length(q);float br=.045+.16*S(0.,hh,y)*(.6+.4*sin(a*7.+y*9.+r*40.));float k=max(e-br*(.35+.65*abs(sin(a*2.5+r*20.))),max(y-hh-.06*sin(a*5.+e*30.),-y));if(k<d){d=k*.55;id=r;}}
  else{float hh=(.8+1.8*h2(c+9.))*g;float sw=.16*sin(T*.7854+y*2.2+o.x*2.)*y*.6;vec2 q=p.xz-o-vec2(sw,.05*sin(y*4.));float w=.075*(1.-clamp(y/max(hh,.01),0.,1.))+.014+.010*sin(y*13.);float k=max(length(q*vec2(1.,2.2))-w,max(y-hh,-y));if(k<d){d=k*.6;id=r;}}}
 return d;}
// 鯨魚
const float SC=1.15;
vec3 wpos(){float k=S(.10,1.,DAY);return vec3(mix(6.4,.86,k*k*(3.-2.*k))+.10*sin(T*.7854),3.05+.10*sin(T*.7854+1.)-.5*(1.-k),7.2);}
vec3 toW(vec3 p){vec3 q=(p-wpos())/SC;q.xz=rot(.50)*q.xz;q.xy=rot(-.17+.03*sin(T*.7854))*q.xy;return q;}
vec3 toC(vec3 p){vec3 q=toW(p-vec3(-1.05,-1.12+.12*sin(T*.7854+2.),-1.1))/.40;return q;}
float el(vec3 p,vec3 r){float k=length(p/r);return k*(k-1.)/length(p/(r*r));}
float whale(vec3 q){float s=clamp((q.x+2.2)/4.6,0.,1.);float bend=.26*sin(T*.7854-s*3.0)*s*s;q.y-=bend;float e0=clamp(s/.34,0.,1.);float r=.60*pow(1.-(1.-e0)*(1.-e0),.62)*mix(1.,.10,pow(S(.26,1.,s),.80));float X=q.x-clamp(q.x,-2.2,2.4);float jaw=S(.34,.04,s);float d=(length(vec3(X,(q.y+.10*jaw)*(q.y<0.?1.:1.10+.25*jaw),q.z*(1.+.10*jaw)))-r)*.62;
 d=min(d,el(q-vec3(.62,.60,0.),vec3(.24,.13,.035)));
 vec3 f=q-vec3(-1.05,-.36,0.);f.z=abs(f.z)-.42;f.yz=rot(.62+.20*sin(T*.7854+.6))*f.yz;f.xz=rot(-.50)*f.xz;d=min(d,el(f-vec3(.12,0.,.62),vec3(.21,.045,.78))*.8);
 vec3 t=q-vec3(2.28,.05,0.);t.z=abs(t.z);t.xy=rot(-.35*cos(T*.7854-2.6))*t.xy;t.xz=rot(-.55)*t.xz;d=min(d,el(t-vec3(.08,0.,.36),vec3(.19,.035,.46))*.8);return d*SC;}
bool cf;float whl(vec3 p){float a=whale(toW(p));vec3 q=toC(p);float b=length(q)-3.2;b=b>.6?b*.40*SC:whale(q)*.40;cf=b<a;return min(a,b);}
float rays(vec2 q){float an=atan(q.x,-q.y);return pow(n2(vec2(an*9.+T*.10,T*.09)),2.)*.9+pow(n2(vec2(an*25.-T*.13,3.+T*.08)),2.)*.55;}
float caus(vec2 q){vec2 w=q+.35*vec2(n2(q*1.3+T*.25),n2(q*1.3-T*.22+5.));float a=1.-abs(2.*n2(w*1.8+T*.22)-1.),b=1.-abs(2.*n2(w*2.6-T*.2+9.)-1.);return pow(a*b,4.)*3.2;}
vec3 water(vec3 rd){float up=clamp(rd.y*1.05+.30,0.,1.);vec3 c=mix(vec3(.002,.016,.040),mix(vec3(.004,.060,.105),vec3(.020,.285,.385),up*up),.30+.70*DAY);c+=vec3(.20,.72,.78)*pow(up,5.)*(.10+.62*DAY);return c;}
vec3 scene(vec2 u){RO=vec3(.10*sin(T*.7854),1.25-.15*PUSH,-1.4*(1.-PUSH));vec3 rd=normalize(vec3((u.x-.5)*F,(u.y-HZ)*1.35*F,1.));vec3 fc=water(rd),c=fc;vec3 L=normalize(vec3(.20,1.,.10));
 float t=.6,id;int h=0;for(int i=0;i<170;i++){vec3 p=RO+rd*t;float a=(p.y-bed(p.xz))*.62;float d=a;int k=1;if(p.y<3.2&&t<17.){float e=coral(p,id);if(e<d){d=e;k=2;}}if(d<.0014*t){h=k;break;}t+=max(d,.0012*t);if(t>26.||(rd.y>0.&&p.y>4.6))break;}
 float tw=3.5;bool wh=false;if(DAY>.10)for(int i=0;i<80;i++){vec3 p=RO+rd*tw;float d=whl(p);if(d<.0015*tw){wh=true;break;}tw+=d*.9;if(tw>13.)break;}if(wh&&(h==0||tw<t)){h=3;t=tw;}
 if(h>0){vec3 p=RO+rd*t;vec2 e=vec2(.002*t+.001,0);vec3 n,al;float fr=frontX(sX(p));float w=S(0.,.04,fr)*S(.36,.08,fr);vec3 em=vec3(0.);float i2;
  if(h==1){n=normalize(vec3(bed(p.xz-e.xy)-bed(p.xz+e.xy),2.*e.x,bed(p.xz-e.yx)-bed(p.xz+e.yx)));float r=fb(p.xz*3.);al=mix(vec3(.10,.12,.10),vec3(.34,.33,.25),r)*(.75+.35*n2(vec2(p.x*22.+r*6.,p.z*9.)));em=vec3(.10,.95,.95)*w*S(.62,.9,n2(p.xz*7.))*.9;}
  else if(h==2){n=normalize(vec3(coral(p+e.xyy,i2)-coral(p-e.xyy,i2),coral(p+e.yxy,i2)-coral(p-e.yxy,i2),coral(p+e.yyx,i2)-coral(p-e.yyx,i2)));coral(p,id);float k=fract(id*37.);al=id>.74?vec3(.10,.42,.20):k<.35?vec3(.75,.22,.24):k<.65?vec3(.70,.32,.58):k<.85?vec3(.85,.48,.18):vec3(.25,.60,.65);al*=.45+.75*n2(p.xy*24.);float y=p.y-bed(p.xz);em=al*S(.15,.9,y)*(.32+1.1*BURST+(SN>0.?2.6*exp(-pow((length(p.xz-vec2(.9,7.))-SN*4.5)/.8,2.))*exp(-SN*.4):0.)+.35*S(0.,2.,SN))*(.25+.75*DAY)+vec3(.12,1.,.95)*w*.55;}
  else{whl(p);vec3 q=cf?toC(p):toW(p);n=normalize(vec3(whl(p+e.xyy)-whl(p-e.xyy),whl(p+e.yxy)-whl(p-e.yxy),whl(p+e.yyx)-whl(p-e.yyx)));float be=S(.0,-.20,q.y-.02*q.x)*S(1.7,.5,q.x);float gv=.72+.28*S(.2,.5,abs(fract(q.z*9.+q.y*3.)-.5));al=mix(vec3(.105,.165,.205)*(.7+.6*n2(q.xy*7.)),vec3(.80,.90,.90)*gv,be*.90);al*=1.-.55*S(.018,.0,abs(q.y+.13-.10*S(-1.0,-2.2,q.x)))*S(-.75,-1.0,q.x);al=mix(al,vec3(.35,.42,.42),S(.80,.9,n2(q.xz*13.+q.y*9.))*.4);float ey=length(q.xy-vec2(-1.18,-.04));al*=S(.022,.045,ey);if(SN>0.){vec2 gq=vec2(q.x*7.,atan(q.z,q.y)*4.2);vec2 gi=floor(gq);vec2 go=fract(gq)-.5-(vec2(h2(gi+3.),h2(gi+8.))-.5)*.55;float rr=h2(gi+1.);float ln=S(.05,.0,abs(q.y-.06-.10*sin(q.x*2.2)))+S(.05,.0,abs(q.y+.05-.09*sin(q.x*2.6+1.)))*.6;float run=S(0.,.35,SN*2.6-(q.x+2.2));float hd=exp(-pow((SN*2.6-(q.x+2.2))/.35,2.));em=vec3(.25,1.25,1.35)*(step(.45,rr)*S(.17+.12*rr,.02,length(go))*(.9+.5*sin(T*1.5708+rr*50.))+ln*.30)*run*1.15+vec3(.4,1.5,1.5)*hd*.5;}}
  float df=max(dot(n,L),0.);float ca=caus(p.xz*(h==3?1.7:1.0)+p.y*.3)*max(n.y,0.);vec3 lc=mix(vec3(.05,.17,.24),vec3(.55,1.35,1.35),DAY);c=al*(lc*df*(h==3?1.35:1.)+mix(vec3(.010,.045,.070),vec3(.070,.27,.34),DAY)*(.55+.45*n.y)+vec3(.55,1.25,1.15)*ca*(.15+.95*DAY));c+=em;if(h==3)c+=al*mix(vec3(.03,.10,.13),vec3(.20,.62,.70),DAY)*(.55-.45*n.y);c+=vec3(.12,.55,.62)*pow(clamp(1.+dot(n,rd),0.,1.),3.)*(.12+.45*DAY);
  float fg=1.-exp(-t*(h==3?.062:.115));c=mix(c,fc,fg);}
 // 水面與光柱
 vec2 q0=vec2(u.x,u.y*1.35),sp=vec2(.64,1.62);vec2 d=q0-sp;float r=length(d);float ry=rays(d)*S(1.62,.2,r);c+=vec3(.30,.90,.92)*ry*(.09+.36*DAY+.55*BURST);
 float sf=S(.74,1.06,u.y);vec2 w=vec2((u.x-.5)/(1.10-u.y*.8),1./(1.12-u.y*.8))*2.6;c+=vec3(.40,1.,1.)*pow(1.-abs(2.*n2(w*2.+T*.3)-1.),6.)*sf*(.05+.20*DAY);
 if(SN>0.){for(int i=0;i<60;i++){float f=float(i);float k=(SN-.5*h1(f+1.))/(1.4+1.6*h1(f+2.));if(k<0.||k>1.)continue;vec2 p=vec2(.06+.9*h1(f+5.)+.018*sin(SN*4.+f),1.35*(.05+k*1.05));float s=.0035+.010*pow(h1(f+7.),3.);float e=length(q0-p);c+=vec3(.55,1.05,1.05)*(S(.0016,.0,abs(e-s))*.8+S(s*.35,.0,length(q0-p-vec2(-s,s)*.4))*1.1+.10*S(s,.0,e))*sin(k*3.14);}}
 // 光點浮游生物
 for(int k=0;k<3;k++){float f=float(k);float sc=9.+f*7.;vec2 q=q0*sc+vec2(.4*sin(T*.3+f),-T*(.16+.06*f))+f*5.;vec2 i=floor(q);float rr=h2(i+f*3.);vec2 o=fract(q)-.5-(vec2(h2(i+1.),h2(i+4.))-.5)*.7;c+=mix(vec3(.25,1.,.95),vec3(.6,.8,1.),rr)*step(.72,rr)*(S(.045,.0,length(o))+.18*S(.22,.0,length(o)))*(.35+.65*sin(T*1.1+rr*60.)*sin(T*1.1+rr*60.))*(.45-.08*f);}
 // 小魚群
 for(int i=0;i<44;i++){float f=float(i);float g=floor(f/22.);float ph=T*.7854*.5+g*2.4;vec2 ce=vec2(.30+.10*g+.24*sin(ph),.50+.26*g*0.+.10*cos(ph*2.)+.10*g);vec2 o=vec2(h1(f)-.5,h1(f+9.)-.5)*vec2(.20,.13)*(1.+.2*sin(T+f));vec2 p=ce+o;float dir=cos(ph)>0.?1.:-1.;vec2 e=(q0-p)*vec2(dir,1.);float wg=.0016*sin(T*9.+f*2.-e.x*200.);float b=S(.0032,.0014,abs(e.y+wg)-.0030*(1.-pow(e.x*85.,2.)))*step(abs(e.x),.0118);float tl=S(.0010,.0,abs(e.y+wg)-(-e.x-.0095)*.75)*step(e.x,-.0095)*step(-.0165,e.x);c=mix(c,vec3(.03,.12,.17)+vec3(.45,.95,1.)*S(.0,.004,e.y+.001)*(.2+.8*DAY),max(b,tl)*.85*S(.15,.6,DAY));}
 c*=1.-.34*S(.42,.16,u.y)-.34*S(.70,1.,u.y);return c;}`;
