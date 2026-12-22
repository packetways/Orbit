// The 3D view: wraps viewer.js (지시 10). One viewer for the whole result screen; picking a similar object loads that
// file into the same one (phones allow only a few WebGL contexts). The colour behind the object is app.css's
// --viewer-bg (light in both looks, 지시 15-1). The default slot goes on the top left (the "새 사진" button).
//
// `intro` (12/13): when a result first opens, the object from the picture the model saw comes into focus in the box
// where the 3D will be (from a little smaller and blurred, the way iOS brings a view in), without the picture's black
// background (cutOut). Once the 3D shows, the object glides onto the 3D's (the camera file does not frame the object
// as the picture does, so both outlines are measured), then the two swap the way iOS's "blur replace" does: the 3D
// sharpens in under the picture, which blurs away. The blur also hides how the 3D's first view differs a little from
// the photo. Then the camera goes once around the object and stops where it began. A hand on the object stops the
// turn. With "reduce motion" on: a short fade only. A picture that cannot be read (another site without CORS) is left
// out: the 3D just comes in.
import { ref, watch, onMounted, onBeforeUnmount } from 'vue';
import { createViewer } from '../../viewer/viewer.js';
import Icon from './Icon.js';

// ?look=glass (12/15, 보고 54): the controls on the 3D are drawn as glass that bends it (glass.js createLens)
const glassLook = document.documentElement.dataset.look === 'glass';
const backgroundOf = el => getComputedStyle(el).getPropertyValue('--viewer-bg').trim() || '#1d1f24';
const calm = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const PICTURE_MS = 700;  // the picture stays at least this long, so it is seen before it turns into the 3D
const HANDOFF_MS = 500;  // 3D in (.45 s), picture out (.35 s after .15 s): app.css .stage and .intro-photo.out
const SLOW_MS = 1500;    // "3D 불러오는 중…" shows over the picture only if the 3D takes longer than this
const SETTLE_MS = 450;   // the picture's object gliding onto the 3D's (app.css .intro-photo transform)
const CUT_WIDTH = 640;   // the cut-out picture's width in pixels: sharp enough for the box on a computer screen

/** The picture the model saw without its background, and the box around its object (fractions of width and height).
 *  The model is given the object on one flat colour (black; the top-left corner's), so the background is every pixel
 *  joined to the picture's edge through that colour: joined, not merely alike, so dark parts inside the object (eyes,
 *  shadows) stay. The outline is softened over a pixel, which also drops the dark rim where the object met the black.
 *  A picture that is see-through already keeps its own alpha. Null if it cannot be read or nothing stands out. */
async function cutOut(img) {
  const w = Math.min(CUT_WIDTH, img.naturalWidth), h = Math.max(1, Math.round(w * img.naturalHeight / img.naturalWidth));
  const canvas = Object.assign(document.createElement('canvas'), { width: w, height: h });
  const context = canvas.getContext('2d', { willReadFrequently: true });
  context.drawImage(img, 0, 0, w, h);
  let image;
  try { image = context.getImageData(0, 0, w, h); } catch { return null; } // another site without CORS
  const d = image.data, n = w * h;
  const solid = new Uint8Array(n); // 1 = the object
  const [r0, g0, b0, a0] = d;
  if (a0 < 128) {
    for (let i = 0; i < n; i++) solid[i] = d[i * 4 + 3] > 32 ? 1 : 0;
  } else {
    solid.fill(1);
    const queue = new Int32Array(n);
    let head = 0, tail = 0;
    const take = i => {
      const p = i * 4;
      if (solid[i] && Math.abs(d[p] - r0) + Math.abs(d[p + 1] - g0) + Math.abs(d[p + 2] - b0) <= 24) {
        solid[i] = 0;
        queue[tail++] = i;
      }
    };
    for (let x = 0; x < w; x++) { take(x); take(n - w + x); }
    for (let y = 0; y < h; y++) { take(y * w); take(y * w + w - 1); }
    while (head < tail) {
      const i = queue[head++], x = i % w;
      if (x > 0) take(i - 1);
      if (x < w - 1) take(i + 1);
      if (i >= w) take(i - w);
      if (i < n - w) take(i + w);
    }
  }
  let left = w, right = -1, top = h, bottom = -1;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      if (solid[i]) {
        if (x < left) left = x;
        if (x > right) right = x;
        if (y < top) top = y;
        if (y > bottom) bottom = y;
      }
      if (a0 < 128) continue;
      // alpha: the share of object pixels around this one (3 x 3), its outer 40 % cut away
      let sum = 0, count = 0;
      for (let yy = Math.max(0, y - 1); yy <= Math.min(h - 1, y + 1); yy++) {
        for (let xx = Math.max(0, x - 1); xx <= Math.min(w - 1, x + 1); xx++) { sum += solid[yy * w + xx]; count++; }
      }
      d[i * 4 + 3] = Math.round(255 * Math.max(0, Math.min(1, (sum / count - 0.4) / 0.6)));
    }
  }
  if (right < 0) return null;
  context.putImageData(image, 0, 0);
  const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
  if (!blob) return null;
  return { url: URL.createObjectURL(blob), width: w, height: h,
    box: { x: left / w, y: top / h, width: (right - left + 1) / w, height: (bottom - top + 1) / h } };
}

