/* Páginas públicas: fondo de tinta líquida (WebGL) que reacciona al cursor, al clic y al scroll,
   y la línea que «gotea» como indicador de scroll.
   Sin dependencias. Con prefers-reduced-motion se pinta un único fotograma quieto.
   Sin WebGL se queda el fondo de respaldo hecho con CSS (.tl-tinta-respaldo). */
(function () {
  "use strict";

  var quieto = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var raiz = document.documentElement;

  /* --- Indicador de scroll ------------------------------------------------------------- */
  var goteo = document.querySelector(".tl-goteo");
  var scrollPendiente = false;
  function progreso() {
    var alto = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    return Math.min(1, Math.max(0, window.scrollY / alto));
  }
  function pintarGoteo() {
    scrollPendiente = false;
    if (goteo) goteo.style.setProperty("--progreso", progreso().toFixed(4));
  }
  window.addEventListener("scroll", function () {
    if (!scrollPendiente) { scrollPendiente = true; window.requestAnimationFrame(pintarGoteo); }
  }, { passive: true });
  window.addEventListener("resize", pintarGoteo, { passive: true });
  pintarGoteo();

  /* --- Tinta viva ---------------------------------------------------------------------- */
  var lienzo = document.querySelector("[data-tinta]");
  if (!lienzo) return;
  var gl = null;
  try {
    var opciones = { antialias: false, alpha: false, depth: false, stencil: false, premultipliedAlpha: false, preserveDrawingBuffer: false, powerPreference: "low-power" };
    gl = lienzo.getContext("webgl", opciones) || lienzo.getContext("experimental-webgl", opciones);
  } catch (e) { gl = null; }
  if (!gl) return;

  var VERTICES = "attribute vec2 p;void main(){gl_Position=vec4(p,0.0,1.0);}";
  var FRAGMENTOS = [
    "precision mediump float;",
    "uniform vec2 u_res;uniform float u_t;uniform vec2 u_raton;uniform float u_energia;",
    "uniform float u_scroll;uniform vec3 u_pulso;",
    "vec2 h(vec2 p){p=vec2(dot(p,vec2(127.1,311.7)),dot(p,vec2(269.5,183.3)));return -1.0+2.0*fract(sin(p)*43758.5453);}",
    "float ruido(vec2 p){vec2 i=floor(p),f=fract(p);vec2 u=f*f*(3.0-2.0*f);",
    " return mix(mix(dot(h(i),f),dot(h(i+vec2(1.0,0.0)),f-vec2(1.0,0.0)),u.x),",
    "            mix(dot(h(i+vec2(0.0,1.0)),f-vec2(0.0,1.0)),dot(h(i+vec2(1.0,1.0)),f-vec2(1.0,1.0)),u.x),u.y);}",
    "float fbm(vec2 p){float v=0.0,a=0.5;mat2 m=mat2(1.6,1.2,-1.2,1.6);",
    " for(int i=0;i<5;i++){v+=a*ruido(p);p=m*p;a*=0.5;}return v;}",
    "vec2 aEspacio(vec2 px){vec2 q=(px-0.5*u_res)/u_res.y;q.y+=u_scroll;return q;}",
    "void main(){",
    " vec2 p=aEspacio(gl_FragCoord.xy);",
    " float t=u_t*0.04;",
    /* el cursor arremolina la tinta a su alrededor */
    " vec2 m=aEspacio(vec2(u_raton.x,1.0-u_raton.y)*u_res);",
    " vec2 d=p-m;float cerca=exp(-dot(d,d)*7.0);",
    " p+=cerca*(0.12+0.35*u_energia)*vec2(-d.y,d.x);",
    /* el clic lanza una onda que se apaga */
    " float edad=u_t-u_pulso.z;",
    " if(edad>0.0&&edad<4.0){vec2 c=aEspacio(vec2(u_pulso.x,1.0-u_pulso.y)*u_res);vec2 dc=p-c;float r=length(dc);",
    "  p+=dc/(r+0.001)*sin(r*26.0-edad*8.0)*exp(-edad*1.4)*exp(-r*2.6)*0.05;}",
    /* deformación del espacio: tinta en agua */
    " vec2 q=vec2(fbm(p*1.3+vec2(0.0,t)),fbm(p*1.3+vec2(5.2,1.3)-t));",
    " vec2 r2=vec2(fbm(p*1.3+2.0*q+vec2(1.7,9.2)+t*1.2),fbm(p*1.3+2.0*q+vec2(8.3,2.8)-t*0.8));",
    " float f=fbm(p*1.3+2.2*r2);",
    " float tinta=smoothstep(0.02,0.20,f+0.12*length(q));",
    " float veta=(1.0-smoothstep(0.0,0.025,abs(f-0.03)))*0.28;",
    " vec3 papel=vec3(0.906,0.906,0.894);vec3 negro=vec3(0.047,0.047,0.055);vec3 grafito=vec3(0.11,0.11,0.125);",
    " vec3 c=mix(papel,mix(grafito,negro,smoothstep(0.12,0.4,f)),tinta);",
    " c=mix(c,grafito,veta*(1.0-tinta));",
    " float grano=fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453);",
    " c+=(grano-0.5)*0.022;",
    " gl_FragColor=vec4(c,1.0);",
    "}"
  ].join("\n");

  function sombreador(tipo, fuente) {
    var s = gl.createShader(tipo);
    gl.shaderSource(s, fuente);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) { gl.deleteShader(s); return null; }
    return s;
  }
  var vs = sombreador(gl.VERTEX_SHADER, VERTICES);
  var fs = sombreador(gl.FRAGMENT_SHADER, FRAGMENTOS);
  if (!vs || !fs) return;
  var programa = gl.createProgram();
  gl.attachShader(programa, vs);
  gl.attachShader(programa, fs);
  gl.linkProgram(programa);
  if (!gl.getProgramParameter(programa, gl.LINK_STATUS)) return;
  gl.useProgram(programa);

  var buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  var atributo = gl.getAttribLocation(programa, "p");
  gl.enableVertexAttribArray(atributo);
  gl.vertexAttribPointer(atributo, 2, gl.FLOAT, false, 0, 0);

  var u = {};
  ["u_res", "u_t", "u_raton", "u_energia", "u_scroll", "u_pulso"].forEach(function (n) { u[n] = gl.getUniformLocation(programa, n); });

  // La tinta es difusa: se pinta a media resolución (o menos en pantallas grandes) para ir ligera.
  var escala = 0.5;
  function medir() {
    var ancho = window.innerWidth, alto = window.innerHeight;
    var e = Math.min(escala * (window.devicePixelRatio || 1), escala * 1.5);
    if (ancho * alto > 2200000) e *= 0.75;
    lienzo.width = Math.max(1, Math.round(ancho * e));
    lienzo.height = Math.max(1, Math.round(alto * e));
    gl.viewport(0, 0, lienzo.width, lienzo.height);
  }
  medir();

  var inicio = performance.now();
  var semilla = Math.random() * 40;
  var raton = { x: 0.62, y: 0.38 }, objetivo = { x: 0.62, y: 0.38 };
  var energia = 0, scrollSuave = 0;
  var pulso = { x: 0.5, y: 0.5, t: -10 };

  function segundos() { return semilla + (performance.now() - inicio) / 1000; }

  function pintar() {
    var t = quieto ? semilla : segundos();
    raton.x += (objetivo.x - raton.x) * 0.06;
    raton.y += (objetivo.y - raton.y) * 0.06;
    energia *= 0.94;
    var scrollObjetivo = window.scrollY / Math.max(1, window.innerHeight) * 0.35;
    scrollSuave += (scrollObjetivo - scrollSuave) * (quieto ? 1 : 0.08);
    gl.uniform2f(u.u_res, lienzo.width, lienzo.height);
    gl.uniform1f(u.u_t, t);
    gl.uniform2f(u.u_raton, raton.x, raton.y);
    gl.uniform1f(u.u_energia, Math.min(1, energia));
    gl.uniform1f(u.u_scroll, scrollSuave);
    gl.uniform3f(u.u_pulso, pulso.x, pulso.y, pulso.t);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  raiz.classList.add("tl-con-tinta");

  if (quieto) {
    pintar();
    window.addEventListener("resize", function () { medir(); pintar(); }, { passive: true });
    return;
  }

  window.addEventListener("pointermove", function (e) {
    var nx = e.clientX / window.innerWidth, ny = e.clientY / window.innerHeight;
    energia = Math.min(1.2, energia + Math.hypot(nx - objetivo.x, ny - objetivo.y) * 4);
    objetivo.x = nx; objetivo.y = ny;
  }, { passive: true });
  window.addEventListener("pointerdown", function (e) {
    pulso.x = e.clientX / window.innerWidth;
    pulso.y = e.clientY / window.innerHeight;
    pulso.t = segundos();
  }, { passive: true });
  window.addEventListener("resize", medir, { passive: true });

  // ~30 fotogramas por segundo y en pausa con la pestaña oculta.
  var ultimo = 0, activo = true;
  function bucle(ahora) {
    if (!activo) return;
    window.requestAnimationFrame(bucle);
    if (ahora - ultimo < 32) return;
    ultimo = ahora;
    pintar();
  }
  document.addEventListener("visibilitychange", function () {
    activo = !document.hidden;
    if (activo) window.requestAnimationFrame(bucle);
  });
  lienzo.addEventListener("webglcontextlost", function (e) { e.preventDefault(); activo = false; raiz.classList.remove("tl-con-tinta"); });
  window.requestAnimationFrame(bucle);
})();
