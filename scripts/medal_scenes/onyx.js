SCENES.onyx=`
const float F=1.05,HZ=.47;vec3 RO;
vec4 hexc(vec2 p){const vec2 s=vec2(1.,1.7320508);vec4 a=floor(vec4(p,p-vec2(.5,.8660254))/s.xyxy)+.5;vec4 h=vec4(p-a.xy*s,p-a.zw*s-vec2(.5,.8660254));return dot(h.xy,h.xy)<dot(h.zw,h.zw)?vec4(h.xy,a.xy):vec4(h.zw,a.zw+.5);}
float hexd(vec2 p){p=abs(p);return max(dot(p,vec2(.5,.8660254)),p.x);}
float tall(vec2 c){float r=h2(floor(c*7.+.25)+.5);float side=S(.7,5.,abs(c.x-.045*c.y*c.x*0.-.2));float far=S(9.,17.,c.y);float k=.10+.55*r+side*(1.4+2.7*r)+far*(1.2+2.6*r)+.5*side*far*5.*r;float g=growX((c.x-RO.x)/max(c.y-RO.z,.6)/F+.5);float rv=S(.50,.30,abs(c.x-.25-.55*sin(c.y*.42)-.3*sin(c.y*.9+1.)));float rw=length(c-vec2(.3,9.));float wv=SN>0.?exp(-pow((rw-SN*8.5)/1.25,2.))*exp(-SN*.42):0.;k+=(1.15*wv+.45*k*S(0.,1.2,SN-rw/8.5))*S(.5,1.2,abs(c.x-.25-.55*sin(c.y*.42)-.3*sin(c.y*.9+1.)));float q=mix(k*g-.02,-.4,rv);return q<-.03?-.4:q;}
float cell(vec3 p,out float hd,out vec2 c,out float H){vec4 h=hexc(p.xz);hd=hexd(h.xy);c=p.xz-h.xy;H=tall(c);vec2 d=vec2(hd-.462,p.y-H);return length(max(d,0.))+min(max(d.x,d.y),0.);}
float flash(float t){float a=0.;for(int i=0;i<3;i++){float k=fract(t/8.+float(i)*.37);a+=exp(-k*46.)*(.55+.45*sin(k*900.));}return a;}
vec3 sky(vec3 rd,float fl){float v=rd.y/max(rd.z,.15);vec2 q=vec2(rd.x/max(rd.z,.15)*1.4,v*2.6);float w=fb(q+vec2(T*.03,0.));float cl=fb(q*1.6+w*2.1+vec2(-T*.02,T*.01));vec3 c=mix(vec3(.020,.018,.030),vec3(.085,.075,.110),cl*cl*1.7);c+=vec3(.95,.55,.16)*exp(-max(v,0.)*7.)*(.10+.42*DAY);c+=vec3(.95,.62,.25)*S(.50,.80,cl)*exp(-max(v,0.)*1.9)*.50*DAY;c+=vec3(.50,.55,.95)*fl*(.10+1.1*S(.35,.75,cl))*exp(-abs(v-.35)*1.6);return c;}
vec3 scene(vec2 u){RO=vec3(.12*sin(T*.18),2.55-.35*PUSH,-1.6+1.4*PUSH);vec3 rd=normalize(vec3((u.x-.5)*F,(u.y-HZ)*1.35*F,1.));float fl=max(flash(T)*S(.0,1.,SN),BURST*1.2);
 float t=.4,hd,H;vec2 cc;bool hit=false;for(int i=0;i<190;i++){vec3 p=RO+rd*t;float d=cell(p,hd,cc,H);if(p.y<-.10){hit=true;break;}if(d<.0012*t){hit=true;break;}t+=min(d*.95,max(.5-hd,0.)+.03);if(t>34.||(p.y>7.5&&rd.y>0.))break;}
 vec3 c;vec3 gold=vec3(1.,.62,.20);
 if(!hit){c=sky(rd,fl);vec2 q=vec2(u.x,u.y*1.35);float b=0.;
  if(SN>0.){float k=exp(-SN*2.6)*(.7+.3*sin(SN*60.));b+=bolt(q,vec2(.80,1.40),vec2(.815,.60),3.,.0042)*k*2.2+bolt(q,vec2(.74,1.05),vec2(.50,.66),9.,.0022)*k;for(int j=0;j<3;j++){float f=float(j);float s=SN-.32-.34*f;float kk=s>0.?exp(-s*5.)*(.65+.35*sin(s*80.)):0.;vec2 e1=vec2(.16+.33*f+.08*h1(f),.60+.05*h1(f+4.));b+=(bolt(q,vec2(e1.x+.12*(h1(f+2.)-.5),1.40),e1,31.+f*7.,.0038)*1.9+.8*bolt(q,vec2(e1.x+.02,1.0),e1+vec2(.16*(h1(f+6.)-.5)*2.,.05),51.+f*5.,.002))*kk;}
   b+=bolt(q,vec2(.22,1.40),vec2(.17,.72),21.,.003)*exp(-abs(SN-.45)*5.)*1.6;
   float ph=fract(T/8.);b+=bolt(q,vec2(.30,1.40),vec2(.12,.70),floor(T/8.)+4.,.0026)*exp(-ph*30.)*1.4*S(1.,3.,SN);float p2=fract(T/8.+.37);b+=bolt(q,vec2(.90,1.40),vec2(.96,.72),floor(T/8.+.37)+14.,.0026)*exp(-p2*30.)*1.4*S(1.,3.,SN);}
  c+=vec3(1.,.86,.62)*b*1.5;}
 else{vec3 p=RO+rd*t;float a;vec2 b2;float h;vec2 e=vec2(.0012*t+.001,0);
  if(p.y<-.09){p=RO+rd*((-.1-RO.y)/rd.y);vec2 w=p.xz+vec2(0.,T*.22);float f=fb(w*1.6+fb(w*1.3+T*.05)*1.6);float sk=S(.42,.60,f);c=(gold*vec3(1.,.8,.6)*(.40+2.6*(1.-sk))+vec3(1.4,.75,.25)*pow(1.-abs(2.*f-1.),14.))*exp(-max(t-5.,0.)*.03)*growX((p.x-RO.x)/max(p.z-RO.z,.5)/F+.5);}
  else{vec3 n=normalize(vec3(cell(p+e.xyy,a,b2,h)-cell(p-e.xyy,a,b2,h),cell(p+e.yxy,a,b2,h)-cell(p-e.yxy,a,b2,h),cell(p+e.yyx,a,b2,h)-cell(p-e.yyx,a,b2,h)));cell(p,hd,cc,H);
   float top=S(.5,.9,n.y);float id=h2(floor(cc*7.+.25)+2.);float br=n2(p.xz*vec2(60.,5.)+id*90.)*top+n2(vec2((p.x+p.z)*30.,p.y*1.5))*(1.-top);
   n=normalize(n+vec3(br-.5,0.,br-.5)*.05+vec3(id-.5,0.,fract(id*7.)-.5)*.10*top);vec3 r=reflect(rd,n);float fr=.06+.94*pow(1.-max(-dot(n,rd),0.),5.);
   vec3 L=normalize(vec3(.3,.42,.9));float sp=pow(max(dot(r,L),0.),26.);c=vec3(.010,.010,.013)*(1.+br)+sky(r,fl)*(fr*1.5+.10)+gold*sp*(.10+.75*DAY)+vec3(.7,.75,1.)*fl*max(n.y,0.)*.05;
   float up=growX((cc.x-RO.x)/max(cc.y-RO.z,.6)/F+.5);
   // 金邊：柱頂一圈、柱身縫裡透出的金光
   float trim=S(.055,.035,abs(hd-.445)+0.)*S(.05,.0,H-p.y);float ed=S(.418,.440,hd)*S(.028,.010,H-p.y);float lit=.35+.65*pow(.5+.5*sin(cc.x*1.3-cc.y*.9+T*1.0),2.);float rw=length(cc-vec2(.3,9.));float wv=SN>0.?exp(-pow((rw-SN*8.5)/1.1,2.))*exp(-SN*.5):0.;c+=vec3(1.5,1.05,.5)*wv*(ed*4.5+.10*top+1.6*(1.-top)*exp(-max(H-p.y,0.)*3.));c+=gold*ed*(.35+1.9*lit*DAY+3.*BURST)*up;
   float low=exp(-max(p.y+.25,0.)*2.1)*(1.-top);c+=gold*low*(1.1+.6*sin(T*.8+cc.x*2.))*up*(.35+.65*DAY);
   float vein=abs(fb(p.xy*1.7+p.zx*1.3+id*7.)-.5);c+=gold*S(.022,.0,vein)*(.20+1.1*DAY)*step(.55,id)*up*.8;
   float front=frontX((cc.x-RO.x)/max(cc.y-RO.z,.6)/F+.5);c+=gold*2.2*S(0.,.03,front)*S(.22,.04,front)*(ed*1.5+.10+.6*S(.03,.0,vein));}
  float fg=1.-exp(-t*t*.0030);c=mix(c,vec3(.030,.024,.034)+gold*.20*DAY*exp(-abs(rd.x-.08)*3.)+vec3(.12,.13,.25)*fl,fg*.92);}
 vec2 d=(u-vec2(.60,HZ+.02))*vec2(1.,1.35);c+=gold*exp(-length(d*vec2(.55,1.5))*6.5)*(.22*DAY+1.*BURST);
 c+=spurt(u,vec2(.60,.40),vec3(5.,3.4,1.4),vec3(2.2,1.0,.2),1.05,2.2)*1.3;for(int i=0;i<34;i++){float f=float(i);float k=fract(T*(.04+.05*h1(f))+h1(f+4.));vec2 p=vec2(h1(f+7.)+.05*sin(T*.7+f*3.),.05+k*.9);float d=length((u-p)*vec2(1.,1.35));c+=vec3(2.2,1.3,.4)*(S(.0009+.0018*pow(h1(f+3.),3.),.0,d)+.05*exp(-d*170.))*sin(k*3.14)*(.15+.85*DAY)*(.5+.5*sin(T*4.+f*9.));}
 c*=1.-.35*S(.34,.06,u.y)-.30*S(.72,1.,u.y);return c;}`;
