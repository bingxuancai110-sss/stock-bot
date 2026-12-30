SCENES.snow=`
const float F=.98,HZ=.205;vec3 RO;
float rdg(vec2 p,int oc){float a=0.,b=.55,w=1.;for(int i=0;i<8;i++){if(i>=oc)break;float n=1.-abs(2.*n2(p)-1.);n*=n;a+=b*n*w;w=clamp(n*1.6,0.,1.);b*=.5;p=M*p*2.05+1.7;}return a;}
float pk(vec2 q,vec2 c,float h,float w){float d=length((q-c)*vec2(1.,.8));return h*max(0.,1.-d/w)*(1.-.32*S(0.,w,d));}
float terr(vec2 q,int oc){float m=pk(q,vec2(-2.9,12.5),7.4,5.0);m=max(m,pk(q,vec2(4.3,14.),9.0,5.6));m=max(m,pk(q,vec2(-6.6,14.),6.2,4.4));m=max(m,pk(q,vec2(.7,19.),5.2,4.6));m=max(m,pk(q,vec2(7.4,12.),5.6,3.8));float r=rdg(q*.36+4.,oc);return m*(.70+.62*r)+(r-.6)*1.0*S(6.5,10.,q.y)-.62*S(8.2,6.2,q.y)-.10;}
float sX(vec3 p){return (p.x-RO.x)/max(p.z-RO.z,.1)/F+.5;}
float H(vec3 p,int oc){return mix(-.5,terr(p.xz,oc),clamp(growX(sX(p)),0.,1.12));}
// 岸邊的冰晶：一叢叢六角柱
float shard(vec3 p,vec3 b,vec3 dir,float l,float r){vec3 q=p-b;float h=dot(q,dir);vec3 s=normalize(cross(dir,vec3(.3,.1,1.)));vec3 w=cross(dir,s);vec2 a=abs(vec2(dot(q,s),dot(q,w)));float hx=max(a.x*.866+a.y*.5,a.y);return max(max(hx-r,hx-(l-h)*.55),-h-.2);}
float ice(vec3 p){float d=9.;for(int k=0;k<12;k++){float f=float(k);bool L=k<6;float g=growX(L?.10:.90);if(g<.01)continue;vec3 b=vec3(L?-1.02+.34*(h1(f)-.5)-.10*f*.3:1.30+.38*(h1(f)-.5)+.03*f,-.05,2.55+.55*h1(f+3.));vec3 dir=normalize(vec3((h1(f+5.)-.5)*1.1+(L?-.16:.16),1.,(h1(f+7.)-.5)*.7));float l=(.16+.50*pow(h1(f+9.),1.5))*g;d=min(d,shard(p,b,dir,l,.040+.055*h1(f+2.)));}return d;}
vec2 MO(){return vec2(.565,.555);}
vec3 sky(vec3 rd,int hq){float z=max(rd.z,.05);vec2 q=vec2(rd.x/z/F+.5,rd.y/z/F/1.35+HZ);float v=max(q.y-HZ,0.);vec2 d=(q-MO())*vec2(1.,1.35);float r=length(d);float R0=.185;
 vec3 c=mix(vec3(.060,.150,.260),vec3(.006,.016,.055),S(0.,.75,v));c+=vec3(.16,.36,.58)*exp(-r*3.2)*(.20+.62*DAY);c+=vec3(.55,.80,1.)*exp(-max(r-R0,0.)*13.)*(.10+.42*DAY);
 if(hq==1)c+=stars(q,S(.10,.3,v)*S(.12,.40,r)*.9);
 float cl=fb(vec2(q.x*3.+T*.022,q.y*9.));float den=S(.44,.78,cl)*S(.62,.10,v);c=mix(c,mix(vec3(.050,.105,.175),vec3(.40,.60,.80),exp(-r*4.)*(.3+.7*DAY)),den*.66);
 // 大月亮
 vec2 m=d/R0;float dd=dot(m,m);if(dd<1.15){float z2=sqrt(max(1.-dd,0.));vec2 s=m/(1.+z2);float ma=fb(s*2.3+4.7),cr=fb(s*9.+1.);vec3 mc=mix(vec3(.40,.54,.70),vec3(1.02,1.10,1.18),S(.40,.56,ma+.10*(cr-.5)))*(.72+.52*cr);mc*=.62+.38*z2;c=mix(c,mc*mc*(.20+.50*DAY)*mix(vec3(.55,.72,1.),vec3(1.),DAY),S(1.,.972,dd)*(1.-den*.55)*S(.0,.30,DAY));}
 // 極光：高潮時從左往右拉開
 if(SN>0.)for(int k=0;k<4;k++){float f=float(k);float x=q.x+.05*f;float wv=.055*sin(x*6.+f*1.9+T*.7854*.5)+.10*(fb(vec2(x*2.2+f*5.,T*.05))-.5);float y0=.235+.088*f+wv;float h=v-y0;float cu=.30+.70*pow(n2(vec2(x*34.+f*11.+wv*40.,T*.35)),1.6)+.25*n2(vec2(x*95.+wv*90.,T*.5+f));float a=S(-.012,.012,h)*exp(-max(h,0.)*(8.5-1.0*f))*cu*S(0.,.35,SN*.95-abs(q.x-.80)*1.1-.10*f);vec3 ac=mix(vec3(.10,1.25,.62),mix(vec3(.12,.75,1.25),vec3(.85,.22,1.15),S(.10,.30,h)),S(.02,.15,h));c+=ac*a*(.62-.07*f)*(1.+1.6*BURST);}
 // 月暈
 c+=vec3(.55,.78,1.)*(S(.020,.0,abs(r-.385))*.13+S(.05,.0,abs(r-.41))*.06)*DAY*S(.0,1.2,SN);c+=vec3(.7,.9,1.)*exp(-abs(r-SN*.55)*26.)*BURST*.55;return c;}
vec3 snowS(vec3 p,vec3 rd,float t){float e=.0014*t+.003;vec3 n=normalize(vec3(H(p-vec3(e,0,0),8)-H(p+vec3(e,0,0),8),2.*e,H(p-vec3(0,0,e),8)-H(p+vec3(0,0,e),8)));vec3 L=normalize(vec3(.75-.02*p.x,.72,-.50));float sh=1.;for(int i=1;i<11;i++){float s=float(i)*float(i)*.030;vec3 q=p+L*s;sh=min(sh,.5+7.*(q.y-H(q,5))/s*.14);}sh=clamp(sh,0.,1.);
 float df=max(dot(n,L),0.)*sh;float nz=fb(p.xz*3.);float sn=S(.36,.60,n.y+nz*.24-.06);vec3 rock=mix(vec3(.030,.044,.070),vec3(.085,.110,.150),nz)*(.6+.8*n2(vec2(p.x*3.,p.y*16.+nz*5.)));vec3 al=mix(rock,vec3(.78,.88,1.),sn);
 vec3 lc=mix(vec3(.13,.24,.42),vec3(1.30,1.62,1.95),S(0.,.9,DAY)),am=mix(vec3(.022,.050,.105),vec3(.075,.150,.290),DAY);float au=S(.2,1.6,SN);am+=vec3(.02,.20,.13)*au;vec3 c=al*(lc*df+am*(.55+.45*n.y));c+=vec3(.35,.65,1.)*pow(clamp(1.+dot(n,rd),0.,1.),3.)*.22*(.3+DAY);
 c+=vec3(.8,.95,1.)*step(.985,h2(floor(p.xz*70.)))*sn*df*1.4;float fr=frontX(sX(p));float w=S(0.,.04,fr)*S(.36,.08,fr);float cr=min(abs(fract((p.x+p.y*.7)*2.4)-.5),abs(fract((p.z-p.y*.9)*2.1)-.5));c+=vec3(.40,.95,1.5)*w*(S(.05,.0,cr)*1.4+.08)+vec3(.6,1.1,1.6)*exp(-abs(fr-.02)*40.);
 float fg=1.-exp(-t*t*.0026);c=mix(c,mix(vec3(.035,.085,.155),vec3(.14,.27,.42),DAY),fg*.80);float low=exp(-max(p.y+.1,0.)*2.4)*S(4.,11.,t)*(.4+.6*fb(vec2(p.x*.5+T*.10,p.z*.4+p.y)));return mix(c,mix(vec3(.06,.13,.22),vec3(.30,.47,.64),DAY),low*.72);}
float march(vec3 ro,vec3 rd,float t0,float tm,int oc,float k){float t=t0;for(int i=0;i<210;i++){vec3 p=ro+rd*t;float d=p.y-H(p,oc);if(d<.0009*t)return t;t+=max(d*k,.004*t);if(t>tm||p.y>9.8)break;}return -1.;}
vec3 world(vec3 ro,vec3 rd,int hq){float t=hq==1?march(ro,rd,5.,30.,7,.30):march(ro,rd,1.,30.,5,.55);return t>0.?snowS(ro+rd*t,rd,t):sky(rd,hq);}
vec3 scene(vec2 u){RO=vec3(.08*sin(T*.16),.62+.5*(1.-PUSH),-1.5*(1.-PUSH));vec3 rd=normalize(vec3((u.x-.5)*F,(u.y-HZ)*1.35*F,1.));vec3 c;
 float ti=.8;bool ih=false;if(false)for(int i=0;i<70;i++){float d=ice(RO+rd*ti);if(d<.002){ih=true;break;}ti+=d*.85;if(ti>6.)break;}
 if(rd.y<0.){float t=-RO.y/rd.y;vec3 p=RO+rd*t;float th=march(RO,rd,5.,min(t,30.),7,.30);if(th>0.&&th<t)c=snowS(RO+rd*th,rd,th);
  else{vec2 w=p.xz;float f1=fb(w*1.3),sn=S(.50,.72,fb(w*vec2(.9,1.6)+3.));float ck=9.;for(int i=0;i<3;i++){vec2 q=w*(1.1+float(i)*1.3)+float(i)*4.+vec2(f1,fb(w*1.7+5.))*1.1;ck=min(ck,abs(n2(q)-.5)*(1.6+float(i)));}
   vec3 n=normalize(vec3((n2(w*7.)-.5)*.022,1.,(n2(w*7.+9.)-.5)*.045));vec3 r=reflect(rd,n);r.y=abs(r.y)+.003;vec3 rf=world(p+vec3(0.,.01,0.),normalize(r),0);float fr=.24+.76*pow(1.-max(-rd.y,0.),4.);vec3 deep=mix(vec3(.006,.030,.060),vec3(.020,.115,.175),DAY)*(1.+.8*f1);c=rf*fr*(1.-sn*.6)+deep*(1.-fr);
   c+=vec3(.35,.75,1.)*(S(.045,.0,ck)*.55+S(.16,.0,ck)*.07)*(.22+.55*DAY+3.0*BURST+(SN>0.?5.*exp(-pow((length(p.xz-vec2(1.4,3.5))-SN*5.)/.7,2.))*exp(-SN*.8):0.))*exp(-t*.10);c=mix(c,mix(vec3(.05,.10,.17),vec3(.34,.47,.62),DAY),sn*.45*exp(-t*.06));
   float fx=exp(-pow((u.x-HX)/.06,2.))*(1.-S(.93,1.,HX));c+=vec3(.45,.9,1.4)*fx*(.10+.8*S(.05,.0,ck));}}
 else c=world(RO,rd,1);
 if(ih){vec3 p=RO+rd*ti;vec2 e=vec2(.0015,0);vec3 n=normalize(vec3(ice(p+e.xyy)-ice(p-e.xyy),ice(p+e.yxy)-ice(p-e.yxy),ice(p+e.yyx)-ice(p-e.yyx)));vec3 r=reflect(rd,n);float fr=.10+.90*pow(1.-max(-dot(n,rd),0.),3.);vec3 rr=refract(rd,n,.76);vec3 a=sky(normalize(vec3(rr.x,abs(rr.y)+.05,abs(rr.z)+.2)),0);vec3 b=sky(normalize(vec3(r.x,abs(r.y),abs(r.z)+.1)),0);vec3 L=normalize(vec3(.35,.7,.9));
  float in1=n2(p.xy*24.+n.xy*5.);c=a*vec3(.45,.80,1.)*.65+b*fr*1.3+vec3(.04,.17,.27)*(.35+DAY)*(.5+in1)+vec3(.8,.95,1.)*pow(max(dot(r,L),0.),22.)*(.25+1.1*DAY);c+=vec3(.45,.9,1.3)*(.45*BURST+.12*exp(-p.y*7.));}
 // 震下來的雪霧
 if(SN>0.){float y=(u.y-HZ)*1.35;float pf=fb(vec2(u.x*4.-SN*.5,y*6.-SN*.9)+fb(u*7.+SN*.3)*1.2);float bl=S(.20+.13*SN,.0,abs(y-.03-.05*SN))*exp(-SN*.85)*S(0.,.12,SN);c=mix(c,vec3(.62,.82,1.05),clamp(bl*(pf*1.9-.35),0.,.80));}
 // 風雪：一開始很大，月亮出來就停成細雪
 float st=1.-S(.25,.85,DAY);c=mix(c,vec3(.10,.18,.28),st*.34*fb(vec2(u.x*2.+T*.5,u.y*3.-T*.12)));
 for(int k=0;k<4;k++){float f=float(k);float sc=15.+f*10.;vec2 q=vec2(u.x,u.y*1.35)*sc+vec2(T*(.5+3.*st)*(1.+.25*f),T*(1.1+1.6*st)*(1.+.2*f))+f*7.;vec2 id=floor(q);float r=h2(id+f*9.);vec2 o=fract(q)-.5-(vec2(h2(id+2.),h2(id+5.))-.5)*.6;o.x*=mix(1.,.45,st);c+=vec3(.75,.9,1.)*step(.80-.24*st,r)*S(.055+.05*r,.0,length(o))*(.50-.07*f);}
 c*=1.-.42*S(.40,.18,u.y)*(1.-.0)-.22*S(.75,1.,u.y);return c;}`;
