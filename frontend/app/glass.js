// The "?look=glass" trial (12/15, 보고 54): Liquid Glass over the default look. glass.css does most of it; this file
// does the two things CSS cannot:
//
// 1. The scroll edge. The bar has no ground of its own; once the page scrolls under it, a soft blurred fade appears
//    behind it (html.scrolled, glass.css), the way iOS 26 bars meet the content instead of a hard line.
// 2. The lens. The controls floating on the 3D (the "새 사진" button and the 처음 시점 · 자동 회전 bar) are drawn as
//    glass that bends the 3D under it, live, with WebGL: as the object turns past them its edges bend at the rim.
//    CSS backdrop-filter can blur but cannot bend.
//
// The lens is adapted from liquid-glass-js (github.com/dashersw/liquid-glass-js, notice below): its edge term and rim
// term, which move the sampling point outward near the shape's edge and fall off exponentially with the distance
// from it, and its whiter-at-the-top tint. Changed here:
// - it reads the 3D canvas every frame (viewer.js onFrame) instead of one html2canvas picture of the page: the 3D
//   moves, and html2canvas cannot read WebGL;
// - one WebGL context draws every glass shape on the 3D (phones allow only a few contexts, and the 3D has one);
// - any rounded rectangle: the distance to the edge comes from one signed distance function and the edge's
//   direction from its gradient, where the original handled pill, circle and rectangle separately;
// - a 17-tap blur instead of the original's 169 taps plus 660 for its tint, so it runs on a phone beside the 3D;
// - the tint whitens the glass as far as the words on it need (4.5:1 for the ink over dark parts of the object);
// - a thin highlight along the edge, brightest where it faces up.
//
// liquid-glass-js: MIT License, Copyright (c) 2025 Armagan Amcalar
// Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
// documentation files (the "Software"), to deal in the Software without restriction, including without limitation
// the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
// permit persons to whom the Software is furnished to do so, subject to the following conditions:
// The above copyright notice and this permission notice shall be included in all copies or substantial portions of
// the Software.
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
// WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
// COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
// OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

const html = document.documentElement;

// 1. the scroll edge
const edge = () => html.classList.toggle('scrolled', window.scrollY > 4);
window.addEventListener('scroll', edge, { passive: true });
edge();

// 2. the lens
const VERTEX = `
attribute vec2 a_corner;   // 0..1 across the shape's quad
uniform vec2 u_view;       // the 3D box's size, CSS px
uniform vec4 u_rect;       // the shape: left, top, width, height in CSS px from the box's top left
varying vec2 v_local;      // this point from the shape's centre, CSS px, y down
void main() {
  vec2 px = u_rect.xy - 1.0 + a_corner * (u_rect.zw + 2.0); // a pixel more on each side for the soft edge
  v_local = px - (u_rect.xy + u_rect.zw * 0.5);
  gl_Position = vec4(px.x / u_view.x * 2.0 - 1.0, 1.0 - px.y / u_view.y * 2.0, 0.0, 1.0);
}`;

const FRAGMENT = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_src;   // the 3D canvas, this frame
uniform vec2 u_view;
uniform vec4 u_rect;
uniform float u_radius;    // the shape's corner radius, CSS px
uniform float u_dpr;
varying vec2 v_local;

// signed distance to the rounded rectangle: below 0 inside
float shape(vec2 p) {
  vec2 q = abs(p) - u_rect.zw * 0.5 + u_radius;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - u_radius;
}
vec3 under(vec2 px) { return texture2D(u_src, px / u_view).rgb; }

