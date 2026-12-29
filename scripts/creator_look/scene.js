// 創作者主卡「創世」的山谷場景 (WebGL 光線步進)。太重，手機不即時算；用 bake.js 先算成影片。
window.creatorScene=(cv)=>{const gl=cv.getContext('webgl',{preserveDrawingBuffer:true,antialias:false});
const FS=`precision highp float;uniform vec2 R;uniform float T,HX,DAY,LIFE,BURST,NIGHT,WAVE,PUSH;
float h1(float n){return fract(sin(n*127.1)*43758.5453);}
float h2(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y);}
vec3 nd(vec2 p){vec2 i=floor(p),f=fract(p);vec2 u=f*f*(3.-2.*f),du=6.*f*(1.-f);float a=h2(i),b=h2(i+vec2(1,0)),c=h2(i+vec2(0,1)),d=h2(i+vec2(1,1));return vec3(a+(b-a)*u.x+(c-a)*u.y+(a-b-c+d)*u.x*u.y,du*(vec2(b-a,c-a)+(a-b-c+d)*u.yx));}
const mat2 M=mat2(.8,-.6,.6,.8);
float fb(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*n2(p);p=M*p*2.03+3.1;a*=.5;}return s;}
const float F=.95,HZ=.178;const vec3 CAM=vec3(0.,.55,0.);
float grow(float x){float k=clamp((HX*1.36-.05-x)/.26,0.,1.);float e=1.-pow(1.-k,3.);return (e+sin(k*3.14159)*.09*k)*LIFE;}
float scrx(vec3 p){return p.x/max(p.z,.1)/F+.5;}
// 地形：兩側高、中間是谷，太陽在谷口
float shape(vec2 q){float c=q.x-(.10*q.y);float side=smoothstep(.3,5.2,abs(c));float far=smoothstep(3.,9.,q.y);return side*far;}
float peaks(vec2 q){return 2.9*exp(-dot((q-vec2(-3.3,11.))*vec2(.50,.34),(q-vec2(-3.3,11.))*vec2(.50,.34)))+3.0*exp(-dot((q-vec2(5.2,12.5))*vec2(.46,.32),(q-vec2(5.2,12.5))*vec2(.46,.32)))+1.5*exp(-dot((q-vec2(-6.2,9.))*vec2(.6,.5),(q-vec2(-6.2,9.))*vec2(.6,.5)))+1.55*exp(-dot((q-vec2(-1.1,18.5))*vec2(.42,.4),(q-vec2(-1.1,18.5))*vec2(.42,.4)))+1.7*exp(-dot((q-vec2(4.4,19.5))*vec2(.36,.4),(q-vec2(4.4,19.5))*vec2(.36,.4)));}
float terr(vec2 q,int oc){vec2 p=q*.62+vec2(3.7,1.2);float a=0.,b=1.;vec2 d=vec2(0.);for(int i=0;i<9;i++){if(i>=oc)break;vec3 n=nd(p);d+=n.yz;a+=b*n.x/(1.+dot(d,d));b*=.5;p=M*p*2.;}
 float pk=peaks(q);return -.42+shape(q)*(a*1.55+.05)+pk*(.45+.62*a)-.62*smoothstep(8.6,6.4,q.y);}
float H(vec3 p,int oc){float h=terr(p.xz,oc);return mix(-.45,h,clamp(grow(scrx(p)),0.,1.15));}
vec3 SUND(){return normalize(vec3((.585-.5)*F,(.030+.088*DAY*DAY-.035*(1.-DAY))*1.35*F,1.));}
vec3 sky(vec3 rd){float u=rd.x/max(rd.z,.05)/F,v=rd.y/max(rd.z,.05)/F/1.35;v=max(v,0.);vec3 sd=SUND();vec2 d=vec2(u-sd.x/sd.z/F,(rd.y/max(rd.z,.05)-sd.y/sd.z)/F);float r=length(d);
 vec3 night=mix(vec3(.022,.040,.100),vec3(.004,.008,.034),smoothstep(0.,.7,v));
 vec3 dawn=mix(vec3(1.05,.60,.28),vec3(.86,.34,.34),smoothstep(.03,.17,v));dawn=mix(dawn,vec3(.33,.19,.44),smoothstep(.13,.36,v));dawn=mix(dawn,vec3(.060,.090,.250),smoothstep(.30,.72,v));
 vec3 c=mix(night,dawn,DAY);
 float nk=mix(1.,smoothstep(.22,.62,v)*.75,DAY);
 for(int k=0;k<2;k++){float s=k==0?115.:210.;vec2 sp=vec2(u,v*1.35)*s;float sr=h2(floor(sp)+float(k)*17.);c+=vec3(.92,.96,1.)*pow(smoothstep(.955,1.,sr),2.)*1.5*smoothstep(.12+.34*fract(sr*531.),0.,length(fract(sp)-.5+.25*vec2(fract(sr*91.)-.5,fract(sr*37.)-.5)))*(.55+.45*sin(T*2.2+sr*190.))*(k==0?1.1:.55)*nk;}
 float ml=(u*.86-(v-.42)*.80);float mw=exp(-ml*ml/.016);float du=fb(vec2(u,v)*7.+3.);c+=mw*(vec3(.13,.13,.30)*smoothstep(.25,.75,du)+vec3(.20,.11,.16)*pow(du,3.))*nk*1.15;
 // 夜裡的極光，天亮就退
 if(NIGHT>.01){for(int k=0;k<3;k++){float fk=float(k);float yb=.20+.10*fk+.055*sin(u*4.2+T*.35+fk*2.)+.025*sin(u*11.-T*.5+fk);float a=(v-yb);float cur=smoothstep(-.012,.055,a)*exp(-max(a,0.)*(7.-fk))*(.18+1.05*pow(n2(vec2(u*30.+fk*9.+T*.3+a*3.,T*.25)),1.5)+.35*n2(vec2(u*75.-T*.4,fk)))*(.45+.55*n2(vec2(u*3.+fk*4.-T*.12,2.)));c+=mix(vec3(.10,.95,.55),vec3(.45,.25,1.),clamp(a*4.+fk*.22,0.,1.))*cur*.62*NIGHT;}}
 c+=vec3(1.,.52,.22)*exp(-r*4.6)*.60*DAY+vec3(1.,.78,.46)*exp(-r*15.)*1.25*DAY+vec3(1.,.86,.6)*exp(-max(r-.034,0.)*42.)*1.6*DAY;
 // 雲
 vec2 q=vec2(u*2.2+T*.018,v*8.5);float w=fb(q*.7+T*.01);float cl=fb(q+w*1.7);float up=fb(q+w*1.7+vec2(d.x*.6,-.42));float band=smoothstep(.045,.14,v)*smoothstep(.70,.26,v);
 float den=smoothstep(.45,.78,cl)*band;float lit=clamp((cl-up)*4.2+.45,0.,1.);
 vec3 cc=mix(vec3(.20,.12,.28),mix(vec3(1.05,.42,.38),vec3(1.35,.84,.50),exp(-r*4.)),lit*(.45+.8*exp(-r*1.7)));cc=mix(vec3(.022,.032,.070),cc,DAY);c=mix(c,cc,den*mix(.45,.88,DAY));
 c+=vec3(1.6,1.2,.75)*den*(1.-den)*exp(-r*7.)*1.3*DAY;
 c=mix(c,vec3(11.,8.6,5.6),smoothstep(.037,.033,r)*smoothstep(.42,.68,DAY));
 return c;}
float wv(vec2 q){float d=length(q-vec2(1.6,17.));float r=WAVE*21.;return WAVE>0.&&WAVE<1.?exp(-abs(d-r)*1.5)*smoothstep(1.,.75,WAVE)+.35*exp(-max(r-d,0.)*.35)*step(d,r)*smoothstep(1.,.5,WAVE):0.;}
vec3 shadeT(vec3 p,vec3 rd,float t){float e=.0016*t+.004;int oc=9;vec3 n=normalize(vec3(H(p-vec3(e,0,0),oc)-H(p+vec3(e,0,0),oc),2.*e,H(p-vec3(0,0,e),oc)-H(p+vec3(0,0,e),oc)));
 vec3 sd=SUND();vec3 L=normalize(vec3((1.6-p.x)*.42,1.05+1.2*DAY,-.55));float sh=1.;for(int i=1;i<9;i++){float s=float(i)*float(i)*.028;vec3 q=p+L*s;sh=min(sh,.5+7.*(q.y-H(q,5))/s*.12);}sh=clamp(sh,0.,1.);
 float df=max(dot(n,L),0.)*sh;float steep=1.-n.y;float nz=fb(p.xz*3.1);
 vec3 rock=mix(vec3(.23,.165,.175),vec3(.115,.090,.115),nz)*(0.75+.5*n2(vec2(p.y*22.+nz*4.,p.x*.7)));
 float tl=smoothstep(.62,.30,steep)*smoothstep(1.05,.45,p.y+nz*.7-.2);float tex=n2(p.xz*34.)*.6+n2(p.xz*71.)*.4;rock=mix(rock,mix(vec3(.018,.036,.034),vec3(.070,.082,.052),tex),tl);
 float snow=smoothstep(1.05,1.70,p.y+nz*.95-.15)*smoothstep(.70,.42,steep);rock=mix(rock,vec3(.86,.85,.95),snow);
 vec3 lc=mix(vec3(.10,.17,.33),vec3(3.1,1.42,.66),smoothstep(0.,.8,DAY)),am=mix(vec3(.030,.055,.125),vec3(.30,.27,.60),DAY);
 vec3 c=rock*(lc*df+am*(.55+.45*n.y)+vec3(.05,.30,.20)*NIGHT*.55*max(n.y,0.));
 float rim=pow(clamp(1.+dot(n,rd),0.,1.),3.5);c+=mix(vec3(.02,.05,.10),vec3(1.4,.62,.28),DAY)*rim*.30;
 c*=mix(.30,1.,smoothstep(-.02,.34,p.y));
 // 大氣
 float fg=1.-exp(-t*t*.0042);vec3 hz=mix(vec3(.022,.042,.095),mix(vec3(.62,.30,.40),vec3(1.25,.66,.34),pow(max(dot(rd,sd),0.),14.)),DAY);c=mix(c,hz,fg*.86);
 float low=exp(-max(p.y+.1,0.)*4.2)*smoothstep(3.,10.,t)*(.55+.45*fb(vec2(p.x*.6+T*.06,p.z*.4+p.y*2.)));c=mix(c,hz*1.25,low*.62);
 // 剛長出來時：金色等高線和格線，慢慢退成實景
 float x=scrx(p);float front=HX*1.36-.05-x;float wire=smoothstep(.0,.05,front)*smoothstep(.46,.14,front)*LIFE;
 if(wire>.001){float fr=t*.0035;float a=abs(fract(p.y*7.)-.5)/7.;float l1=smoothstep(fr*.9+.002,.0,a);vec2 g=abs(fract(p.xz*2.2)-.5)/2.2;float l2=smoothstep(fr*.8+.002,0.,min(g.x,g.y));c=mix(c,c*.18,wire*.75);c+=vec3(1.5,.92,.38)*(l1*1.15+l2*.42)*wire;c+=vec3(1.7,1.,.45)*exp(-abs(front-.02)*42.)*1.3*LIFE;}
 float wq=wv(p.xz);if(wq>.002){float a2=abs(fract(p.y*7.)-.5)/7.;c+=vec3(1.7,.95,.40)*wq*(.28+1.1*smoothstep(.0035*t+.003,0.,a2)+.9*rock.g);}
 return c;}
float march(vec3 ro,vec3 rd,float t0,float tm,int oc,float k){float t=t0;for(int i=0;i<230;i++){vec3 p=ro+rd*t;float d=p.y-H(p,oc);if(d<.0009*t)return t;t+=max(d*k,.004*t);if(t>tm||p.y>5.2)break;}return -1.;}
float tree(float x,float y,float n,float seed,float hh,float base){float s=0.;for(int o=-1;o<=1;o++){float c=floor(x*n)+float(o);float r=h1(c+seed);float cx=(c+.5+(h1(c+seed+4.)-.5)*.85)/n;float g=clamp(grow(cx),0.,1.1);float Hh=hh*(.40+.80*r)*g;if(Hh<.002)continue;float t=(y-base)/Hh;if(t<0.||t>1.)continue;float lay=fract(t*9.+r*3.);float w=Hh*.215*pow(1.-t,.85)*(.45+.55*(1.-lay))+.0005;w*=.82+.36*n2(vec2(y*900.,c));s=max(s,smoothstep(.0018,0.,abs(x-cx)-w));}return s;}
vec3 world(vec3 ro,vec3 rd,bool refl){float t=refl?march(ro,rd,.6,24.,5,.62):march(ro,rd,1.5,24.,7,.27);vec3 c;if(t>0.)c=shadeT(ro+rd*t,rd,t);else c=sky(rd);return c;}
void main(){vec2 u=gl_FragCoord.xy/R;float sway=sin(T*.16)*.05;vec3 ro=CAM+vec3(sway,.55*(1.-PUSH),-1.6*(1.-PUSH));vec3 rd=normalize(vec3((u.x-.5)*F-sway*.09,(u.y-HZ)*1.35*F,1.));vec3 c;
 float bank=HZ+.006+.030*pow(abs(u.x-.54)*2.,2.2);
 if(rd.y<0.){float t=-(CAM.y+.0)/rd.y;vec3 p=ro+rd*t;float tt=t>0.?t:1e3;float th=march(ro,rd,1.5,min(tt,24.),7,.27);
  if(th>0.&&th<tt)c=shadeT(ro+rd*th,rd,th);
  else{vec2 w=p.xz;float k=1./(1.+t*.12);vec2 rp=vec2(n2(w*vec2(2.2,5.)+vec2(T*.35,-T*.8))-.5,n2(w*vec2(3.1,7.)-vec2(T*.4,T*1.))-.5)+.55*vec2(n2(w*vec2(9.,17.)+T*1.3)-.5,n2(w*vec2(8.,21.)-T*1.5)-.5);
   vec3 n=normalize(vec3(rp.x*.055*k,1.,rp.y*.11*k));vec3 r=reflect(rd,n);r.y=abs(r.y)+.002;c=world(p+vec3(0.,.01,0.),normalize(r),true);float fr=.20+.80*pow(1.-max(-rd.y,0.),4.);c=c*fr*vec3(.86,.88,.98)+mix(vec3(.004,.010,.026),vec3(.030,.030,.070),DAY)*(1.-fr);
   c+=vec3(1.7,1.,.45)*wv(p.xz)*(.10+.9*smoothstep(.05,.45,rp.x+rp.y));vec3 sd=SUND();float sp=pow(max(dot(normalize(r),sd),0.),420.);c+=vec3(2.4,1.5,.75)*sp*DAY*.9;
   // 光走過時水面亮一圈
   float fx=exp(-pow((u.x-HX)/.07,2.))*LIFE*(1.-smoothstep(.93,1.,HX));c+=vec3(1.,.66,.30)*fx*(.10+.55*smoothstep(.1,.5,rp.x+rp.y));}}
 else c=world(ro,rd,false);
 // 岸邊樹林
 float t1=tree(u.x,u.y,40.,3.,.050,bank-.002);vec3 tc=mix(vec3(.006,.010,.022),vec3(.075,.045,.066),DAY);c=mix(c,tc,t1*.96);
 if(u.y<bank&&u.y>HZ-.012-.028*pow(abs(u.x-.54)*2.,2.2)){float g=clamp(grow(u.x),0.,1.);c=mix(c,mix(vec3(.005,.008,.018),vec3(.050,.030,.048),DAY),g*smoothstep(0.,.003,bank-u.y));}
 float sd2=smoothstep(.20,.50,abs(u.x-.5));float t2=tree(u.x,u.y,13.,40.,.165*sd2+.002,HZ-.046);c=mix(c,mix(vec3(.002,.004,.011),vec3(.016,.010,.024),DAY),t2);
 // 光束 (螢幕空間)
 vec3 sd=SUND();vec2 sp=vec2(sd.x/sd.z/F+.5,sd.y/sd.z/F/1.35+HZ);vec2 d=(u-sp)*vec2(1.,1.35);float r=length(d),an=atan(d.x,d.y);
 float ray=pow(n2(vec2(an*6.5+T*.05,1.)),2.)*.8+pow(n2(vec2(an*16.-T*.07,5.)),3.)*.9;ray*=exp(-r*2.1)*smoothstep(-.03,.10,d.y);c+=vec3(1.,.66,.36)*ray*(.40*DAY*DAY+1.1*BURST);
 c+=vec3(1.,.62,.30)*exp(-r*3.4)*(.10*DAY+.55*BURST);
 c+=vec3(1.,.74,.45)*exp(-abs(d.y)*110.)*exp(-abs(d.x)*3.2)*(1.5*BURST+.10*DAY*DAY*smoothstep(.6,1.,DAY));
 for(int k=0;k<4;k++){float fk=float(k);vec2 gp=sp+(vec2(.44,.62)-sp)*(.45+.42*fk);float gr=length((u-gp)*vec2(1.,1.35));float rad=.030+.022*fract(fk*2.7);c+=mix(vec3(1.,.55,.25),vec3(.45,.55,1.),fk/3.)*smoothstep(rad,rad*.82,gr)*(.5+.5*gr/rad)*.13*BURST;}
 float col=exp(-pow((u.x-HX)/.032,2.))*smoothstep(.12,.46,u.y)*smoothstep(.62,.46,u.y);c+=vec3(1.,.70,.34)*col*.17*LIFE*(1.-smoothstep(.95,1.,HX));
 c*=1.-(.40*smoothstep(.46,.33,u.y)*DAY*(1.-.75*exp(-r*9.))+.12*smoothstep(.70,.95,u.y)+.22*smoothstep(.15,.03,u.y));
 c=(c*(2.51*c*.62+.03))/(c*(2.43*c*.62+.59)*.62+.14)*.62;c=pow(clamp(c,0.,1.),vec3(.80));c+=(h2(gl_FragCoord.xy+T)-.5)/300.;gl_FragColor=vec4(c,1.);}`;
const pr=gl.createProgram();[[gl.VERTEX_SHADER,'attribute vec2 a;void main(){gl_Position=vec4(a,0,1);}'],[gl.FRAGMENT_SHADER,FS]].forEach(s=>{const o=gl.createShader(s[0]);gl.shaderSource(o,s[1]);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(o));gl.attachShader(pr,o);});
gl.linkProgram(pr);if(!gl.getProgramParameter(pr,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(pr));gl.useProgram(pr);
gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);const l=gl.getAttribLocation(pr,'a');gl.enableVertexAttribArray(l);gl.vertexAttribPointer(l,2,gl.FLOAT,false,0,0);
const U=k=>gl.getUniformLocation(pr,k);
return (o)=>{gl.viewport(0,0,cv.width,cv.height);gl.uniform2f(U('R'),cv.width,cv.height);for(const k of ['T','HX','DAY','LIFE','BURST','NIGHT','WAVE','PUSH'])gl.uniform1f(U(k),o[k]);gl.drawArrays(gl.TRIANGLES,0,3);gl.finish();};};
