/**
 * Mặt bàn sống của Analyst, 1 shader WebGL phủ cả phòng (Khuê 2026-12-24: "hoà quyện"):
 *   tối  = bàn gỗ cháy: vòng ấn nung giữa bàn (bắt lửa dần theo số thẻ ✓), vết nứt còn than hồng, lửa liếm lên từ mép dưới,
 *          tàn bay, chuột = ngọn đuốc, ✗ = gỗ quanh thẻ cháy sém
 *   sáng = mặt nước: nắng lọc xuống đáy, cánh hoa trôi, chuột và thẻ chạm vào thì gợn sóng
 * Mỗi theme 1 shader, biên dịch ngầm (Edge trên S16 mất ~0.9s, làm thẳng thì trang đứng hình), xong thì canvas hiện dần.
 * Phần tối chỉ CỘNG ánh sáng lên nền CSS (đèn + vân gỗ) nên tắt WebGL thì bàn vẫn đủ hình.
 * Nhẹ máy: ~60fps, tối đa 1,4 triệu điểm, máy đuối thì tự giảm độ nét (`tune`), đang mở tờ giấy hoặc đang đổi theme thì đứng yên.
 * Mọi số vặn được đọc từ biến CSS (khối đầu .root, desk.module.css); `--heat` do CSS đổi theo trạng thái ticket.
 * File .js thường, không import / export: app `import "./scene-gl.js"`, còn design/labs/desk-lab.html nạp bằng <script> từ ổ đĩa.
 */