void main() {
  float d = shape(v_local);
  float cover = clamp(0.5 - d * u_dpr, 0.0, 1.0); // a one-device-pixel soft edge
  if (cover <= 0.0) discard;
  float depth = max(-d, 0.0);                      // how far inside the edge, CSS px
  vec2 e = vec2(0.5, 0.0);
  vec2 n = vec2(shape(v_local + e.xy) - shape(v_local - e.xy), shape(v_local + e.yx) - shape(v_local - e.yx));
  n = length(n) > 0.0001 ? normalize(n) : vec2(0.0, -1.0); // the edge's outward direction

  // liquid-glass-js's refraction: an edge term and a rim term, each falling off with the depth; the point read moves
  // outward, so the rim shows what lies just outside it, as the thick edge of a lens does. .95: a slight magnifying.
  float bend = 14.0 * exp(-depth / 5.0) + 6.0 * exp(-depth / 16.0);
  vec2 at = u_rect.xy + u_rect.zw * 0.5 + v_local * 0.95 + n * bend;

  // blur: the centre and two rings of eight; light, so the 3D stays recognisable (clear glass over media)
  vec3 c = under(at) * 0.2;
  for (int i = 0; i < 8; i++) {
    float a = float(i) * 0.785398;
    c += under(at + vec2(cos(a), sin(a)) * 2.0) * 0.06;
    c += under(at + vec2(cos(a + 0.3927), sin(a + 0.3927)) * 4.5) * 0.04;
  }

  float y = v_local.y / u_rect.w + 0.5;           // 0 at the top, 1 at the bottom
  float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
  c = mix(vec3(luma), c, 1.15);                    // a little more colour, as glass gives
  // liquid-glass-js's tint, whiter at the top; more where the object under it is dark, so the ink words keep 4.5:1
  float lift = max(0.16 - 0.08 * y, (0.62 - luma) / max(1.0 - luma, 0.001));
  c = mix(c, vec3(1.0), clamp(lift, 0.0, 0.9));
  // the edge catching the light: a thin bright line, brightest where it faces up; a faint shade inside the bottom
  float lit = 0.5 + 0.5 * dot(n, normalize(vec2(-0.35, -1.0)));
  c += smoothstep(1.4, 0.0, depth) * (0.1 + 0.5 * lit * lit);
  c -= smoothstep(8.0, 0.0, depth) * max(n.y, 0.0) * 0.05;
  gl_FragColor = vec4(clamp(c, 0.0, 1.0) * cover, cover);
}`;

function build(gl) {
  const compile = (type, source) => {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      console.warn('glass lens:', gl.getShaderInfoLog(shader));
      return null;
    }
    return shader;
  };
  const vs = compile(gl.VERTEX_SHADER, VERTEX), fs = compile(gl.FRAGMENT_SHADER, FRAGMENT);
  if (!vs || !fs) return null;
  const program = gl.createProgram();
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.warn('glass lens:', gl.getProgramInfoLog(program));
    return null;
  }
  return program;
}

/** Glass drawn on the 3D. canvas: an empty canvas laid over the 3D box (glass.css .lens); host: the box (.viewer);
 *  shapes: a selector for the elements inside the box drawn as glass. Each shape takes its element's size and corner
 *  radius. Returns { frame(source, on), dispose() }, or null where it cannot run (no WebGL, or the device asks for
 *  less transparency or more contrast): then glass.css's frosted CSS glass stays. While it draws, the box has the
 *  class lens-on, which takes the CSS glass away. */
export function createLens(canvas, host, shapes) {
  const ask = query => !!(window.matchMedia && window.matchMedia(query).matches);
  if (ask('(prefers-reduced-transparency: reduce)') || ask('(prefers-contrast: more)')) return null;
  const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false });
  if (!gl) return null;
  const program = build(gl);
  if (!program) return null;
  gl.useProgram(program);

  const corners = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, corners);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, 'a_corner');
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);

  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  for (const [key, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE],
    [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, key, value);
  const u = {};
  for (const name of ['u_src', 'u_view', 'u_rect', 'u_radius', 'u_dpr']) u[name] = gl.getUniformLocation(program, name);
  gl.uniform1i(u.u_src, 0);

  let lost = false;
  let drawing = false;
  canvas.addEventListener('webglcontextlost', event => { event.preventDefault(); lost = true; show(false); });
  function show(on) {
    if (on === drawing) return;
    drawing = on;
    host.classList.toggle('lens-on', on);
    if (!on && !lost) { gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); }
  }

  return {
    /** Draw the glass over this frame of the 3D (source: its canvas, as viewer.js's onFrame gives it). on = false
     *  hides the lens (the 3D is hidden while the opening plays: there is nothing true to bend). */
    frame(source, on = true) {
      if (lost) return;
      const w = host.clientWidth, h = host.clientHeight;
      if (!on || !w || !h || !source.width) { show(false); return; }
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const bw = Math.round(w * dpr), bh = Math.round(h * dpr);
      if (canvas.width !== bw || canvas.height !== bh) { canvas.width = bw; canvas.height = bh; }
      gl.viewport(0, 0, bw, bh);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
      gl.uniform2f(u.u_view, w, h);
      gl.uniform1f(u.u_dpr, dpr);
      const box = host.getBoundingClientRect();
      for (const element of host.querySelectorAll(shapes)) {
        const r = element.getBoundingClientRect();
        if (!r.width || !r.height) continue;
        const radius = parseFloat(getComputedStyle(element).borderTopLeftRadius) || 0;
        gl.uniform4f(u.u_rect, r.left - box.left, r.top - box.top, r.width, r.height);
        gl.uniform1f(u.u_radius, Math.min(radius, r.width / 2, r.height / 2));
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
      show(true);
    },
    dispose() {
      show(false);
      const lose = gl.getExtension('WEBGL_lose_context');
      if (lose) lose.loseContext();
    },
  };
}
