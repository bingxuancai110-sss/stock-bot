SCENES.rain=`
const float F=1.0,HZ=.335;vec3 RO;
// 一層層轉向的浪，浪尖比浪谷尖
float sea(vec2 p,int oc){float am=mix(1.42,.74,DAY);float h=0.,a=.30,fr=.75,sp=1.05,w=0.;float an=.4;for(int i=0;i<10;i++){if(i>=oc)break;vec2 d=vec2(sin(an),cos(an));float x=dot(d,p)*fr+T*sp+n2(p*.35+float(i))*1.3;float v=exp(sin(x)-1.);h+=a*v;w+=a;p-=d*a*v*cos(x)*.38;a*=.66;fr*=1.55;sp*=1.17;an+=1.9;}return (h-w*.42)*am;}
vec3 SD(){return normalize(vec3(-.30,.20,1.));}
float flash(){float a=0.;for(int i=0;i<3;i++){float t0=1.9+float(i)*1.25;float k=T-20.-t0;a+=k>0.?exp(-k*7.)*(.6+.4*sin(k*70.)):0.;}return a*(1.-S(.55,.85,DAY));}
vec3 sky(vec3 rd,int hq){float z=max(rd.z,.05);vec2 q=vec2(rd.x/z/F+.5,rd.y/z/F/1.35+HZ);float v=max(q.y-HZ,0.);vec3 sd=SD();vec2 sp=vec2(sd.x/sd.z/F+.5,sd.y/sd.z/F/1.35+HZ);vec2 d=(q-sp)*vec2(1.,1.35);float r=length(d);
 float op=S(.30,1.,DAY);vec3 clr=mix(vec3(1.25,.58,.24),vec3(.40,.42,.66),S(0.,.24,v));clr=mix(clr,vec3(.050,.130,.330),S(.16,.70,v));clr+=vec3(1.7,.80,.26)*exp(-r*4.2)*.80+vec3(2.6,1.6,.7)*exp(-r*20.)+vec3(6.,4.4,2.4)*S(.036,.031,r);
 vec3 sto=mix(vec3(.075,.095,.125),vec3(.020,.026,.044),S(0.,.55,v));vec3 c=mix(sto,clr*.80,op);
 vec2 cq=vec2((q.x-.5)*1.7/(v+.42),1.5/(v+.42))*1.5;float w=fb(cq*.9+vec2(T*.05,0.));float cl=fb(cq*1.3+w*1.5+vec2(T*.07,T*.02));float cu=fb(cq*1.3+w*1.5+vec2(T*.07,T*.02)+vec2(-d.x,-d.y)*.35);float hole=op*(S(.75,.15,r)*.42+.10);float den=S(.30+hole,.62+hole,cl);float li=clamp((cl-cu)*3.5+.4,0.,1.);
 float fl=flash();vec3 cd=mix(vec3(.020,.027,.045),vec3(.115,.140,.185),li)*(1.+.3*S(.3,.0,v));vec3 cb=mix(vec3(.115,.120,.200),vec3(1.45,.72,.42),li*(.35+.75*exp(-r*2.2)));c=mix(c,mix(cd,cb,op),den*.94);c+=vec3(.55,.65,1.)*fl*(.06+.75*S(.3,.8,cl))*exp(-abs(q.x-.78)*2.4);
 c+=vec3(1.7,1.1,.6)*den*(1.-den)*exp(-r*4.)*1.4*op;
 if(hq==1&&fl>.01){vec2 k=vec2(q.x,q.y*1.35);float s=floor((T-21.9)/1.25);c+=vec3(.80,.87,1.)*(bolt(k,vec2(.80+.10*h1(s),1.40),vec2(.70+.24*h1(s+2.),HZ*1.35+.02),s*3.+1.,.0036)+.6*bolt(k,vec2(.82,1.02),vec2(.56,.72),s*3.+9.,.002))*fl*1.9;}
 // 彩虹
 vec2 rc=vec2(q.x-.56,(q.y-HZ)*1.35+.10);float rr=length(rc);float sw=S(-.05,.15,SN*.62-(rc.x+.62)*.75)*S(.0,.6,SN);float k=(rr-.560)/.085;vec3 rb=clamp(vec3(1.5-abs(k-.82)*4.2,1.35-abs(k-.52)*4.2,1.5-abs(k-.20)*4.6),0.,1.)+vec3(.45,0.,.55)*S(.16,.0,abs(k-.02))*.6;rb*=S(-.12,.06,k)*S(1.12,.94,k);float k2=(rr-.755)/.11;vec3 rb2=clamp(vec3(1.4-abs(k2-.18)*4.2,1.3-abs(k2-.5)*4.2,1.4-abs(k2-.82)*4.4),0.,1.)*S(-.1,.08,k2)*S(1.1,.9,k2);c+=(rb*(.66+.9*BURST)+rb2*.22)*sw*S(.0,.05,v)*(.72+.28*n2(rc*5.+T*.1))*(hq==1?1.:1.3);c+=vec3(.12,.12,.10)*S(.56,.40,rr)*sw*.45;
 return c;}
// 燈塔和礁石
const vec2 LT=vec2(1.95,8.2);
float rock(vec3 p){vec2 q=p.xz-LT;float r=length(q*vec2(.8,1.));float g=growX((LT.x-RO.x)/(LT.y-RO.z)/F+.5);float n=fb(p.xz*1.7+p.y*.7);float h=(1.25*exp(-r*r*.42)+(n-.5)*1.0*exp(-r*.42)-.28)*g-.3*(1.-g);return (p.y-h)*.5;}
float light(vec3 p,out float m){float g=growX((LT.x-RO.x)/(LT.y-RO.z)/F+.5);vec3 q=p-vec3(LT.x,.80*g-2.8*(1.-g),LT.y);float r=length(q.xz);m=1.;float d=max(r-mix(.300,.190,clamp(q.y/2.2,0.,1.)),max(q.y-2.2,-q.y));float e=max(r-.29,abs(q.y-2.23)-.035);d=min(d,e);float gl=max(r-.150,abs(q.y-2.44)-.19);if(gl<d){d=gl;m=2.;}float cap=max(r-.21*clamp((2.90-q.y)/.26,0.,1.),abs(q.y-2.77)-.14);if(cap<d){d=cap;m=3.;}float rl=max(abs(r-.27)-.008,abs(q.y-2.40)-.010);d=min(d,rl);return d;}
vec3 lamp(){return vec3(LT.x,.80+2.44,LT.y);}
vec3 obj(vec3 ro,vec3 rd,float tm,out float th){float t=5.;th=-1.;float m,mm=0.;for(int i=0;i<90;i++){vec3 p=ro+rd*t;float a=rock(p),b=light(p,m);float d=min(a,b);if(d<.0014*t){mm=a<b?0.:m;th=t;break;}t+=d;if(t>min(tm,13.))break;}if(th<0.)return vec3(0.);
 vec3 p=ro+rd*t;vec2 e=vec2(.004,0);vec3 n;float k;if(mm<.5)n=normalize(vec3(rock(p+e.xyy)-rock(p-e.xyy),rock(p+e.yxy)-rock(p-e.yxy),rock(p+e.yyx)-rock(p-e.yyx)));else n=normalize(vec3(light(p+e.xyy,k)-light(p-e.xyy,k),light(p+e.yxy,k)-light(p-e.yxy,k),light(p+e.yyx,k)-light(p-e.yyx,k)));
 vec3 q=p-vec3(LT.x,.8,LT.y);vec3 al=mm<.5?mix(vec3(.030,.030,.034),vec3(.115,.105,.100),fb(p.xz*5.+p.y*4.)):mm<1.5?(fract(q.y/1.1+.02)>.5?vec3(.62,.075,.060):vec3(.80,.78,.74)):mm<2.5?vec3(.2):vec3(.42,.05,.045);
 vec3 L=SD();vec3 c=al*(mix(vec3(.10,.13,.19),vec3(.36,.40,.55),DAY)*(.6+.4*n.y)+vec3(2.6,1.75,1.0)*DAY*max(dot(n,normalize(vec3(-.75,.45,-.15))),0.)+vec3(.8,.9,1.2)*flash()*max(n.y+.4,0.));if(mm>1.5&&mm<2.5)c=vec3(3.4,2.6,1.4)*(1.1-.45*DAY);c+=vec3(1.3,.8,.45)*DAY*pow(clamp(1.+dot(n,rd),0.,1.),3.)*.35;if(mm<.5)c=mix(c,vec3(.8,.88,.92)*(.18+.8*DAY),S(.16,.02,p.y+.1*sin(T*1.3+p.x*3.))*S(.3,.7,n2(p.xz*7.+T*.6)));return c;}
vec3 scene(vec2 u){RO=vec3(.10*sin(T*.4),1.42+.10*sin(T*.7854)*(1.4-DAY),-1.2*(1.-PUSH));vec3 rd=normalize(vec3((u.x-.5)*F,(u.y-HZ)*1.35*F,1.));rd.xy=rot(.022*sin(T*.7854+1.)*(1.4-DAY))*rd.xy;vec3 c;float t=1e3;bool w=false;
 if(rd.y<.03){t=max((.75-RO.y)/min(rd.y,-.001),.3);if(rd.y>=0.)t=1e3;for(int i=0;i<90;i++){if(t>60.)break;vec3 p=RO+rd*t;float d=p.y-sea(p.xz,6);if(d<.001*t){w=true;break;}t+=d*.62;}}
 if(w){vec3 p=RO+rd*t;float e=.004+.0022*t;float h0=sea(p.xz,10);vec3 n=normalize(vec3(h0-sea(p.xz+vec2(e,0.),10),e,h0-sea(p.xz+vec2(0.,e),10)));n=normalize(mix(n,vec3(0.,1.,0.),S(5.,50.,t)*.75));float fr=.03+.97*pow(1.-max(dot(n,-rd),0.),5.);vec3 r=reflect(rd,n);r.y=abs(r.y)+.01;c=sky(normalize(r),0)*fr;vec3 deep=mix(vec3(.004,.014,.022),vec3(.006,.070,.095),DAY);c+=deep;c+=mix(vec3(.02,.06,.07),vec3(.10,.42,.40),DAY)*S(-.10,.50,p.y)*(.22+.5*pow(max(dot(rd,SD()),0.),4.));
  float fo=S(.26,.50,p.y+.22*(fb(p.xz*3.+T*.2)-.5))*S(.40,.72,fb(p.xz*5.+vec2(0.,T*.3)));c=mix(c,mix(vec3(.20,.24,.28),vec3(.92,.88,.84),DAY),fo*.75*exp(-t*.03));vec3 hv=SD();c+=vec3(2.9,1.5,.55)*pow(max(dot(normalize(r),hv),0.),130.)*DAY*1.5;
  // 光走過去，浪就跟著亮
  float fx=exp(-pow((u.x-HX)/.055,2.))*(1.-S(.93,1.,HX));c+=vec3(.7,.85,1.)*fx*(.05+1.2*fr+.4*fo);c+=vec3(.7,.8,1.)*flash()*fr*.4;c=mix(c,sky(normalize(vec3(rd.x,.012,rd.z)),0)*.9,S(12.,58.,t)*.85);}
 else c=sky(rd,1);
 float th;vec3 o=obj(RO,rd,t,th);if(th>0.&&th<t)c=o;
 // 燈塔光束
 vec3 lp=lamp();float g=growX((LT.x-RO.x)/(LT.y-RO.z)/F+.5);vec2 ls=vec2((lp.x-RO.x)/(lp.z-RO.z)/F+.5,(lp.y-2.8*(1.-g)*1.-RO.y)/(lp.z-RO.z)/F/1.35+HZ);vec2 d=(u-ls)*vec2(1.,1.35);float r=length(d);float sw=T*.7854;float dirx=cos(sw);float bw=.10+.05*abs(sin(sw));float bm=exp(-pow(d.y/(bw*max(abs(d.x),.004)+.006),2.))*step(0.,-d.x*dirx)*abs(dirx)*exp(-r*1.6);float on=g*(1.-.72*S(.5,1.,DAY));c+=vec3(1.,.90,.62)*(bm*.50+exp(-r*16.)*.8+exp(-r*4.)*.10*(1.+max(sin(sw),0.)))*on;
 // 巨浪撞上礁石
 for(int i=0;i<2;i++){float s=i==0?SN:mod(SN-3.6,8.);if(s<=0.||(i==1&&SN<3.6)||s>3.)continue;float A=i==0?1.:.62;vec2 b=vec2(ls.x-.06,HZ-.045);vec2 q=(u-b)*vec2(1.,1.35);float tp=A*(.80*s-.38*s*s);float wd=.07+.11*s*A+.34*max(q.y,0.);float n=fb(vec2(q.x*9.+.0,q.y*8.-s*2.2)+fb(q*13.+s)*1.3);float den=S(wd,.0,abs(q.x+.05*s))*S(tp+.03,tp-.10,q.y+(n-.5)*.22)*S(-.05,.02,q.y)*S(2.1,.8,s)*S(0.,.08,s);c=mix(c,mix(vec3(.62,.58,.62),vec3(1.65,1.32,1.02),S(.35,.75,n)+.25*S(.0,-.12,q.x)),clamp(den*(n*3.4-.55),0.,.95));
  for(int j=0;j<44;j++){float f=float(j)+float(i)*50.;float a=(h1(f)-.5)*2.0;float v=(.30+.62*h1(f+5.))*A;vec2 p=vec2(sin(a),cos(a)*1.15)*v*s+vec2(0.,-.42*s*s);float e=length(q-p);c+=vec3(1.7,1.45,1.2)*S(.0010+.0028*pow(h1(f+7.),3.),.0,e)*S(2.2,.6,s);}}
 // 海鷗
 for(int i=0;i<8;i++){float f=float(i);float k=fract((SN*.055+h1(f)*.35+f*.02));if(SN<=0.)break;vec2 p=vec2(-.12+1.3*k,1.35*(.56+.17*h1(f+3.))+.03*sin(T*.7854+f));float s=.010+.016*h1(f+5.);vec2 e=(u*vec2(1.,1.35)-p)/s;float fl=sin(T*5.5+f*2.)*.5+.25;float ax=abs(e.x);float y=e.y-(fl*(ax-.45*ax*ax)*1.1);float th=.13*(1.-ax);float m=S(.09,-.02,abs(y)-th)*step(ax,1.);m=max(m,S(1.1,.8,length(e*vec2(3.6,7.))));c=mix(c,vec3(.10,.09,.13)+vec3(.9,.6,.4)*S(0.,.12,y)*.6,m*S(0.,.5,SN));}
 // 雨
 float ra=1.-S(.42,.92,DAY);if(ra>.01)for(int k=0;k<5;k++){float f=float(k);float sc=24.+f*15.;vec2 q=vec2(u.x+u.y*.16,u.y)*vec2(sc,1.);float id=floor(q.x);float sp=2.0+h1(id+f*31.)*1.1;float y=fract(q.y*(1.05+f*.22)+T*sp+h1(id*1.7+f));float x=abs(fract(q.x)-.5);c+=vec3(.55,.68,.88)*S(.050,.0,x)*S(.80,.99,y)*step(y,.995)*(.50-.07*f)*step(.30,h1(id+f*9.))*ra;}
 c=mix(c,vec3(.09,.115,.15),ra*.22*S(.75,.3,abs(u.y-HZ)*2.));
 c*=1.-.36*S(.38,.12,u.y)*(1.-.2*DAY)-.30*S(.72,1.,u.y)-.16*DAY;return c;}`;