(() => {
  const RIPPLES = 10; // vòng sóng / vòng than cùng lúc
  const BURNS = 4; // chỗ cháy sém cùng lúc (1 kế hoạch tối đa 4 thẻ)
  const MARK_PX = 1024; // cỡ texture vòng ấn (luỹ thừa của 2: có mipmap, đọc mức mờ làm quầng sáng)
  const SWAP_MS = 1400; // đổi theme (wave.ts): cảnh đứng yên trong lúc sóng / lửa quét qua
  const SLOW_MS = 23; // khung trung bình lâu hơn mức này → giảm độ nét 1 nấc
  const FRAME_MS = 14; // màn 120Hz thì vẽ cách khung, ~60fps
  const TRAIL_PX = 70; // chuột đi chừng này thì mặt nước gợn 1 vòng nhỏ
  /** Biến CSS → uniform. */
  const KNOBS = { uCrack: "--crack", uFlame: "--flame", uEmber: "--ember", uTorch: "--torch", uSun: "--sun", uPetal: "--petals", uWave: "--wave", uFlow: "--flow", uMarkK: "--mark", uMarkSize: "--mark-size", uFlameRest: "--flame-rest", uRest: "--heat-rest", uPool: "--torch-pool", uScorch: "--scorch", uSat: "--fire-sat" };

  const VERT = "attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}";
  const HEAD = `
precision highp float;
uniform vec2 uRes; uniform float uScale, uTime, uHeat;
uniform vec3 uMouse;
uniform vec4 uRipple[${RIPPLES}]; // x, y, tuổi (giây, < 0 = trống), lực
uniform vec4 uBurn[${BURNS}];     // x, y, tuổi, còn lại (0..1)
uniform float uCrack, uFlame, uEmber, uTorch, uSun, uPetal, uWave, uFlow, uMarkK, uMarkSize, uFlameRest, uRest, uPool, uScorch, uSat;
uniform sampler2D uMark; uniform float uMarkOn, uLit; // vòng ấn; phần vòng đã bắt lửa 0..1
const float TAU = 6.2831853;

float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
vec2 hash2(vec2 p) { float n = hash(p); return vec2(n, hash(p + n + 17.17)); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) { float s = 0., a = .5; for (int i = 0; i < 4; i++) { s += a * noise(p); p = p * 2.03 + 11.7; a *= .5; } return s; }
`;
  const MAIN = `
void main() { gl_FragColor = table(vec2(gl_FragCoord.x, uRes.y * uScale - gl_FragCoord.y) / uScale); }`;

  const NIGHT = `
/** Khoảng cách tới mép ô Voronoi gần nhất = khoảng cách tới vết nứt. */
float seam(vec2 p) {
  vec2 i = floor(p), f = fract(p), mr = vec2(0.); float md = 8.;
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { vec2 g = vec2(x, y), r = g + .12 + .76 * hash2(i + g) - f; float d = dot(r, r); if (d < md) { md = d; mr = r; } }
  md = 8.;
  for (int y = -2; y <= 2; y++) for (int x = -2; x <= 2; x++) { vec2 g = vec2(x, y), r = g + .12 + .76 * hash2(i + g) - f; vec2 k = r - mr; if (dot(k, k) > .0001) md = min(md, dot(.5 * (mr + r), normalize(k))); }
  return md;
}

/** Nhiệt → màu than: đen, đỏ máu, đỏ lửa, cam, vàng. */
vec3 burn(float t) {
  vec3 c = mix(vec3(0.), vec3(.40, .012, .008), smoothstep(0., .28, t));
  c = mix(c, vec3(.80, .10, .03), smoothstep(.25, .55, t));
  c = mix(c, vec3(1., .43, .10), smoothstep(.55, .85, t));
  return mix(c, vec3(1., .83, .48), smoothstep(.85, 1.15, t));
}

/** Lưỡi lửa: mỗi ô rộng cell px có 1 lưỡi, phình ở gốc, nhọn và lượn ở ngọn. Trả về độ sâu vào trong lưỡi lửa và trong ruột sáng của nó (> 0 = trong). */
vec2 tongue(float x, float y, float cell, float top, float seed) {
  float t = uTime * uFlow, k = y / top;
  x = x / cell + seed * 1.7 + .30 * k * sin(k * 3.4 - t * 2.3 + seed + 1.7 * noise(vec2(x / cell * .6, seed))) + .10 * k * sin(k * 9. - t * 5.1 + seed * 3.);
  vec2 best = vec2(-1.);
  for (int i = -1; i <= 1; i++) {
    float id = floor(x) + float(i), r = hash(vec2(id, seed));
    float tall = (.48 + .52 * r) * (.78 + .44 * noise(vec2(id * 3.7 + seed, t * 1.25)));
    float v = clamp(k / tall, 0., 1.);
    float wide = (.62 + .16 * r) * pow(1. - v, .85) * (1. + .5 * v);
    float d = abs(x - id - .5);
    best = max(best, vec2(wide - d, (.40 + .1 * r) * pow(max(0., 1. - v * 1.75), .7) * (1. + v) - d));
  }
  return best;
}

vec4 table(vec2 p) {
  vec2 uv = p / 100.;
  vec2 c = (p - .5 * uRes) / (.5 * uRes);
  // Chỗ nào có than: 2 bên và phía dưới; giữa bàn để yên cho thẻ.
  float zone = smoothstep(.55, 1.25, length(c * vec2(.95, .8)) + .28 * c.y) * smoothstep(.3, .62, noise(uv * .5 + 3.1));
  float heat = zone * (.2 + .8 * uHeat);
  float torch = uTorch * uMouse.z * exp(-dot(p - uMouse.xy, p - uMouse.xy) / 26000.);
  heat += .62 * torch;
  for (int i = 0; i < ${RIPPLES}; i++) {
    vec4 r = uRipple[i]; if (r.z < 0.) continue;
    float d = length((p - r.xy) * vec2(1., 1.15)) - 90. - r.z * 460.;
    heat += r.w * exp(-d * d / 3600.) * exp(-r.z * 2.1);
  }

  // Gỗ quanh thẻ bị ✗ cháy sém: đường lửa ăn ra từ mép thẻ rồi nguội, bên trong vết nứt rực lên.
  float singe = 0., rim = 0.;
  for (int i = 0; i < ${BURNS}; i++) {
    vec4 b = uBurn[i]; b.w *= uScorch; if (b.z < 0. || b.w <= 0.) continue;
    vec2 e = abs(p - b.xy - vec2(0., 10.)) - vec2(96., 138.);
    float box = length(max(e, 0.)) + min(max(e.x, e.y), 0.) - 14.;
    if (box > 150.) continue;
    float fresh = exp(-b.z * .8);
    float s = -50. + 118. * (1. - exp(-b.z * 1.2)) - box + 92. * (fbm(p / 44. + b.xy) - .47);
    float inside = smoothstep(0., 10., s) * b.w;
    singe = max(singe, inside);
    rim = max(rim, exp(-s * s / (5. + 50. * fresh)) * (.60 + .55 * fresh) * (.7 + .5 * noise(p / 9. + uTime * 1.6)) * b.w);
    heat += inside * (.16 + .5 * fresh);
  }

  vec3 col = vec3(0.);
  // Đuốc hắt sáng xuống vân gỗ, hơi chập chờn; chuột đứng yên thì chỉ mờ bớt, không tắt hẳn.
  if (uPool > 0.) {
    vec2 e = p - uMouse.xy;
    col += uPool * (.4 + .6 * uMouse.z) * vec3(.42, .115, .035) * exp(-dot(e, e) / 60000.) * (.3 + 1.1 * fbm(vec2(p.x * .004, p.y * .3))) * (.86 + .14 * noise(vec2(uTime * 5., 3.)));
  }
  if (heat > .02) {
    vec2 q = uv * vec2(.72, 1.25);
    q += .34 * vec2(noise(uv * 1.3), noise(uv * 1.3 + 7.)) + .07 * vec2(noise(uv * 6.), noise(uv * 6. + 3.));
    float d = seam(q);
    float breath = .5 + .75 * fbm(uv * 1.1 + vec2(uTime * .10, -uTime * .16) * uFlow);
    float t = heat * breath * uCrack;
    float w = .014 + .05 * t;
    col += burn(1.25 * t) * smoothstep(w, w * .35, d);                 // lòng vết nứt
    col += vec3(.62, .05, .015) * t * exp(-d * 11.) * .55;             // ánh hắt lên mép gỗ
  }

  float a = .86 * singe;
  col = col * (1. - .35 * singe) + burn(rim) * smoothstep(.12, .4, rim);

  // Vòng ấn nung giữa bàn: nét khắc còn than âm ỉ; mỗi thẻ ✓ thì lửa ăn thêm 1 đoạn, từ đỉnh lan xuống đều 2 bên.
  // Nhánh if dựa vào chính số đọc từ texture: dựa vào bán kính thì trình biên dịch dời lệnh đọc vào trong nhánh, mép nhánh
  // lấy sai mức mờ và hiện ra 1 đường tròn đứt nét. Chỗ trống thì khỏi tính, nhẹ hơn.
  vec2 m = (p - uRes * vec2(.5, .49)) / (uRes.y * uMarkSize);
  float inside = uMarkOn * uMarkK * smoothstep(.25, .24, dot(m, m));
  float ink = texture2D(uMark, m + .5).a * step(.001, inside), halo = texture2D(uMark, m + .5, 4.6).a * min(inside, 1.);
  if (ink + halo > .004) {
    float turn = abs(atan(m.x, -m.y)) / TAU * 2. - uLit * 1.1 + .05 + .05 * (noise(m * 22.) - .5);
    float lit = smoothstep(.03, -.03, turn), front = exp(-turn * turn / .0012) * step(.01, uLit) * step(uLit, .97);
    float glow = .24 + .10 * fbm(m * 5. + vec2(0., uTime * .10 * uFlow)) + .46 * lit + .5 * front + .4 * min(torch, 1.2);
    glow *= uMarkK * (.45 + .55 * smoothstep(0., .25, uHeat));
    float ash = .55 + .95 * fbm(p / 34. + 7.) * (.8 + .4 * sin(uTime * 1.3 + 9. * noise(p / 60.)));
    col = mix(col, burn(glow * ash * 1.15), ink) + vec3(.60, .075, .02) * halo * glow * glow * .55 * (1. - ink);
    a = max(a, ink * .75);
  }

  // Lửa ở mép dưới: 3 lớp lưỡi lửa nhọn, màu tách bạch như tranh khắc gỗ; cao thấp theo --heat.
  float rest = max(uRest, .01), y = uRes.y - p.y;
  float h = uFlame * (uHeat > rest ? mix(uFlameRest, 1.2, (uHeat - rest) / max(1. - rest, .01)) : uFlameRest * mix(.2326, 1., uHeat / rest)); // thường → bùng khi đủ ✓, tàn khi mọi thẻ ✗
  if (y < h * 1.5) {
    vec2 f = max(tongue(p.x, y, 96., h * 1.25, 1.), max(tongue(p.x, y, 60., h * .84, 5.), tongue(p.x, y, 37., h * .46, 9.)));
    float e = .015;
    vec3 fire = mix(vec3(.16, .006, .008), vec3(.40, .018, .016), smoothstep(.09, .09 + e, f.x));
    fire = mix(fire, vec3(.70, .075, .025), smoothstep(0., e, f.y));
    fire = mix(fire, vec3(.88, .29, .075), smoothstep(.21, .21 + e, f.y));
    float on = smoothstep(0., e, f.x);
    col = mix(col, fire * (.6 + .4 * uHeat), on);
    a = max(a, on);
  }

  // Tàn lửa bay lên, càng cao càng thưa và nguội.
  for (int i = 0; i < 3; i++) {
    float k = float(i), size = 150. - 34. * k;
    vec2 g = p / size + vec2(.22 * sin(uTime * .7 + p.y / 130. + k * 2.), uTime * (.22 + .1 * k) * uFlow + k * 5.3);
    vec2 id = floor(g), r = hash2(id + k * 31.);
    float up = clamp(y / uRes.y, 0., 1.);
    if (r.x > uEmber * (.12 + .5 * uHeat) * (1.15 - up)) continue;
    float d = length((fract(g) - .2 - .6 * hash2(id + 9.)) * size);
    float glow = .55 + .45 * sin(uTime * (3. + 5. * r.y) + r.y * 40.);
    col += burn(1.1 - .75 * up) * glow * (smoothstep(1.9, .7, d) + .16 * exp(-d * d / 40.));
  }
  return vec4(mix(vec3(dot(col, vec3(.30, .59, .11))), col, uSat), a);
}`;

  const DAY = `
/** Lưới sáng dưới đáy nước. */
float caustic(vec2 uv, float t) {
  vec2 p = mod(uv * TAU, TAU) - 250., i = p; float c = 1.;
  for (int n = 0; n < 5; n++) {
    float k = t * (1. - 3.5 / float(n + 1));
    i = p + vec2(cos(k - i.x) + sin(k + i.y), sin(k - i.y) + cos(k + i.x));
    c += 1. / length(vec2(p.x / (sin(i.x + k) / .005), p.y / (cos(i.y + k) / .005)));
  }
  c = 1.17 - pow(c / 5., 1.4);
  return clamp(pow(abs(c), 8.), 0., 1.);
}

vec4 table(vec2 p) {
  vec2 off = vec2(0.); float crest = 0.;
  for (int i = 0; i < ${RIPPLES}; i++) {
    vec4 r = uRipple[i]; if (r.z < 0.) continue;
    vec2 d = p - r.xy; float l = length(d) + .001, x = l - r.z * 190.;
    float w = sin(x / 11.) * exp(-x * x / (900. + 5200. * r.z)) * exp(-r.z * 1.15) * r.w * uWave;
    off += d / l * w * 13.; crest += w;
  }
  vec2 q = p + off;
  vec2 warp = 46. * vec2(noise(q / 190. + uTime * .05), noise(q / 190. + 9. - uTime * .04));
  float deep = fbm(q / 420. + vec2(uTime * .012, 0.));
  vec3 col = mix(vec3(.905, .955, .925), vec3(.66, .835, .80), clamp(p.y / uRes.y * .85 + (deep - .45) * .9, 0., 1.));
  float net = caustic((q + warp) / 640., uTime * .42 * uFlow + 4.) + .55 * caustic((q.yx - warp) / 910., uTime * .3 * uFlow);
  col += vec3(.16, .15, .12) * net * uSun * (.55 + .6 * uHeat);
  col += .16 * crest * vec3(1., 1., .97);
  col *= .93 + .07 * smoothstep(-.4, .5, uHeat - .1);

  // Cánh hoa trôi: bóng trước, cánh sau; sóng tới thì dạt theo.
  for (int i = 0; i < 3; i++) {
    float k = float(i), size = 250. - 40. * k;
    vec2 g = (p + off * 2.2 + vec2(-uTime * (9. + 4. * k), uTime * (4. + 2. * k)) * uFlow + 22. * vec2(sin(uTime * .3 + k), cos(uTime * .23 + k * 2.))) / size + k * 3.7;
    vec2 id = floor(g), r = hash2(id + k * 13.);
    if (r.x > uPetal * (.13 + .30 * uHeat)) continue;
    vec2 v = (fract(g) - .3 - .4 * hash2(id + 5.)) * size;
    float an = r.y * TAU + .35 * sin(uTime * .4 + r.y * 20.), len = 11. + 7. * hash(id + 2.);
    mat2 m = mat2(cos(an), -sin(an), sin(an), cos(an));
    vec2 s = m * (v - vec2(4., 7.)), u = m * v;
    #define PETAL(z) (1. - length(vec2(z.x / (len * .56 * (1. + .45 * z.y / len)), z.y / len)) - .22 * smoothstep(.35, .0, abs(z.x) / (len * .4)) * smoothstep(.62, 1., z.y / len))
    col *= 1. - .16 * smoothstep(-.25, .35, PETAL(s));
    float inside = smoothstep(-.02, .1, PETAL(u));
    vec3 pink = mix(vec3(.90, .46, .60), vec3(1., .88, .90), smoothstep(-1., .9, u.y / len));
    col = mix(col, pink * (1. - .10 * smoothstep(1.2, 0., abs(u.x))), inside);
  }
  return vec4(col, 1.);
}`;

  /** Gắn cảnh vào 1 canvas. Trả về null nếu máy không có WebGL (nền CSS vẫn còn). */
  globalThis.mqScene = (canvas, { still = false } = {}) => {
    const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: "low-power" });
    if (!gl) return null;
    const slow = gl.getExtension("KHR_parallel_shader_compile"); // hỏi được "xong chưa" mà không phải đứng chờ
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    /** 2 cảnh theo --day: chưa biên dịch = undefined, `at` có = vẽ được. */
    const views = [];
    const build = (day) => {
      const prog = gl.createProgram();
      const shaders = [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, HEAD + (day ? DAY : NIGHT) + MAIN]].map(([type, src]) => {
        const sh = gl.createShader(type);
        gl.shaderSource(sh, src);
        gl.compileShader(sh);
        gl.attachShader(prog, sh);
        return sh;
      });
      gl.bindAttribLocation(prog, 0, "a");
      gl.linkProgram(prog);
      views[day] = { prog, shaders, at: null };
    };
    /** Cảnh `day` vẽ được chưa; lần đầu xong thì lấy chỗ các uniform. */
    const ready = (day) => {
      const v = views[day];
      if (!v) return build(day), false;
      if (v.at) return true;
      if (slow && !gl.getProgramParameter(v.prog, slow.COMPLETION_STATUS_KHR)) return false;
      if (!gl.getProgramParameter(v.prog, gl.LINK_STATUS)) {
        if (gl.isContextLost()) return false;
        throw new Error(`desk scene: ${v.shaders.map((sh) => gl.getShaderInfoLog(sh)).join(" ")} ${gl.getProgramInfoLog(v.prog)}`);
      }
      v.at = Object.fromEntries(["uRes", "uScale", "uTime", "uHeat", "uMouse", "uRipple", "uBurn", "uMarkOn", "uLit", ...Object.keys(KNOBS)].map((n) => [n, gl.getUniformLocation(v.prog, n)]));
      return true;
    };

    // Vòng ấn: hình SVG nằm trong biến CSS (motifs.module.css) → vẽ 1 lần ra texture. Chưa xong thì bàn tạm không có vòng.
    let markOn = 0;
    const loadMark = () => {
      const src = css.getPropertyValue("--m-altar").trim().replace(/^url\((["']?)([^]*)\1\)$/, "$2");
      if (!src) return;
      const img = new Image();
      img.onload = () => {
        const c = Object.assign(document.createElement("canvas"), { width: MARK_PX, height: MARK_PX });
        c.getContext("2d").drawImage(img, 0, 0, MARK_PX, MARK_PX);
        gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.ALPHA, gl.ALPHA, gl.UNSIGNED_BYTE, c);
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        markOn = 1;
        if (still) sync();
      };
      img.src = src;
    };

    const css = getComputedStyle(canvas);
    const num = (name, or) => { const v = parseFloat(css.getPropertyValue(name)); return Number.isNaN(v) ? or : v; };
    const ripples = Array.from({ length: RIPPLES }, () => ({ x: 0, y: 0, t0: -1, power: 0 }));
    const burns = Array.from({ length: BURNS }, () => ({ x: 0, y: 0, t0: -1, end: 0, key: null }));
    const mouse = { x: -999, y: -999, z: 0, want: 0, lx: 0, ly: 0 };
    let time = 0; // đồng hồ riêng của cảnh: đứng yên thì nó cũng dừng, chạy tiếp không bị nhảy hình
    const clock = () => time;
    let want = { day: 0, heat: 0.3, hold: false }, knobs = {}, heat = 0.3, lit = 0, part = 0, nextRipple = 0, raf = 0, last = 0, frame = 0;
    let rest = 0; // đứng yên tới lúc này (performance.now)
    let box = { w: 1, h: 1, scale: 1 }, sharp = 1, slowSum = 0, slowN = 0;

    const read = () => {
      want = { day: num("--day", 0) > 0.5 ? 1 : 0, heat: num("--heat", 0.3), hold: num("--hold", 0) > 0 };
      knobs = Object.fromEntries(Object.entries(KNOBS).map(([u, name]) => [u, num(name, 1)]));
    };
    const size = () => {
      const w = canvas.clientWidth, h = canvas.clientHeight;
      const scale = sharp * Math.min(1, Math.sqrt(1.4e6 / Math.max(1, w * h))); // tối đa ~1,4 triệu điểm, màn to thì phóng lên
      canvas.width = Math.max(1, Math.round(w * scale));
      canvas.height = Math.max(1, Math.round(h * scale));
      gl.viewport(0, 0, canvas.width, canvas.height);
      box = { w, h, scale };
    };
    const paint = () => {
      if (!ready(want.day)) {
        canvas.style.opacity = "0"; // nền CSS thế chỗ
        return false;
      }
      const { prog, at } = views[want.day], t = clock();
      gl.useProgram(prog);
      gl.uniform2f(at.uRes, box.w, box.h);
      gl.uniform1f(at.uScale, box.scale);
      gl.uniform1f(at.uTime, t % 3600);
      gl.uniform1f(at.uHeat, heat);
      gl.uniform3f(at.uMouse, mouse.x, mouse.y, mouse.z);
      gl.uniform4fv(at.uRipple, ripples.flatMap((r) => [r.x, r.y, r.t0 < 0 || t - r.t0 > 5 ? -1 : t - r.t0, r.power]));
      gl.uniform1f(at.uMarkOn, markOn);
      gl.uniform1f(at.uLit, lit);
      gl.uniform4fv(at.uBurn, burns.flatMap((b) => [b.x, b.y, b.t0 < 0 ? -1 : t - b.t0, b.end ? Math.max(0, 1 - (t - b.end) / 0.7) : 1]));
      for (const u in knobs) gl.uniform1f(at[u], knobs[u]);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      canvas.style.opacity = "";
      return true;
    };
    /** Máy đuối (pin yếu, màn quá to): cứ 60 khung xem trung bình 1 lần, chậm thì vẽ thưa điểm hơn, tối thiểu nửa độ nét. */
    const tune = (ms) => {
      if (ms > 120 || frame < 120) return; // vừa mở trang hoặc vừa quay lại tab
      slowSum += ms;
      if (++slowN < 60) return;
      if (slowSum / slowN > SLOW_MS && sharp > 0.5) { sharp = Math.max(0.5, sharp * 0.8); size(); }
      slowSum = slowN = 0;
    };
    const loop = (now) => {
      raf = requestAnimationFrame(loop);
      if (now - last < FRAME_MS || gl.isContextLost()) return;
      const dt = Math.min(0.1, (now - last) / 1000);
      if (frame++ % 8 === 0) read();
      if ((want.hold || now < rest) && views[want.day]?.at) { last = now; return; }
      tune(now - last);
      last = now;
      time += dt;
      const goal = want.heat > 0.99 ? 1 : part;
      lit += Math.sign(goal - lit) * Math.min(Math.abs(goal - lit), dt * 0.55);
      heat += (want.heat - heat) * (1 - Math.exp(-dt * 2.2));
      mouse.z += (mouse.want - mouse.z) * (1 - Math.exp(-dt * (mouse.want > mouse.z ? 6 : 0.9)));
      mouse.want *= Math.exp(-dt * 0.8); // đứng yên thì đuốc lụi dần
      if (paint() && !views[1 - want.day]) build(1 - want.day); // làm sẵn cảnh kia để đổi theme là có ngay
    };
    const local = (x, y) => { const r = canvas.getBoundingClientRect(); return [x - r.left, y - r.top]; };
    /** Vòng sóng (sáng) / vòng than (tối) lan ra từ 1 điểm trên màn hình. */
    const pulse = (x, y, power = 1) => {
      const [px, py] = local(x, y);
      ripples[nextRipple] = { x: px, y: py, t0: clock(), power };
      nextRipple = (nextRipple + 1) % RIPPLES;
    };
    /** Gỗ quanh thẻ `key` cháy sém; `on` = false thì lành lại. Chỉ thấy ở theme tối. */
    const scorch = (key, on, x = 0, y = 0) => {
      const old = burns.find((b) => b.key === key && !b.end);
      if (!on) { if (old) old.end = clock(); return; }
      if (old) return;
      const b = burns.find((q) => q.t0 < 0 || q.end) ?? burns[0];
      const [px, py] = local(x, y);
      Object.assign(b, { x: px, y: py, t0: clock(), end: 0, key });
    };
    /** Vòng ấn cháy tới đâu, 0..1 (đủ ✓ thì `--heat` = 1 lo). */
    const light = (k) => { part = k; };
    const clear = () => { part = 0; burns.forEach((b) => b.t0 >= 0 && !b.end && (b.end = clock())); };
    const onMove = (e) => {
      [mouse.x, mouse.y] = local(e.clientX, e.clientY);
      mouse.want = 1;
      if (Math.hypot(mouse.x - mouse.lx, mouse.y - mouse.ly) < TRAIL_PX) return;
      [mouse.lx, mouse.ly] = [mouse.x, mouse.y];
      if (want.day > 0.5) pulse(e.clientX, e.clientY, e.buttons ? 0.55 : 0.28);
    };
    /** Đọc lại CSS và vẽ ngay (đổi theme: khung hình đầu tiên của màn mới phải đúng cảnh). */
    const sync = (swap) => {
      read();
      if (swap === true && !still) rest = performance.now() + SWAP_MS;
      if (still) heat = want.heat;
      if (!paint() && still) raf = requestAnimationFrame(() => sync()); // cảnh đứng yên: chờ shader xong rồi vẽ 1 lần
    };

    let seen = 0;
    const ro = new ResizeObserver(() => { size(); if (seen++) burns.forEach((b) => (b.t0 = -1)); sync(); }); // đổi cỡ cửa sổ thì thẻ dời chỗ, vết sém cũ không còn khớp
    size();
    read();
    heat = want.heat;
    loadMark();
    ro.observe(canvas);
    if (!still) {
      window.addEventListener("pointermove", onMove, { passive: true });
      raf = requestAnimationFrame(loop);
    }
    return {
      pulse, scorch, light, clear, sync,
      stop() {
        cancelAnimationFrame(raf);
        ro.disconnect();
        window.removeEventListener("pointermove", onMove);
        views.forEach((v) => gl.deleteProgram(v.prog));
      },
    };
  };
})();
