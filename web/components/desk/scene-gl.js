/**
 * Mặt bàn sống của Analyst, 1 shader WebGL phủ cả phòng:
 *   tối  = đá đen gần như trơn, 1 mạch vàng mảnh chạy vắt ngang (màu + dáng: design/refs/elements của Khuê). Mỗi thẻ ✓ thì vàng
 *          chảy thêm 1 đoạn từ trái qua phải; vân đá chỉ hiện mờ quanh mạch và dưới con trỏ
 *   sáng = mặt nước: nắng lọc xuống đáy, cánh hoa trôi, chuột và thẻ chạm vào thì gợn sóng
 * Mỗi theme 1 shader, biên dịch ngầm (Edge trên S16 mất ~0.9s, làm thẳng thì trang đứng hình), xong thì canvas hiện dần.
 * Phần tối chỉ CỘNG ánh sáng lên nền CSS nên tắt WebGL thì bàn là 1 màu trơn, vẫn dùng được.
 * Nhẹ máy: ~60fps, tối đa 1,4 triệu điểm, máy đuối thì tự giảm độ nét (`tune`), đang mở tờ giấy hoặc đang đổi theme thì đứng yên.
 * Mọi số vặn được đọc từ biến CSS (khối đầu .root, desk.module.css); `--heat` do CSS đổi theo trạng thái ticket.
 * File .js thường, không import / export: app `import "./scene-gl.js"`, còn design/labs/desk-lab.html nạp bằng <script> từ ổ đĩa.
 */
