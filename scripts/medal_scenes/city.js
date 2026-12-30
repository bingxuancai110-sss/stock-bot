SCENES.city=`
const float F=1.0,HZ=.235;vec3 RO;
const vec2 TW=vec2(1.75,12.5);
float tall(vec2 id){if(id.y<8.)return -1.;if(length(id+.5-TW)<1.9)return .35+.35*h2(id);float r=h2(id+.7);float k=.5+1.4*r+3.6*pow(h2(id+4.),5.)+S(9.,20.,id.y)*(1.2+2.6*r);return k*(.72+.5*n2(id*.22));}
float one(float y){float r;if(y<1.7)r=mix(.66,.46,y/1.7);else if(y<6.9){float k=fract((y-1.7)/.65);r=.40+.11*k-.05*S(.93,1.,k);}else if(y<7.5)r=.30;else if(y<7.95)r=.20;else r=.085*S(9.6,7.95,y)+.012;return r;}
float tower(vec3 p){vec3 q=p-vec3(TW.x,0.,TW.y);float g=growX((TW.x-RO.x)/(TW.y-RO.z)/F+.5);float top=9.6*g;q.xz=rot(.42)*q.xz;float r=one(q.y+9.6-top);vec2 a=abs(q.xz);float d=max(max(a.x,a.y),(a.x+a.y)*.80)-r;return max(d*.72,q.y-top);}
float hgt(vec2 id){float g=growX((id.x+.5-RO.x)/max(id.y+.5-RO.z,1.)/F+.5);return tall(id)*g;}
float blk(vec3 p,out vec2 id,out float bd){id=floor(p.xz);vec2 q=p.xz-id-.5;vec2 s=vec2(.30+.14*h2(id+8.),.30+.14*h2(id+6.));vec2 a=abs(q)-s;float H=hgt(id);bd=.5-max(abs(q.x),abs(q.y));vec3 d=vec3(a.x,p.y-H,a.y);float m=length(max(d,0.))+min(max(d.x,max(d.y,d.z)),0.);
 float H2=H*1.0+.35*step(.6,h2(id+2.));vec3 e=vec3(abs(q.x)-s.x*.55,p.y-H2,abs(q.y)-s.y*.55);m=min(m,length(max(e,0.))+min(max(e.x,max(e.y,e.z)),0.));return m;}
vec3 sky(vec2 q){float v=max(q.y,0.);vec3 c=mix(vec3(.30,.13,.34),vec3(.040,.034,.125),S(.0,.30,v));c=mix(c,vec3(.008,.010,.040),S(.20,.80,v));c=mix(c*.45,c,DAY);c+=mix(vec3(.02,.10,.20),vec3(.85,.28,.52),.5+.5*DAY)*exp(-v*8.)*.38;c+=vec3(.05,.42,.60)*exp(-length((q-vec2(.16,.10))*vec2(1.,1.5))*4.)*.42*(.4+DAY);
 float cl=fb(vec2(q.x*2.4+T*.02,v*7.));c+=vec3(.50,.20,.42)*S(.46,.80,cl)*S(.75,.16,v)*S(.02,.10,v)*.62*(.4+DAY);return c;}
vec3 win(vec2 w,vec2 sc,float seed,float on,vec3 tint){vec2 g=w*sc;vec2 i=floor(g),f=fract(g);float r=h2(i+seed*31.);float fl=h2(vec2(i.y,seed*17.));float l=step(1.-on,r*.75+fl*.25);float m=S(.08,.20,f.x)*S(.92,.80,f.x)*S(.14,.28,f.y)*S(.90,.76,f.y);vec3 k=r>.93?vec3(.45,.85,1.):r>.86?vec3(1.,.45,.85):mix(vec3(1.,.72,.38),tint,.35);return k*l*m*(.7+.3*sin(T*.6+r*80.));}
vec3 city(vec3 ro,vec3 rd,float t0,int hq){float t=t0,bd;vec2 id;bool hit=false,tw=false;for(int i=0;i<230;i++){if(hq==0&&i>90)break;vec3 p=ro+rd*t;float d=1e3;if(p.z>7.5){d=blk(p,id,bd);if(d<.0012*t){hit=true;break;}d=min(d,bd+.03);}else d=max((7.6-p.z)/max(rd.z,.1),.05);float w=tower(p);if(w<.0012*t){hit=tw=true;break;}t+=min(d,w);if(t>40.||p.y>10.5)break;if(p.y<0.){vec3 g=vec3(.05,.03,.07)+vec3(1.,.55,.25)*(S(.10,.0,abs(fract(p.x)-.02))+S(.10,.0,abs(fract(p.z)-.02)))*.5*(.2+.8*DAY);return mix(g,sky(vec2(rd.x/max(rd.z,.1)/F,.03))*.75,1.-exp(-max(t-7.,0.)*.06));}}
 vec2 sq=vec2(rd.x,rd.y)/max(rd.z,.1)/F;if(!hit){vec3 c=sky(sq);if(hq==1)c+=stars(vec2(sq.x+.5,sq.y/1.35+HZ),S(.2,.6,sq.y)*.8);return c;}
 vec3 p=ro+rd*t;vec3 c;float glow=0.;
 if(tw){vec3 q=p-vec3(TW.x,0.,TW.y);float g=growX((TW.x-RO.x)/(TW.y-RO.z)/F+.5);q.y+=9.6-9.6*g;q.xz=rot(.42)*q.xz;vec2 a=abs(q.xz);float fx=a.x>a.y?q.z:q.x;float k=(q.y-1.7)/.65;float lit=clamp((DAY-.45)*2.2,0.,1.);float wave=S(.0,.25,SN*3.2-q.y*.35)+.0;
  c=vec3(.020,.050,.065)*(a.x>a.y?1.:.55);c+=win(vec2(fx,q.y),vec2(15.,13.),3.,.45+.4*lit,vec3(.6,1.,.95))*(.42+.45*lit);
  if(q.y>1.7&&q.y<6.9){float f=fract(k);c+=mix(vec3(.25,1.,.85),vec3(1.,.55,.9),.5+.5*sin(floor(k)*.8-T*1.1))*(S(.10,.0,1.-f)*1.7+.10)*(.15+lit*(.6+.9*wave));}
  if(q.y>6.9)c+=vec3(.5,1.,.95)*(.12+1.1*lit*(.5+wave))*(.6+.4*sin(q.y*40.));if(q.y>8.)c+=vec3(1.,.5,.6)*lit*1.2;}
 else{float H=hgt(id);vec2 q=p.xz-id-.5;vec2 s=vec2(.30+.14*h2(id+8.),.30+.14*h2(id+6.));float sx=abs(q.x)/s.x,sy=abs(q.y)/s.y;bool side=sx>sy;float seed=h2(id+1.);vec3 base=mix(vec3(.022,.026,.062),vec3(.060,.038,.085),seed);c=base*(side?.55:1.)*(.5+.5*DAY);
  if(p.y<H-.05){float rw=length(p.xz-TW);float wv=SN>0.?exp(-pow((rw-SN*7.)/1.1,2.))*exp(-SN*.35):0.;float af=S(0.,1.,SN-rw/7.);float on=(.16+.40*seed)*(.4+.75*DAY)+.22*af+.5*wv;c+=mix(vec3(.2,.9,1.),vec3(1.,.35,.85),seed)*wv*(.35+.9*S(.90,.98,side?sy:sx));c+=win(vec2(side?q.y:q.x,p.y),vec2(11.+floor(seed*6.),9.+floor(fract(seed*9.)*7.)),seed,on,vec3(.7,.8,1.))*(side?.55:1.)*(.95+.35*af+2.*wv);
   if(fract(seed*13.)>.72){float ed=S(.90,.98,side?sy:sx);c+=(fract(seed*29.)>.5?vec3(.15,.85,1.):vec3(1.,.25,.75))*ed*1.5*(.3+.7*DAY);}}
  else c+=vec3(.05,.03,.08)*(.4+.6*DAY)+(fract(seed*5.)>.6?vec3(1.,.15,.2)*S(.5,1.,sin(T*1.8+seed*30.))*S(.08,.02,length(q)):vec3(0.));
  c+=mix(vec3(.4,.2,.5),vec3(.9,.45,.35),seed)*exp(-p.y*3.2)*.22;
  float fr=frontX((id.x+.5-RO.x)/max(id.y+.5-RO.z,1.)/F+.5);float w=S(0.,.03,fr)*S(.24,.05,fr);vec2 gq=abs(fract(vec2(side?q.y:q.x,p.y)*vec2(6.,5.))-.5);c+=vec3(.25,.95,1.)*w*(S(.40,.49,max(gq.x,gq.y))*1.2+.10);}
 float fg=1.-exp(-max(t-7.,0.)*.052);c=mix(c,sky(vec2(sq.x,.03))*.75,fg*.85);return c;}
vec3 scene(vec2 u){RO=vec3(.10*sin(T*.15),.62+.5*(1.-PUSH),-2.4*(1.-PUSH));vec3 rd=normalize(vec3((u.x-.5)*F,(u.y-HZ)*1.35*F,1.));vec3 c;
 if(rd.y<0.){float t=-RO.y/rd.y;vec3 p=RO+rd*t;if(p.z>7.9){c=city(RO,rd,1.,1);}
  else{float k=1./(1.+t*.10);vec2 w=p.xz;vec2 rp=vec2(n2(w*vec2(2.6,6.)+vec2(T*.4,-T*.7))-.5,n2(w*vec2(3.4,9.)-vec2(T*.4,T*.9))-.5)+.5*vec2(n2(w*vec2(11.,23.)+T*1.2)-.5,n2(w*vec2(9.,27.)-T*1.4)-.5);vec3 n=normalize(vec3(rp.x*.05*k,1.,rp.y*.16*k));vec3 r=reflect(rd,n);r.y=abs(r.y)+.003;r=normalize(r);vec3 a=city(p+vec3(0.,.02,0.),r,.3,0);float fr=.22+.78*pow(1.-max(-rd.y,0.),4.);c=a*fr*vec3(.80,.88,1.05)+vec3(.006,.010,.028);}}
 else c=city(RO,rd,1.,1);
 // 塔頂的光束
 float g=S(.1,1.,SN);vec2 tp=vec2((TW.x-RO.x)/(TW.y-RO.z)/F+.5,(8.4-RO.y)/(TW.y-RO.z)/F/1.35+HZ);vec2 d=(u-tp)*vec2(1.,1.35);float r=length(d),an=atan(d.x,d.y);
 for(int i=0;i<7;i++){float f=float(i);float a0=(f-3.)*.42+.30*sin(T*.7854+f*1.7);c+=mix(vec3(.35,.85,1.),vec3(1.,.45,.85),f/6.)*exp(-pow((an-a0)/(.030+.02*h1(f)),2.))*exp(-r*1.5)*S(0.,.05,r)*(.42+.7*BURST)*g;}
 for(int i=0;i<90;i++){float f=float(i);float h=fract(f/90.+T/8.);float a=h*TAU*4.+f*.0-T*.7854;float rr=(1.25-.85*h)*(1.+.6*exp(-SN*1.5));vec3 w=vec3(TW.x+cos(a)*rr,h*9.2*S(0.,1.6,SN)+.3,TW.y+sin(a)*rr);float dz=w.z-RO.z;vec2 s=vec2((w.x-RO.x)/dz/F+.5,(w.y-RO.y)/dz/F/1.35+HZ);float e=length((u-s)*vec2(1.,1.35));float bh=sin(a)>.1&&abs(cos(a)*rr)<.45?0.:1.;c+=mix(vec3(.35,.95,1.2),vec3(1.4,.55,1.1),h)*(S(.0044,.0,e)*2.2+.20*exp(-e*120.))*bh*S(0.,.5,SN)*S(1.,.85,h);}
 c+=vec3(.55,.80,1.)*exp(-r*7.)*(.16*g+1.3*BURST);c+=vec3(1.,.5,.8)*exp(-abs(d.y+.30)*9.)*.10*BURST;
 c+=spurt(u,tp,vec3(2.5,3.,3.6),vec3(1.4,.35,1.1),.62,1.8)*.8;c*=1.-.40*S(.40,.10,u.y)-.22*S(.75,1.,u.y);return c;}`;
