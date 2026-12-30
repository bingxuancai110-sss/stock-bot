SCENES.forest=`
const float F=1.02,HZ=.25,C=2.5;vec3 RO;
vec2 ctr(vec2 id){return (id+.5+.62*(vec2(h2(id+3.1),h2(id+9.7))-.5))*C;}
float gr(vec2 q){return .26*n2(q*.55)+.09*n2(q*2.1)+.05*q.x*q.x*.20-.12;}
float trunks(vec3 p,out float ang,out float fr){vec2 b=floor(p.xz/C);float d=9.;ang=0.;fr=0.;
 for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++){vec2 id=b+vec2(float(i),float(j));vec2 c=ctr(id);if(abs(c.x-.10*c.y-.1)<1.1||c.y<2.8)continue;float r=.17+.34*pow(h2(id+5.),2.);float lean=(h2(id+6.)-.5)*.10;vec2 q=p.xz-c-vec2(lean*p.y,0.);float a=atan(q.y,q.x);
  float sx=(c.x-RO.x)/max(c.y-RO.z,.5)/F+.5;float g=growX(sx);float hh=16.*g;float k=clamp(p.y/max(hh,.01),0.,1.);
  float rr=r*(1.+1.7*exp(-p.y*2.4)*(.55+.45*sin(a*5.+h2(id)*9.)))*mix(1.,.6,k)*S(0.,.1,g);
  float e=max(length(q)-rr,p.y-hh);if(e<d){d=e;ang=a+h2(id)*20.;fr=frontX(sx);}}
 return d;}
float cap(vec3 p,vec3 a,vec3 b,float r0,float r1){vec3 q=p-a,d=b-a;float h=clamp(dot(q,d)/dot(d,d),0.,1.);return length(q-d*h)-mix(r0,r1,h);}
float smn(float a,float b,float k){float h=max(k-abs(a-b),0.)/k;return min(a,b)-h*h*k*.25;}
const vec3 DP=vec3(.86,0.,5.3);
float deer(vec3 p,out float an){an=0.;vec3 q=p-DP;q.y-=gr(DP.xz)-.02;q/=1.06;q.xz=rot(-.30)*q.xz;float bb=length(q-vec3(-.15,1.25,0.))-1.75;if(bb>.4)return bb;float br=.012*sin(T*.7854*2.);
 float d=cap(q,vec3(-.42,1.10,0.),vec3(.0,1.05,0.),.235+br,.205+br);d=smn(d,cap(q,vec3(.0,1.05,0.),vec3(.48,1.10,0.),.205+br,.215),.16);d=smn(d,cap(q,vec3(-.50,1.18,0.),vec3(-.74,1.68,0.),.165,.085),.16);d=smn(d,cap(q,vec3(-.75,1.72,0.),vec3(-1.03,1.60,0.),.088,.042),.07);
 vec3 s=q;s.z=abs(s.z);d=min(d,cap(s,vec3(-.69,1.78,.07),vec3(-.60,1.86,.22),.035,.012));
 float f=q.z>0.?0.:.10;d=smn(d,cap(s,vec3(-.46-f,1.0,.10),vec3(-.50-f*1.2,.55,.11),.085,.042),.10);d=min(d,cap(s,vec3(-.50-f*1.2,.55,.11),vec3(-.47-f,.0,.11),.038,.026));
 d=smn(d,cap(s,vec3(.50+f,1.02,.11),vec3(.44+f,.68,.12),.125,.058),.10);d=min(d,cap(s,vec3(.44+f,.68,.12),vec3(.58+f,.46,.12),.050,.034));d=min(d,cap(s,vec3(.58+f,.46,.12),vec3(.52+f,.0,.12),.034,.026));d=smn(d,cap(q,vec3(.68,1.18,0.),vec3(.76,.98,0.),.05,.02),.06);
 float a=cap(s,vec3(-.71,1.78,.04),vec3(-.52,2.04,.20),.026,.022);a=min(a,cap(s,vec3(-.52,2.04,.20),vec3(-.46,2.38,.36),.022,.018));a=min(a,cap(s,vec3(-.46,2.38,.36),vec3(-.62,2.72,.40),.018,.008));
 a=min(a,cap(s,vec3(-.66,1.86,.09),vec3(-.92,2.04,.14),.018,.007));a=min(a,cap(s,vec3(-.52,2.06,.21),vec3(-.80,2.28,.28),.018,.007));a=min(a,cap(s,vec3(-.47,2.32,.33),vec3(-.24,2.62,.42),.017,.007));a=min(a,cap(s,vec3(-.50,2.46,.37),vec3(-.80,2.56,.42),.015,.006));
 if(a<d){an=1.;d=a;}return d*1.02;}
float dv;float map(vec3 p){float a,f;float t=trunks(p,a,f);dv=0.;t-=.05*abs(n2(vec2(a*6.,p.y*.8))-.5)+.014*n2(vec2(a*19.,p.y*3.));t=min(t,p.y-gr(p.xz));if(SN>0.){float an;float d=deer(p,an)*.9;if(d<t){t=d;dv=1.+an;}}return t;}
vec3 fogc(vec3 rd,vec3 sd){float m=max(dot(rd,sd),0.);vec3 nt=mix(vec3(.008,.036,.050),vec3(.045,.17,.19),pow(m,8.));vec3 dy=mix(vec3(.030,.085,.060),vec3(.62,.60,.27),pow(m,9.));dy+=vec3(1.4,.95,.42)*pow(m,90.);return mix(nt,dy,DAY);}
float lit(vec2 q,vec2 sp){return n2(vec2(atan(q.x-sp.x,sp.y+.5-q.y)*24.+T*.05,1.));}
vec3 scene(vec2 u){RO=vec3(.15+.05*sin(T*.2),1.0,-2.0+2.0*PUSH);vec3 rd=normalize(vec3((u.x-.5)*F,(u.y-HZ)*1.35*F,1.));vec3 sd=normalize(vec3(.17,.50,1.));
 float t=.3;bool hit=false;for(int i=0;i<170;i++){float d=map(RO+rd*t);if(d<.0015*t){hit=true;break;}t+=d*(dv>0.?.9:.66);if(t>46.)break;}
 vec3 fc=fogc(rd,sd),c=fc;
 if(hit){vec3 p=RO+rd*t;vec2 e=vec2(.002*t+.002,0);vec3 n=normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));
  map(p);float dr=dv;bool gd=dr<.5&&p.y-gr(p.xz)<.02;float ag,fr;trunks(p,ag,fr);if(gd)fr=frontX((p.x-RO.x)/max(p.z-RO.z,.3)/F+.5);
  float moss=n2(p.xz*5.)*.6+n2(p.xz*23.)*.4;vec3 al=gd?mix(vec3(.020,.040,.014),vec3(.11,.17,.035),moss):mix(vec3(.030,.021,.016),vec3(.105,.075,.050),n2(vec2(ag*9.,p.y*2.5)));
  if(!gd)al=mix(al,vec3(.075,.13,.03),clamp(S(2.2,.0,p.y+n2(vec2(ag*3.,p.y))*1.4)+.55*S(.55,.8,n2(vec2(ag*2.,p.y*1.4))),0.,1.));
  if(dr>.5)al=dr>1.5?vec3(.30,.22,.12):mix(vec3(.085,.048,.024),vec3(.17,.105,.055),n2(p.xy*vec2(30.,60.)));float ao=clamp(map(p+n*.22)/.22,0.,1.);float sh=1.;float s=.08;for(int i=0;i<18;i++){float d=map(p+sd*s);sh=min(sh,7.*d/s);s+=clamp(d,.08,.8);if(sh<.01)break;}sh=clamp(sh,0.,1.);sh*=.35+.65*S(.35,.65,n2(p.xz*1.1+p.y*.4));
  vec3 lc=mix(vec3(.10,.34,.38),vec3(4.2,3.1,1.35),DAY),am=mix(vec3(.018,.056,.070),vec3(.12,.19,.10),DAY);
  c=al*(lc*max(dot(n,sd),0.)*sh+am*(.35+.65*n.y)*ao*2.2);float rim=pow(clamp(1.+dot(n,rd),0.,1.),2.2);c+=mix(vec3(.04,.15,.17),vec3(1.05,.82,.32),DAY)*rim*.40*(.25+.75*sh)*(gd?.25:1.);
  if(dr>.5){c*=.75;c+=vec3(1.5,1.12,.45)*rim*1.7;if(dr>1.5)c+=vec3(1.45,1.35,.45)*(.75+.15*sin(T*1.57+p.y*4.)+2.2*BURST);float hy=(p.y-gr(DP.xz))/2.9;c+=vec3(1.9,1.5,.55)*(exp(-pow((hy-SN*.62)/.13,2.))*1.6+exp(-SN*2.2)*.9)*(.35+.65*n2(p.xy*vec2(26.,50.)));}
  // 剛長出來那一段會發亮：樹液往上流
  float w=S(0.,.04,fr)*S(.40,.06,fr);float vein=gd?S(.72,.95,moss)*.8:S(.09,.0,abs(n2(vec2(ag*5.,p.y*.55-T*1.2))-.5))*1.3;c+=vec3(.42,1.25,.50)*w*(vein+.03);
  float fg=1.-exp(-t*t*.0022-t*.012);c=mix(c,fc,fg);float low=exp(-max(p.y,0.)*1.5)*S(3.,14.,t)*(.4+.6*fb(vec2(p.x*.5+T*.09,p.z*.35)));c=mix(c,fc*1.25,low*.60);}
 // 斜射下來的光束：從右上的樹冠縫裡穿出來
 vec2 sp=vec2(.68,1.02),q0=vec2(u.x,u.y*1.35);vec2 d=q0-vec2(sp.x,sp.y*1.35-.18);float r=length(d);float an=atan(d.x,-d.y);
 float ray=pow(n2(vec2(an*8.+T*.05,1.)),2.)*.8+pow(n2(vec2(an*23.-T*.07,5.)),3.)*1.0;ray*=S(1.35,.15,r)*S(-.1,.25,-d.y)*S(1.3,.7,abs(an));ray*=.55+.6*fb(vec2(q0.x*3.-T*.05,q0.y*3.));
 c+=mix(vec3(.10,.42,.44),vec3(1.05,.80,.36),DAY)*ray*(.10+.62*DAY*DAY+1.0*BURST);c+=mix(vec3(.05,.22,.22),vec3(1.,.74,.32),DAY)*exp(-r*3.2)*(.12+.40*DAY+.7*BURST);
 // 樹冠：一片片葉子疊起來，遠的亮、近的暗
 for(int k=0;k<6;k++){float f=float(k);float g=growX(u.x+.03*sin(f*7.));float sc=30.-f*2.6;vec2 q=vec2((u.x-.5)*(1.+.10*PUSH*f/5.),u.y*1.35)+vec2(.006*sin(T*.7+f*2.+u.y*9.),.003*sin(T*.9+u.x*12.+f));
  float y0=mix(1.55,.93+.052*f+.24*(n2(vec2(q.x*3.4+f*9.,f))-.5)-.42*pow(abs(u.x-.56)*1.5,2.),g);if(q.y<y0-.16)continue;float cl=fb(q*7.+f*13.);
  float m=0.,sh=0.;for(int a=0;a<2;a++){vec2 qq=rot(.6+f*1.1+float(a)*1.3)*q*sc*(1.+.3*float(a))+f*7.;vec2 id=floor(qq);vec2 fq=fract(qq)-.5;float rr=h2(id+f*3.);vec2 l=rot(rr*6.28)*(fq+(vec2(h2(id+1.),h2(id+2.))-.5)*.35);float leaf=S(.02,-.05,abs(l.y)-.24*(1.-pow(abs(l.x)*2.3,2.)));leaf*=step(.62,cl*.75+(q.y-y0)*2.2+rr*.22);if(leaf>m){m=leaf;sh=rr*.6+.4*S(-.02,.02,l.y);}}
  float solid=S(.02,.24,q.y-y0-.07+(cl-.5)*.35);float near=f/5.;vec3 dk=mix(mix(vec3(.022,.070,.076),vec3(.003,.012,.015),near),mix(vec3(.115,.145,.045),vec3(.006,.015,.007),pow(near,.55)),DAY);vec3 br=mix(mix(vec3(.05,.16,.16),vec3(.008,.030,.034),near),mix(vec3(.52,.55,.13),vec3(.030,.062,.018),pow(near,.6)),DAY);br+=vec3(.95,.75,.20)*DAY*exp(-r*3.4)*(1.-near)*.7;
  c=mix(c,dk,solid*(.80+.2*near));c=mix(c,mix(dk,br,sh),m*(.9+.1*near));}
 // 前景的草
 for(int k=0;k<4;k++){float f=float(k);float n=46.-f*9.;float m=0.;for(int j=-2;j<=2;j++){float x=u.x*n;float id=floor(x)+float(j);float cx0=(id+.5+(h1(id+f*9.)-.5)*.9);float g=growX(cx0/n);float hh=(.040+.024*f)*(.35+1.0*h1(id+f*31.))*g*(1.+2.2*pow(abs(u.x-.54)*1.8,2.));float y=(u.y-(.070-.034*f))/max(hh,.001);if(y>1.||hh<.002)continue;float yy=max(y,0.);float cx=cx0+(h1(id+f)-.5)*2.6*yy*yy+.12*sin(T*.9+id)*yy;m=max(m,S(.05,-.05,abs(x-cx)-.26*(1.-yy)));}
  c=mix(c,mix(vec3(.004,.020,.024),vec3(.035,.055,.014),DAY)*(1.35-.40*f)+vec3(.20,.17,.05)*DAY*S(.05,.15,u.y)*(1.-f/3.)*.5,m);}
 if(SN>0.)for(int i=0;i<54;i++){float f=float(i);float k=SN/(2.+2.2*h1(f+1.));if(k>1.)continue;float a=h1(f+3.)*TAU+SN*(.8+h1(f+4.));float rr=(.10+.42*h1(f+5.))*(1.-pow(1.-k,3.));vec2 e=(u-vec2(.55,.30+.22*k))*vec2(1.,1.35)-vec2(cos(a),sin(a)*.62)*rr;float l=length(e);c+=vec3(2.,1.6,.5)*(S(.0012+.0022*h1(f+6.),.0,l)*1.5+.14*exp(-l*110.))*(1.-k);}for(int i=0;i<46;i++){float f=float(i);vec2 p=vec2(h1(f+2.)+.05*sin(T*.31+f*2.),.06+.50*h1(f+4.)+.03*sin(T*.5+f*3.));float e=length((u-p)*vec2(1.,1.35));float b=pow(.5+.5*sin(T*1.1+f*5.),2.)*growX(p.x);c+=vec3(1.6,1.45,.55)*(S(.0014+.002*h1(f),.0,e)+.16*exp(-e*120.))*b*(.55+.45*DAY);}
 c*=1.-.38*S(.40,.18,u.y)-.28*S(.74,.95,u.y);return c;}`;