(() => {
  const RIPPLES = 10; // vòng sóng cùng lúc
  const SWAP_MS = 1400; // đổi theme (wave.ts): cảnh đứng yên trong lúc sóng quét qua
  const SLOW_MS = 23; // khung trung bình lâu hơn mức này → giảm độ nét 1 nấc
  const FRAME_MS = 14; // màn 120Hz thì vẽ cách khung, ~60fps
  const TRAIL_PX = 70; // chuột đi chừng này thì mặt nước gợn 1 vòng nhỏ
  /** Biến CSS → uniform. */
  const KNOBS = { uVein: "--vein", uStone: "--stone", uTorch: "--torch", uSun: "--sun", uPetal: "--petals", uWave: "--wave", uFlow: "--flow" };

  const VERT = "attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}";
  const HEAD = `#extension GL_OES_standard_derivatives : enable
precision highp float;
uniform vec2 uRes; uniform float uScale, uTime, uHeat;
uniform vec3 uMouse;
uniform vec4 uRipple[${RIPPLES}]; // x, y, tuổi (giây, < 0 = trống), lực
uniform float uVein, uStone, uTorch, uSun, uPetal, uWave, uFlow, uLit; // uLit: vàng đã chảy tới đâu, 0..1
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
/** Thớ đá: 1 số chạy đều qua từng lớp, bị nhào nặn bằng nhiễu → các lớp uốn lượn, không lớp nào cắt lớp nào. */
float strata(vec2 u) {
  float t = .035 * sin(uTime * .09 * uFlow); // thở nhẹ quanh 1 dáng cố định: mạch phải luôn vòng dưới các thẻ, tránh chữ
  vec2 w = vec2(fbm(u * 1.35 + 21.7 + t), fbm(u * 1.35 + 8.7 - t)) - .47;
  return u.y + .42 * u.x + .95 * w.x + .17 * fbm(u * 2.6 + 2.6 * w);
}

vec4 table(vec2 p) {
  vec2 u = (p - .5 * uRes) / uRes.y;
  float f = strata(u), slope = max(fwidth(f) * uScale, 1e-5); // f đổi bao nhiêu trên 1px
  float alive = smoothstep(0., .25, uHeat), done = smoothstep(.5, 1., uHeat); // mọi thẻ ✗ → tắt; đủ ✓ → rực hơn

  float touch = uTorch * uMouse.z * exp(-dot(p - uMouse.xy, p - uMouse.xy) / 42000.);
  for (int i = 0; i < ${RIPPLES}; i++) {
    vec4 r = uRipple[i]; if (r.z < 0.) continue;
    float d = length(p - r.xy) - 60. - r.z * 420.;
    touch += .8 * r.w * exp(-d * d / 7000.) * exp(-r.z * 2.2);
  }

  // Vân đá: màu chỉ phụ thuộc lớp. Lớp mỏng hơn 1px thì bỏ, khỏi lấm tấm.
  float fine = noise(vec2(f * 70., 3.)) * smoothstep(1.2, .3, slope * 70.);
  vec3 stone = mix(vec3(.050, .030, .036), vec3(.30, .085, .095), smoothstep(.35, .85, noise(vec2(f * 6., 2.))));
  stone = mix(stone, vec3(.13, .165, .235), smoothstep(.5, .85, noise(vec2(f * 4. + 9., 5.))));
  stone = mix(stone, vec3(.62, .42, .42), .55 * smoothstep(.66, .92, noise(vec2(f * 21., 7.))));
  stone *= .55 + .9 * fine;

  float seam = f - .34, near = exp(-abs(seam) * 7.);
  vec3 col = stone * uStone * alive * (.9 * near + .8 * touch);

  // Mạch vàng: dày mỏng thất thường; phần chưa chảy tới là đường đồng xỉn.
  float d = abs(seam) / slope, along = p.x / uRes.x;
  float wide = mix(.25, 1.7, smoothstep(.3, .75, noise(u * 5. + 2.)));
  float core = smoothstep(wide + .9, wide - .2, d), halo = .30 * exp(-d / 7.) + .13 * exp(-d / 34.);
  float lit = smoothstep(.03, -.03, along - uLit * 1.06 + .03), tip = step(.01, uLit) * exp(-pow((along - uLit * 1.06 + .03) / .03, 2.)) * step(uLit, .97);
  float run = .62 + .38 * noise(vec2(along * 9. - uTime * .55 * uFlow, 1.)) + .14 * done; // sáng tối trôi dọc mạch
  vec3 gold = mix(vec3(.90, .40, .15), vec3(1., .69, .38), core);
  col += uVein * mix(.35, 1., alive) * (vec3(.47, .245, .165) * (.8 * core + .10 * halo) * (1. + .8 * touch) * (1. - lit) + gold * (core * run + halo * (run + .5 * done)) * lit + gold * halo * 1.6 * tip);
  return vec4(col, 0.);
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
    if (!gl.getExtension("OES_standard_derivatives")) return null;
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
      v.at = Object.fromEntries(["uRes", "uScale", "uTime", "uHeat", "uMouse", "uRipple", "uLit", ...Object.keys(KNOBS)].map((n) => [n, gl.getUniformLocation(v.prog, n)]));
      return true;
    };

    const css = getComputedStyle(canvas);
    const num = (name, or) => { const v = parseFloat(css.getPropertyValue(name)); return Number.isNaN(v) ? or : v; };
    const ripples = Array.from({ length: RIPPLES }, () => ({ x: 0, y: 0, t0: -1, power: 0 }));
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
      gl.uniform1f(at.uLit, lit);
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
      mouse.want *= Math.exp(-dt * 0.8); // đứng yên thì vân đá dưới con trỏ mờ dần
      if (paint() && !views[1 - want.day]) build(1 - want.day); // làm sẵn cảnh kia để đổi theme là có ngay
    };
    const local = (x, y) => { const r = canvas.getBoundingClientRect(); return [x - r.left, y - r.top]; };
    /** 1 vòng lan ra từ 1 điểm trên màn hình: sóng nước (sáng) / vân đá hiện lên rồi tắt (tối). */
    const pulse = (x, y, power = 1) => {
      const [px, py] = local(x, y);
      ripples[nextRipple] = { x: px, y: py, t0: clock(), power };
      nextRipple = (nextRipple + 1) % RIPPLES;
    };
    /** Mạch vàng chảy tới đâu, 0..1 (đủ ✓ thì `--heat` = 1 lo). Chỉ thấy ở theme tối. */
    const light = (k) => { part = k; if (still) sync(); };
    const clear = () => light(0);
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
      if (still) [heat, lit] = [want.heat, want.heat > 0.99 ? 1 : part];
      if (!paint() && still) raf = requestAnimationFrame(() => sync()); // cảnh đứng yên: chờ shader xong rồi vẽ 1 lần
    };

    const ro = new ResizeObserver(() => { size(); sync(); });
    size();
    read();
    heat = want.heat;
    ro.observe(canvas);
    if (!still) {
      window.addEventListener("pointermove", onMove, { passive: true });
      raf = requestAnimationFrame(loop);
    }
    return {
      pulse, light, clear, sync,
      stop() {
        cancelAnimationFrame(raf);
        ro.disconnect();
        window.removeEventListener("pointermove", onMove);
        views.forEach((v) => gl.deleteProgram(v.prog));
      },
    };
  };
})();