export default {
  components: { Icon },
  props: {
    model: { type: String, required: true }, // .ply (or .spz, .sog) address
    camera: String,                          // camera json address, or null: start from the front
    scene: Object,                           // a place from a video: viewer.load's `scene` options; null for one object
    label: String,                           // what is shown, on the top left
    intro: Object,                           // { photo: url or null } to play the opening once, or null
    fallback: String,                        // a similar object's picture: shown at once while its 3D loads, and kept,
                                             // with the reason, when it has no 3D file; null for my own result
  },
  emits: ['failed'], // the 3D could not be loaded: (model address)
  setup(props, { emit }) {
    const box = ref(null);
    const root = ref(null);
    const lensCanvas = ref(null);
    const status = ref('loading'); // loading | ready | error
    const message = ref('');
    const spinning = ref(false);
    // The opening: 'picture' (the picture shows, the 3D waits hidden), 'handoff' (one fades into the other), 'none'.
    // Read once: it plays for the file shown first, never again for similar objects picked afterwards.
    const phase = ref(props.intro ? 'picture' : 'none');
    const photo = props.intro && props.intro.photo;
    const cut = ref(null); // the cut-out picture's address, once it is ready
    const slow = ref(false);
    const introModel = props.intro ? props.model : null;
    const settle = ref(''); // the transform that puts the picture's object on the 3D's
    let shownAt = 0;      // when the cut-out picture appeared
    let picture = null;   // Promise of cutOut()'s result, or null

    // three.js and Spark objects stay outside Vue's reactivity: Vue would wrap them in watching Proxies, which slows
    // every frame and can break them. Plain variables in this closure are enough.
    let viewer = null;
    let lens = null; // glass.js's lens, ?look=glass only
    let wanted = null; // the newest file asked for; files asked for while one loads are skipped but for the last
    let busy = false;
    let closed = false;
    let themeWatch = null;
    let slowTimer = 0;

    // Load the picture and cut its background away while the 3D loads; it shows (fading in) only once it is clean.
    function preparePicture() {
      return new Promise(resolve => {
        const img = new Image();
        img.crossOrigin = 'anonymous'; // a backend on another site must allow it, or the picture is left out
        img.onload = () => resolve(img);
        img.onerror = () => resolve(null);
        img.src = photo;
      }).then(img => (img ? cutOut(img) : null)).catch(() => null).then(result => {
        if (!result) return null;
        if (closed) { URL.revokeObjectURL(result.url); return null; }
        cut.value = result.url;
        shownAt = performance.now();
        return result;
      });
    }

    async function playIntro() {
      const quiet = calm();
      const [picked] = await Promise.all([picture || null, viewer.whenVisible()]);
      if (closed) return;
      const shown = !!picked && phase.value === 'picture';
      if (shown) await wait(quiet ? 0 : Math.max(0, PICTURE_MS - (performance.now() - shownAt)));
      if (closed) return;
      if (shown && !quiet) {
        await wait(80); // a frame or two more, so Spark has sorted the whole object
        const box3d = !closed && viewer ? await viewer.objectBox() : null;
        const box2d = picked.box;
        const stage = box.value;
        if (box3d && stage && !closed) {
          // where the picture is drawn (object-fit: contain), then the same for its object, in the stage's pixels
          const fit = Math.min(stage.clientWidth / picked.width, stage.clientHeight / picked.height);
          const pw = picked.width * fit, ph = picked.height * fit;
          const px = (stage.clientWidth - pw) / 2 + box2d.x * pw, py = (stage.clientHeight - ph) / 2 + box2d.y * ph;
          const k = (box3d.width / (box2d.width * pw) + box3d.height / (box2d.height * ph)) / 2;
          const tx = box3d.x + box3d.width / 2 - k * (px + box2d.width * pw / 2);
          const ty = box3d.y + box3d.height / 2 - k * (py + box2d.height * ph / 2);
          settle.value = `translate(${tx.toFixed(1)}px, ${ty.toFixed(1)}px) scale(${k.toFixed(4)})`;
          await wait(SETTLE_MS);
          if (closed) return;
        }
      }
      if (shown) {
        phase.value = 'handoff';
        await wait(quiet ? 150 : HANDOFF_MS);
        if (closed) return;
      }
      phase.value = 'none';
      if (cut.value) { URL.revokeObjectURL(cut.value); cut.value = null; }
      if (!quiet && viewer) await viewer.turnOnce();
    }

    async function show() {
      wanted = { model: props.model, camera: props.camera || null, scene: props.scene || null };
      if (busy || !viewer) return;
      busy = true;
      while (wanted && !closed) {
        const next = wanted;
        wanted = null;
        status.value = 'loading';
        try {
          await viewer.load(next.model, { camera: next.camera, scene: next.scene });
          if (next.scene && !wanted) await viewer.whenVisible(); // hundreds of thousands of splats take a moment more to show
          if (!wanted) {
            status.value = 'ready';
            if (phase.value === 'picture') {
              if (next.model === introModel) playIntro(); else phase.value = 'none';
            }
          }
        } catch (error) {
          if (!wanted) {
            status.value = 'error';
            message.value = error.message || String(error);
            phase.value = 'none';
            emit('failed', next.model);
          }
        }
      }
      busy = false;
      if (closed && viewer) viewer.dispose(); // the screen went away while a file was loading
    }

    onMounted(() => {
      if (phase.value === 'picture') {
        slowTimer = setTimeout(() => { slow.value = true; }, SLOW_MS);
        if (photo) picture = preparePicture();
      }
      try {
        viewer = createViewer(box.value, { background: backgroundOf(box.value), shadow: true, // shadow: 보고 48, the default since 12/14
          // the lens bends only the 3D as it shows: not while the opening's picture stands in for it
          onFrame: canvas => lens && lens.frame(canvas, phase.value === 'none' && status.value !== 'error') });
      } catch (error) { // no WebGL2
        status.value = 'error';
        message.value = error.message;
        phase.value = 'none';
        return;
      }
      // light <-> dark: data-theme on <html> changes, and with it --viewer-bg
      themeWatch = new MutationObserver(() => viewer && viewer.setBackground(backgroundOf(box.value)));
      themeWatch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
      show();
      if (glassLook) {
        import('../glass.js').then(glass => {
          if (!closed) lens = glass.createLens(lensCanvas.value, root.value, '.corner-slot > .chip, .tools');
        }).catch(() => {}); // no lens: glass.css's frosted glass stays
      }
    });
    watch(() => [props.model, props.camera], show);
    onBeforeUnmount(() => {
      closed = true;
      clearTimeout(slowTimer);
      if (cut.value) URL.revokeObjectURL(cut.value);
      if (themeWatch) themeWatch.disconnect();
      if (lens) lens.dispose();
      if (viewer && !busy) viewer.dispose();
    });

    return {
      box, root, lensCanvas, glassLook, status, message, spinning, phase, cut, slow, settle,
      reset: () => viewer && viewer.resetView(),
      spin() {
        spinning.value = !spinning.value;
        if (viewer) viewer.setAutoRotate(spinning.value);
      },
    };
  },
  template: `
    <div ref="root" class="viewer">
      <div ref="box" class="stage" :class="{ hold: phase === 'picture' }"></div>
      <canvas v-if="glassLook" ref="lensCanvas" class="lens" aria-hidden="true"></canvas>
      <div v-if="cut && phase !== 'none'" class="intro" aria-hidden="true">
        <img class="intro-photo" :class="{ out: phase === 'handoff' }" :src="cut"
          :style="settle ? { transform: settle } : null" alt="">
      </div>
      <div class="corner-slot"><slot /></div>
      <div v-if="label" class="label chip">{{ label }}</div>
      <!-- a similar object: its picture first (design/sub-mockups 1); the 3D replaces it, or the reason is added -->
      <figure v-if="fallback && status !== 'ready'" class="overlay photo-only">
        <img :src="fallback" alt="">
        <figcaption v-if="status === 'error'" class="photo-note" role="status"><Icon name="image" />
          <span><b>이 물체는 사진만 있습니다</b>추천 목록에 3D 파일 없이 사진으로 올라온 물체라 돌려 볼 수 없습니다.</span></figcaption>
        <figcaption v-else class="chip photo-wait"><span class="spinner small" aria-hidden="true"><i v-for="n in 12" :key="n" :style="{ '--n': n - 1 }"></i></span>3D 불러오는 중…</figcaption>
      </figure>
      <div v-else-if="status === 'loading' && (phase === 'none' || slow)" class="overlay">
        <span class="spinner" aria-hidden="true"><i v-for="n in 12" :key="n" :style="{ '--n': n - 1 }"></i></span>3D 불러오는 중…
      </div>
      <div v-else-if="status === 'error'" class="overlay error-text">3D를 보여 줄 수 없습니다.<br><small>{{ message }}</small></div>
      <div class="tools">
        <button class="chip" :disabled="status === 'error'" @click="reset"><Icon name="target" /> 처음 시점</button>
        <button class="chip" :disabled="status === 'error'" :aria-pressed="spinning" @click="spin"><Icon name="rotate" /> 자동 회전</button>
      </div>
    </div>
  `,
};
