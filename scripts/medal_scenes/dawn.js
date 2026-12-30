SCENES.dawn=`
const float F=1.0,HZ=.225;vec3 RO;const vec2 V=vec2(1.15,14.);
float sX(vec3 p){return (p.x-RO.x)/max(p.z-RO.z,.1)/F+.5;}
float cone(vec2 q){float r=length(q-V);float h=7.0*exp(-r*.30)-.55;return mix(h,h-1.1,S(.95,.35,r));}
float terr(vec2 q,int oc){float r=length(q-V);float a=atan(q.x-V.x,V.y-q.y);float n=0.,b=.5;vec2 p=q*.8;for(int i=0;i<8;i++){if(i>=oc)break;n+=b*abs(2.*n2(p)-1.);p=M*p*2.1+2.3;b*=.5;}float gul=n2(vec2(a*9.,r*.25))*.7+n2(vec2(a*22.,r*.5))*.3;float side=S(1.6,6.,abs(q.x-.3-.02*q.y));return cone(q)+(gul-.5)*.75*S(.6,3.,r)*S(13.,5.,r)+n*(.30+.7*S(4.,1.,abs(r-7.)))*S(.4,1.6,r)*.7+side*S(10.,5.,q.y)*(.5+1.3*n)*.9-.38*S(8.,5.,q.y);}
float H(vec3 p,int oc){return mix(-.5,terr(p.xz,oc),clamp(growX(sX(p)),0.,1.1));}
// 岩漿：從火山口沿著溝往下流
float lava(vec2 q){vec2 d=q-V;float r=length(d),a=atan(d.x,-d.y);float w=(n2(vec2(r*.9,3.))-.5)*.34+(n2(vec2(r*2.6,8.))-.5)*.12;float k=0.;
 k=max(k,S(.115,.03,abs(a-.10-w)*(.35+r*.20)));k=max(k,S(.085,.02,abs(a+.62+w*1.2)*(.35+r*.24))*S(7.5,5.5,r));k=max(k,S(.075,.02,abs(a-.92+w*.8)*(.35+r*.24))*S(6.5,4.6,r));k=max(k,S(.06,.015,abs(a+.22-w*1.6-.10*r*.3)*(.35+r*.22))*S(1.5,3.,r)*S(9.,7.,r));k=max(k,S(.62,.40,r));return k;}
vec3 hot(float k){return mix(vec3(1.3,.10,.01),mix(vec3(2.4,.62,.08),vec3(4.2,2.3,.70),S(.6,1.,k)),S(.15,.7,k));}
vec3 sky(vec3 rd){float z=max(rd.z,.05);vec2 q=vec2(rd.x/z/F+.5,rd.y/z/F/1.35+HZ);vec2 cr=vec2((V.x-RO.x)/(V.y-RO.z)/F+.5,(5.3-RO.y)/(V.y-RO.z)/F/1.35+HZ);vec2 d=(q-cr)*vec2(1.,1.35);float r=length(d);float v=max(q.y-HZ,0.);
 float er=S(.35,.9,DAY);vec3 c=mix(vec3(.095,.030,.038),vec3(.012,.010,.026),S(0.,.6,v));c+=vec3(.95,.20,.05)*exp(-v*8.)*(.10+.30*DAY);c+=stars(q,S(.25,.6,v)*.6*(1.-.6*er));
 // 煙柱
 float hh=max(d.y,0.);float wd=(.050+hh*.46+.10*hh*hh)*(1.+.45*S(0.,1.6,SN));float dx=d.x+.16*hh*hh*1.4-.02*sin(hh*9.-T*.4);vec2 pq=vec2(dx/wd*1.2,hh*4.6-T*.22);float w=fb(pq*1.4+vec2(0.,-T*.10));float n=fb(pq*vec2(1.5,1.)+w*1.5);float n2_=fb(pq*vec2(1.5,1.)+w*1.5+vec2(.10,.22));float edge=S(1.25,.25,abs(dx)/wd+(.5-n)*1.5);float den=edge*S(-.015,.03,d.y)*growX(.62)*(.25+.75*er);
 float li=clamp((n-n2_)*4.+.45,0.,1.);vec3 sm=mix(vec3(.020,.015,.022),vec3(.150,.100,.105),li);sm+=vec3(2.1,.52,.10)*exp(-hh*4.6)*(.25+.9*li)*(.25+1.0*er+1.6*BURST)*S(.2,.8,n)*(1.+.25*sin(T*2.1)*sin(T*3.7));sm+=vec3(.8,.17,.05)*S(1.,.4,abs(dx)/wd)*li*er*exp(-hh*1.6)*.55;c=mix(c,sm,clamp(den*1.25,0.,1.));
 // 煙裡的閃電
 if(SN>0.){float k=exp(-abs(SN-.6)*7.)+exp(-fract(T/4.)*40.)*S(1.5,3.,SN);c+=vec3(.75,.72,1.)*bolt(vec2(q.x,q.y*1.35),vec2(cr.x-.06,cr.y*1.35+.42),vec2(cr.x+.03,cr.y*1.35+.08),floor(T/4.)*3.+2.,.0022)*k*1.3;c+=vec3(.35,.33,.55)*den*k*.35;}
 c+=vec3(1.,.30,.07)*exp(-r*5.)*(.14+.60*er+2.6*BURST);if(SN>0.){float wr=SN*.62;c+=vec3(1.6,.55,.18)*exp(-pow((r-wr)/(.012+.03*SN),2.))*exp(-SN*1.9)*.8;c+=vec3(.75,.72,1.)*(bolt(vec2(q.x,q.y*1.35),vec2(cr.x+.20,cr.y*1.35+.50),vec2(cr.x+.05,cr.y*1.35+.10),17.,.0030)*exp(-abs(SN-.28)*9.)+bolt(vec2(q.x,q.y*1.35),vec2(cr.x-.26,cr.y*1.35+.46),vec2(cr.x-.04,cr.y*1.35+.12),23.,.0026)*exp(-abs(SN-1.05)*8.))*2.;}return c;}
vec3 fount(vec2 u){vec2 cr=vec2((V.x-RO.x)/(V.y-RO.z)/F+.5,(5.0-RO.y)/(V.y-RO.z)/F/1.35+HZ);vec2 q=(u-cr)*vec2(1.,1.35);vec3 c=vec3(0.);float pw=S(.45,.95,DAY)*(.70+.10*sin(T*1.5708))+1.05*BURST;if(pw<.02)return c;
 for(int i=0;i<120;i++){float f=float(i);float lf=.95+.75*h1(f+2.);float ph=T/lf+h1(f);float k=fract(ph);float s=h1(f+floor(ph)*7.3);float a=(s-.5)*1.15*(.4+.6*h1(f+3.));float v=(.42+.38*h1(f+5.))*pw;vec2 vv=vec2(sin(a),cos(a))*v;float t=k*lf;vec2 p=vv*t+vec2(0.,-.40*t*t);vec2 dir=normalize(vv+vec2(0.,-.80*t)+1e-4);vec2 e=q-p;float al=dot(e,dir),ac=dot(e,vec2(dir.y,-dir.x));float g=exp(-ac*ac*(7e4+1e5*h1(f+9.)))*exp(-al*al*5500.);c+=mix(vec3(3.6,1.7,.45),vec3(1.7,.25,.03),k)*g*(1.-k*k)*1.25;}
 c+=vec3(2.6,.9,.2)*exp(-q.x*q.x*(900./(1.+pw)))*exp(-max(q.y,0.)*(9./pw))*S(-.03,.01,q.y)*.75*pw;return c;}
vec3 shade(vec3 p,vec3 rd,float t){float e=.0015*t+.003;vec3 n=normalize(vec3(H(p-vec3(e,0,0),8)-H(p+vec3(e,0,0),8),2.*e,H(p-vec3(0,0,e),8)-H(p+vec3(0,0,e),8)));float er=S(.35,.9,DAY);float nz=fb(p.xz*3.4);vec3 al=mix(vec3(.030,.025,.028),vec3(.085,.066,.064),nz)*(.6+.8*n2(p.xz*30.));
 vec3 cp=vec3(V.x,6.4,V.y);vec3 L=normalize(cp-p);float dl=length(cp-p);vec3 mL=normalize(vec3(-.6,.7,-.45));float sh=1.;for(int i=1;i<8;i++){float s=float(i)*float(i)*.03;vec3 q=p+mL*s;sh=min(sh,.5+7.*(q.y-H(q,5))/s*.14);}sh=clamp(sh,0.,1.);
 vec3 c=al*(vec3(.42,.40,.58)*max(dot(n,mL),0.)*sh+vec3(.10,.07,.10)*(.5+.5*n.y)+vec3(3.6,.95,.22)*max(dot(n,L)*.7+.3,0.)*(.35+1.2*er+2.*BURST)*6./(4.+dl*dl*.22));c+=vec3(.9,.25,.08)*pow(clamp(1.+dot(n,rd),0.,1.),3.)*.22*(.3+er);
 float fr=frontX(sX(p));float r=length(p.xz-V);float run=S(0.,1.,(DAY*1.25)*13.-r*.85);float lv=lava(p.xz)*S(0.,.10,fr);float fl=fb(vec2(atan(p.x-V.x,V.y-p.z)*9.,r*1.6-T*.55)+p.xz*.3);float cool=S(.30,.62,fl+(1.-lv)*.28);vec3 lc=hot(clamp(lv*1.15-cool*.55,0.,1.));float on=S(.05,.35,lv)*run;c=mix(c,lc*(.55+.7*er+.9*BURST)*(1.-cool*.72),on);
 float gl=lava(p.xz+vec2(.10,0.))+lava(p.xz-vec2(.10,0.))+lava(p.xz+vec2(0.,.16));c+=vec3(.9,.18,.03)*gl*run*.10*(1.-on);
 // 地面的裂縫
 float ck=abs(n2(p.xz*1.9+vec2(nz,fb(p.xz*2.+7.))*1.2)-.5);float w=S(0.,.04,fr)*S(.40,.08,fr);c+=vec3(1.9,.50,.09)*S(.045,.0,ck)*(1.6*w+.55*S(9.,3.,t)*er*(.6+.4*sin(T*1.3+p.x*3.))+.8*BURST)*(1.-S(.4,1.2,p.y));c+=vec3(1.9,.7,.18)*exp(-abs(fr-.02)*42.)*.9;
 float fg=1.-exp(-t*t*.0030);c=mix(c,mix(vec3(.050,.020,.028),vec3(.24,.075,.045),DAY),fg*.70);float low=exp(-max(p.y+.2,0.)*2.6)*S(5.,11.,t)*fb(vec2(p.x*.6+T*.08,p.z*.4));return mix(c,mix(vec3(.05,.022,.030),vec3(.42,.13,.06),DAY),low*.55);}
float march(vec3 ro,vec3 rd,float t0,float tm,int oc,float k){float t=t0;for(int i=0;i<220;i++){vec3 p=ro+rd*t;float d=p.y-H(p,oc);if(d<.0009*t)return t;t+=max(d*k,.004*t);if(t>tm||p.y>7.5)break;}return -1.;}
vec3 world(vec3 ro,vec3 rd,int hq){float t=hq==1?march(ro,rd,1.2,32.,7,.33):march(ro,rd,.6,30.,5,.6);return t>0.?shade(ro+rd*t,rd,t):sky(rd);}
vec3 scene(vec2 u){RO=vec3(.08*sin(T*.16),.80+.55*(1.-PUSH),-1.5*(1.-PUSH));vec3 rd=normalize(vec3((u.x-.5)*F,(u.y-HZ)*1.35*F,1.));rd.xy+=.0016*S(.5,.9,DAY)*vec2(sin(T*31.),sin(T*37.+1.))*BURST*2.5;vec3 c;
 if(rd.y<0.){float t=-(RO.y+.12)/rd.y;vec3 p=RO+rd*t;float th=march(RO,rd,1.2,min(t,32.),7,.33);if(th>0.&&th<t)c=shade(RO+rd*th,rd,th);
  else{vec2 w=p.xz;float a=fb(w*1.1+vec2(0.,-T*.05)),b=fb(w*1.7+a*2.+vec2(T*.03,-T*.07));float cr=abs(b-.5);float er=.35+.65*DAY;vec3 r=reflect(rd,vec3(0.,1.,0.));c=vec3(.018,.012,.014)*(1.+b)+world(p+vec3(0.,.02,0.),normalize(r+vec3((b-.5)*.10,.01,0.)),0)*.20;c+=hot(1.-S(.0,.055,cr))*S(.075,.0,cr)*er*growX(u.x)*(.8+1.2*BURST);c+=vec3(.9,.17,.03)*exp(-cr*16.)*.30*er*growX(u.x);}}
 else c=world(RO,rd,1);
 c+=fount(u);{vec2 cr=vec2((V.x-RO.x)/(V.y-RO.z)/F+.5,(5.0-RO.y)/(V.y-RO.z)/F/1.35+HZ);c+=spurt(u,cr,vec3(7.,4.,1.4),vec3(3.2,.62,.08),1.15,2.8)*1.7;
 if(SN>0.){float y=(u.y-HZ)*1.35;float pf=fb(vec2((u.x-cr.x)*5./(1.+SN),y*7.-SN*.5)+fb(u*6.-SN*.4)*1.4);float bl=S(.10+.16*SN,.0,abs(u.x-cr.x)-.10-.34*SN)*S(.16,.0,y-.05)*S(-.14,.02,y)*exp(-SN*.75)*S(0.,.2,SN);c=mix(c,vec3(.42,.15,.07)*(.4+1.6*pf)+vec3(1.5,.4,.08)*BURST*S(.5,.8,pf)*.6,clamp(bl*(pf*2.-.35),0.,.72));}}
 for(int i=0;i<34;i++){float f=float(i);float k=fract(T*(.05+.06*h1(f))+h1(f+4.));vec2 p=vec2(h1(f+7.)+.05*sin(T*.8+f*3.)+.05*k,.10+k*.95);float d=length((u-p)*vec2(1.,1.35));float s=.0011+.0022*pow(h1(f+3.),3.);c+=vec3(2.4,.85,.18)*(S(s,.0,d)+.10*exp(-d*170.))*sin(k*3.14)*(.25+.75*DAY)*(.5+.5*sin(T*5.+f*9.));}
 c*=1.-.40*S(.40,.18,u.y)-.34*S(.76,1.,u.y);return c;}`;
