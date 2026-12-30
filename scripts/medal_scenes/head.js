// 勳章獎勵主卡的立體場景 (WebGL 光線步進)。太重，手機不即時算；用 bake.js 先算成影片。
window.SCENES={};
window.rewardScene=(cv,id)=>{const gl=cv.getContext('webgl2',{preserveDrawingBuffer:true,antialias:false});gl.getExtension('EXT_color_buffer_float');gl.getExtension('OES_texture_float_linear');
const HEAD=`precision highp float;uniform vec2 R;uniform float T,HX,DAY,BURST,PUSH,SN,GA;
#define TAU 6.28318
#define S smoothstep
float h1(float n){return fract(sin(n*127.1)*43758.5453);}
float h2(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y);}
const mat2 M=mat2(.8,-.6,.6,.8);
float fb(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*n2(p);p=M*p*2.03+3.1;a*=.5;}return s;}
float n3(vec3 p){float z=floor(p.z),f=fract(p.z);f=f*f*(3.-2.*f);return mix(n2(p.xy+z*vec2(37.,17.)),n2(p.xy+(z+1.)*vec2(37.,17.)),f);}
mat2 rot(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
float growX(float x){float k=clamp((HX*1.36-.05-x)/.26,0.,1.);float e=1.-pow(1.-k,3.);return e+sin(k*3.14159)*.09*k;}
float frontX(float x){return HX*1.36-.05-x;}
vec3 tone(vec3 c){c=(c*(2.51*c*.62+.03))/(c*(2.43*c*.62+.59)*.62+.14)*.62;return pow(clamp(c,0.,1.),vec3(.80));}
vec3 stars(vec2 u,float d){vec3 c=vec3(0.);for(int k=0;k<2;k++){float s=k==0?115.:210.;vec2 sp=vec2(u.x,u.y*1.35)*s;float sr=h2(floor(sp)+float(k)*17.);c+=vec3(.92,.96,1.)*pow(S(.955,1.,sr),2.)*1.5*S(.12+.34*fract(sr*531.),0.,length(fract(sp)-.5+.25*vec2(fract(sr*91.)-.5,fract(sr*37.)-.5)))*(.55+.45*sin(T*2.2+sr*190.))*(k==0?1.1:.55);}return c*d;}
// 高潮那一下噴出來的東西：拋物線，拖一條尾巴
vec3 spurt(vec2 u,vec2 o,vec3 hot0,vec3 col,float pw,float life){if(SN<=0.||SN>life*1.5)return vec3(0.);vec2 q=(u-o)*vec2(1.,1.35);vec3 c=vec3(0.);for(int i=0;i<70;i++){float f=float(i);float lf=life*(.5+h1(f+2.));float k=(SN-.18*h1(f+8.))/lf;if(k<0.||k>1.)continue;float a=(h1(f)-.5)*2.7*(.35+.65*h1(f+3.));float v=(.35+.85*pow(h1(f+5.),2.))*pw;vec2 vv=vec2(sin(a),cos(a))*v;float t=k*lf;vec2 p=vv*t+vec2(0.,-.34*t*t);vec2 dr=normalize(vv+vec2(0.,-.68*t)+1e-4);vec2 e=q-p;float al=dot(e,dr),ac=dot(e,vec2(dr.y,-dr.x));float sz=.6+1.6*pow(h1(f+9.),4.);float g=exp(-ac*ac*2.2e5/(sz*sz))*S(.006*sz,.0,al)*exp(-max(-al,0.)*(26.+60.*k));c+=mix(hot0,col,S(0.,.6,k))*g*(1.-k*k);}return c;}
// 閃電：從 a 到 b 的折線
float bolt(vec2 p,vec2 a,vec2 b,float seed,float w){vec2 d=b-a;float l=length(d);d/=l;vec2 q=p-a;float y=dot(q,d),x=q.x*d.y-q.y*d.x;float k=clamp(y/l,0.,1.);float e=S(0.,.12,k);x+=((n2(vec2(y*9.,seed))-.5)*.16+(n2(vec2(y*31.,seed+3.))-.5)*.055+(n2(vec2(y*90.,seed+7.))-.5)*.018)*e*mix(1.,.6,k);float on=S(-.01,.0,y)*S(l+.01,l,y);return on*(w/(abs(x)+w*.35)+.10*exp(-abs(x)*16.))*.5;}
`;
const VS='attribute vec2 a;void main(){gl_Position=vec4(a,0,1);}';
const mk=(fs,n)=>{const pr=gl.createProgram();[[gl.VERTEX_SHADER,VS],[gl.FRAGMENT_SHADER,fs]].forEach(s=>{const o=gl.createShader(s[0]);gl.shaderSource(o,s[1]);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(id+n+' '+gl.getShaderInfoLog(o));gl.attachShader(pr,o);});gl.bindAttribLocation(pr,0,'a');gl.linkProgram(pr);if(!gl.getProgramParameter(pr,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(pr));const c={};return {pr,u:k=>k in c?c[k]:c[k]=gl.getUniformLocation(pr,k)}};
gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
const P1=mk(HEAD+window.SCENES[id]+`void main(){vec3 c=scene(gl_FragCoord.xy/R);gl_FragColor=vec4(clamp(c,0.,24.),1.);}`,'scene');
const PD=mk(`precision highp float;uniform sampler2D A;uniform vec2 R,I;uniform float K;void main(){vec2 u=gl_FragCoord.xy/R;vec3 c=vec3(0.);for(int i=0;i<4;i++)for(int j=0;j<4;j++){vec3 s=texture2D(A,u+(vec2(float(i),float(j))-1.5)*I).rgb;if(K>.5){float l=max(s.r,max(s.g,s.b));s=min(s,vec3(9.))*smoothstep(.55,1.9,l);}c+=s;}gl_FragColor=vec4(c/16.,1.);}`,'down');
const P2=mk(HEAD+`uniform sampler2D A,B1,B2,B3,B4,B5;uniform vec4 LK;
vec3 tent(sampler2D t,vec2 u,vec2 p){vec3 c=vec3(0.);for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++)c+=texture2D(t,u+vec2(float(i),float(j))*p).rgb*(i==0?2.:1.)*(j==0?2.:1.);return c/16.;}
void main(){vec2 u0=gl_FragCoord.xy/R,u=u0;const vec2 E=vec2(.812,.515);float sh=SN>0.?exp(-SN*2.6):0.;float pre=GA;
 u=(u-E)*(1.-.055*sh+.022*pre-.012)+E;u+=vec2(sin(T*61.)+.6*sin(T*97.+1.),sin(T*73.+2.)+.6*sin(T*89.))*.0052*sh*vec2(1.,.75)+vec2(sin(T*83.),sin(T*71.))*.0009*pre;
 vec2 d=(u0-E)*vec2(1.,1.35);float r=length(d)+1e-4;float w=0.;if(SN>0.){float wr=SN*(1.35-.25*SN);w=exp(-pow((r-wr)/(.035+.05*SN),2.))*exp(-SN*1.7);}
 u-=d/r*vec2(1.,.74)*w*.042;vec2 ca=(u0-.5)*(.0016+.010*sh)+d/r*w*.007;
 vec3 c=vec3(texture2D(A,u-ca).r,texture2D(A,u).g,texture2D(A,u+ca).b);
 vec2 px=1./R;vec3 b=tent(B1,u,px*2.)*.22+tent(B2,u,px*4.)*.24+tent(B3,u,px*8.)*.24+tent(B4,u,px*16.)*.18+tent(B5,u,px*32.)*.14;
 vec3 st=vec3(0.);for(int i=-10;i<=10;i++)st+=texture2D(B3,u+vec2(float(i)*.034,0.)).rgb*exp(-abs(float(i))*.26);st/=7.;
 c+=b*LK.rgb*(LK.a+.9*sh)+st*LK.rgb*(.10+.75*sh);
 c+=c*w*.8+LK.rgb*w*.05;c*=1.-.52*pre;c*=1.+.35*sh;
 c=tone(c);float l=dot(c,vec3(.3,.59,.11));c=mix(vec3(l),c,1.10);c=mix(c,c*c*(3.-2.*c),.22);
 c+=(h2(gl_FragCoord.xy+fract(T)*61.)-.5)*.004;gl_FragColor=vec4(c,1.);}`,'post');
const LOOK={forest:[1,.95,.7,.55],onyx:[1,.86,.62,.62],city:[1,.9,1.05,.62],snow:[.8,.95,1.1,.42],dawn:[1.1,.75,.5,.60],sea:[.75,1.05,1.05,.60],rain:[1,.95,.95,.42],mint:[1.05,.9,.62,.45]}[id];
const SS=window.SS||1,tx=(w,h)=>{const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA16F,w,h,0,gl.RGBA,gl.HALF_FLOAT,null);for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,k,v);const f=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);return {t,f,w,h}};
const W=cv.width,H=cv.height,A=tx(Math.round(W*SS),Math.round(H*SS)),B=[2,4,8,16,32].map(k=>tx(Math.ceil(W/k),Math.ceil(H/k)));
const go=(P,to,o)=>{gl.bindFramebuffer(gl.FRAMEBUFFER,to?to.f:null);const w=to?to.w:W,h=to?to.h:H;gl.viewport(0,0,w,h);gl.useProgram(P.pr);gl.uniform2f(P.u('R'),w,h);if(o)for(const k of ['T','HX','DAY','BURST','PUSH','SN','GA'])gl.uniform1f(P.u(k),o[k]);};
return o=>{go(P1,A,o);gl.drawArrays(gl.TRIANGLES,0,3);let s=A;B.forEach((b,i)=>{go(PD,b);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,s.t);gl.uniform1i(PD.u('A'),0);gl.uniform2f(PD.u('I'),.5/b.w,.5/b.h);gl.uniform1f(PD.u('K'),i?0:1);gl.drawArrays(gl.TRIANGLES,0,3);s=b;});
go(P2,null,o);[A,...B].forEach((b,i)=>{gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,b.t);gl.uniform1i(P2.u(i?'B'+i:'A'),i);});gl.uniform4f(P2.u('LK'),...LOOK);gl.drawArrays(gl.TRIANGLES,0,3);gl.finish();};};
