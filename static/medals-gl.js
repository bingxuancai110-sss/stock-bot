/* 勳章的立體畫法：每枚勳章一張凹凸貼圖，光影即時算，所以轉動時反光會跟著跑。
   靜態小圖 (static/medals/*.webp) 也是用這支程式畫出來的 (scripts/medals_art/build.js)。 */
(function () {
  'use strict';
  // 貼圖分六格 (2 欄 x 3 列)：法線 x、法線 y、陰影、琺瑯一、琺瑯二、外形。
  var VS = 'attribute vec2 a;uniform mat3 R;uniform float z,s,asp;varying vec2 p;varying vec3 w;' +
    'void main(){p=a;vec3 q=R*vec3(a,z);w=q;float k=(4.2-q.z)/4.2;gl_Position=vec4(q.x*s/asp,q.y*s,-q.z*.2*k,k);}';
  var FS = ['precision highp float;varying vec2 p;varying vec3 w;uniform sampler2D t,b;uniform mat3 R;',
    'uniform vec3 metal,c1,c2;uniform float side,iris,rough,stone,flash,back,fade;',
    'float cell(vec2 q,float i,float j){q=clamp(q,.003,.997);return texture2D(t,vec2((i+q.x)/2.,(2.-j+q.y)/3.)).r;}',
    'float box(vec2 q,vec2 c,vec2 h,float f){vec2 d=abs(q-c)-h;return (1.-smoothstep(-f,f,d.x))*(1.-smoothstep(-f,f,d.y));}',
    // 攝影棚：左上一塊大柔光、右邊一條細長燈、下面暖色反光、中間一道暗線讓金屬有對比。
    'vec3 env(vec3 d,float r){vec3 c=mix(vec3(.05,.055,.075),vec3(.62,.67,.76),smoothstep(-.75,.95,d.y));',
    'float f=.06+r;vec2 q=d.xy;',
    'c+=vec3(2.5,2.45,2.35)*box(q,vec2(-.42,.55),vec2(.30,.20),f);',
    'c+=vec3(1.5,1.6,1.8)*box(q,vec2(.66,.12),vec2(.07,.50),f);',
    'c+=vec3(1.05,.78,.52)*box(q,vec2(-.05,-.74),vec2(.55,.10),f*1.6);',
    'c*=1.-.62*box(q,vec2(.05,.06),vec2(1.,.055),f*1.2);return c;}',
    'vec3 film(float x){return .5+.5*cos(6.2832*(x+vec3(0.,.33,.67)));}',
    'void main(){vec2 q=p*.5+.5;float al=cell(q,1.,2.);if(al<.02)discard;',
    'vec3 n,v=normalize(vec3(-w.xy*.24,1.));',
    'if(side>.5){vec2 g=vec2(cell(q+vec2(.012,0.),1.,2.)-cell(q-vec2(.012,0.),1.,2.),cell(q+vec2(0.,.012),1.,2.)-cell(q-vec2(0.,.012),1.,2.));',
    'n=normalize(R*vec3(normalize(-g+p*.02),0.));float gr=.82+.18*sin(atan(p.y,p.x)*220.);',
    'vec3 e=stone>.5?vec3(.40,.42,.45)*(.62+.5*n.y):pow(metal*env(reflect(-v,n),.12)*gr*.85,vec3(.4545));gl_FragColor=vec4(e*fade,fade)*smoothstep(.35,.65,al);return;}',
    'vec3 m;float ao,e1,e2;',
    'if(back>.5){vec2 u=vec2(1./512.,0.);vec2 k=vec2(1.-q.x,q.y);',
    'float hx=texture2D(b,k+u.xy).r-texture2D(b,k-u.xy).r,hy=texture2D(b,k+u.yx).r-texture2D(b,k-u.yx).r;',
    'm=normalize(vec3(hx*1.7,-hy*1.7,1.));ao=clamp(texture2D(b,k).r*1.9-.12,0.,1.);e1=e2=0.;m.z=-m.z;',
    'float br=sin(length(p)*110.)*.012;m.xy+=p*(.10+br);}',
    'else{m=vec3(cell(q,0.,0.),cell(q,1.,0.),0.)*2.-1.;m.z=sqrt(max(.04,1.-dot(m.xy,m.xy)));ao=cell(q,0.,1.);e1=cell(q,1.,1.);e2=cell(q,0.,2.);m.xy+=p*.16;}',
    'n=normalize(R*m);vec3 r=reflect(-v,n);',
    'if(stone>.5){float l=.50+.42*dot(n,normalize(vec3(-.45,.75,.62)));vec3 c=vec3(.80,.835,.875)*l*(.42+.62*ao)+.05*env(r,.6);',
    'gl_FragColor=vec4(pow(c,vec3(.72))*al*fade,al*fade);return;}',
    'float fr=pow(1.-max(dot(n,v),0.),4.);',
    'vec3 tint=metal;if(iris>.01){tint=mix(metal,(.35+.95*film(dot(n,v)*1.5+p.x*.34-p.y*.42+r.x*.22))*vec3(1.,.96,1.05),iris);}',
    'vec3 c=mix(tint,vec3(1.),fr*.6)*env(r,rough)*(.24+1.02*ao);',
    // 琺瑯：底下是刻紋金屬，上面蓋一層透明有色玻璃。
    'vec3 cn=normalize(R*vec3(p*.42,1.));float under=dot(env(r,.22),vec3(.36));',
    'float coat=.05+.5*pow(1.-max(dot(cn,v),0.),3.);vec3 gl=env(reflect(-v,cn),.05);',
    'vec3 g1=c1*(.16+1.10*under)*(.45+.62*ao)+gl*coat,g2=c2*(.24+1.10*under)*(.5+.55*ao)+gl*coat;',
    'c=mix(c,g1,e1);c=mix(c,g2,e2);c+=vec3(1.,.95,.86)*flash*(.35+.65*env(r,.2));',
    'c=c*(1.+c*.2)/(1.+c*.56)*1.28;gl_FragColor=vec4(pow(clamp(c,0.,1.),vec3(.4545))*al*fade,al*fade);}'].join('\n');

  var METALS = {
    gold: [1, .60, .15], silver: [.88, .91, .97], rose: [1, .47, .31], iris: [.92, .90, .98]
  };
  function rgb(hex) {
    return [1, 3, 5].map(function (i) { return Math.pow(parseInt(hex.substr(i, 2), 16) / 255, 2.2); });
  }

  function create(canvas) {
    var gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: true, antialias: true, preserveDrawingBuffer: !!canvas.dataset.keep });
    if (!gl) return null;
    var pr = gl.createProgram();
    [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, FS]].forEach(function (s) {
      var o = gl.createShader(s[0]); gl.shaderSource(o, s[1]); gl.compileShader(o);
      if (!gl.getShaderParameter(o, gl.COMPILE_STATUS) && !gl.isContextLost()) console.warn(gl.getShaderInfoLog(o));
      gl.attachShader(pr, o);
    });
    gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) return null;
    gl.useProgram(pr);
    var u = {}, names = ['t', 'b', 'R', 'z', 's', 'asp', 'metal', 'c1', 'c2', 'side', 'iris', 'rough', 'stone', 'flash', 'back', 'fade'];
    names.forEach(function (k) { u[k] = gl.getUniformLocation(pr, k); });
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.bindAttribLocation(pr, 0, 'a'); gl.vertexAttribPointer(gl.getAttribLocation(pr, 'a'), 2, gl.FLOAT, false, 0, 0);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.uniform1i(u.t, 0); gl.uniform1i(u.b, 1);

    function texture(unit, image) {
      gl.activeTexture(gl.TEXTURE0 + unit);
      var old = gl.getParameter(gl.TEXTURE_BINDING_2D);
      if (old) gl.deleteTexture(old);
      gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
      [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.LINEAR); });
      [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); });
    }

    return {
      set: function (image, look, back) {
        texture(0, image);
        if (back) texture(1, back);
        gl.uniform3fv(u.metal, METALS[look.metal]);
        gl.uniform3fv(u.c1, rgb(look.c1)); gl.uniform3fv(u.c2, rgb(look.c2));
        gl.uniform1f(u.iris, look.metal === 'iris' ? .8 : 0);
        gl.uniform1f(u.rough, look.metal === 'silver' ? .05 : .08);
      },
      /* o: {x, y} 轉角 (弧度)、scale、stone、flash、fade */
      draw: function (o) {
        var w = canvas.width, h = canvas.height;
        gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
        var ca = Math.cos(o.y || 0), sa = Math.sin(o.y || 0), cb = Math.cos(o.x || 0), sb = Math.sin(o.x || 0);
        gl.uniformMatrix3fv(u.R, false, [ca, sb * sa, -cb * sa, 0, cb, sb, sa, -sb * ca, cb * ca]);
        gl.uniform1f(u.s, (o.scale || 1) * (o.fit || .9)); gl.uniform1f(u.asp, w / h);
        gl.uniform1f(u.stone, o.stone ? 1 : 0); gl.uniform1f(u.flash, o.flash || 0); gl.uniform1f(u.fade, o.fade == null ? 1 : o.fade);
        var front = ca * cb > 0, n = 14, thick = .075;
        gl.uniform1f(u.back, 0);
        // 正對鏡頭時看不到側邊，不用畫。
        if (Math.abs(sa) + Math.abs(sb) > .02) {
          gl.uniform1f(u.side, 1);
          for (var i = 0; i < n; i++) {
            gl.uniform1f(u.z, (front ? 1 : -1) * (-thick + 2 * thick * i / n));
            gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
          }
        }
        gl.uniform1f(u.side, 0); gl.uniform1f(u.back, front ? 0 : 1); gl.uniform1f(u.z, front ? thick : -thick);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      },
      lost: function () { return gl.isContextLost(); },
      free: function () { var x = gl.getExtension('WEBGL_lose_context'); if (x) x.loseContext(); }
    };
  }
  window.StockBotMedalGL = { create: create };
})();
