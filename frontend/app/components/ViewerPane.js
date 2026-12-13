// The 3D view: wraps viewer.js (지시 10). One viewer for the whole result screen; picking a similar object loads that
// file into the same one (phones allow only a few WebGL contexts). The colour behind the object is app.css's
// --viewer-bg (light in both looks, 지시 15-1). The default slot goes on the top left (the "새 사진" button).
//
// `intro` (12/13): when a result first opens, the picture the model saw sits in the box where the 3D will be. Once the
// 3D shows, the picture shrinks onto the 3D's object (the camera file does not frame the object as the picture does,
// so both outlines are measured: pixels unlike the corner), then fades out over it, so the object stays put and only
// its background goes. Then the camera goes once around the object and stops where it began. A hand on the object
// stops the turn. With "reduce motion" on: a short fade, no shrinking and no turn.
import { ref, watch, onMounted, onBeforeUnmount } from 'vue';
import { createViewer } from '../../viewer/viewer.js';
import Icon from './Icon.js';

const backgroundOf = el => getComputedStyle(el).getPropertyValue('--viewer-bg').trim() || '#1d1f24';
const calm = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const PICTURE_MS = 700;  // the picture stays at least this long, so it is seen before it turns into the 3D
const HANDOFF_MS = 600;  // picture out, 3D in (app.css .intro-photo and .stage.hold use the same time)
const SLOW_MS = 1500;    // "3D 불러오는 중…" shows over the picture only if the 3D takes longer than this
const SETTLE_MS = 450;   // the picture shrinking onto the 3D (app.css .intro-photo transform)

/** The box around the object in a loaded picture, as fractions of its width and height: pixels unlike the top-left
 *  corner (the background the model was given), or not see-through. Null if nothing stands out. */
function pictureBox(img) {
  const side = 128, w = side, h = Math.max(1, Math.round(side * img.naturalHeight / img.naturalWidth));
  const canvas = Object.assign(document.createElement('canvas'), { width: w, height: h });
  const context = canvas.getContext('2d', { willReadFrequently: true });
  context.drawImage(img, 0, 0, w, h);
  let data;
  try { data = context.getImageData(0, 0, w, h).data; } catch { return null; } // a picture from another site
  const [r0, g0, b0, a0] = data;
  let left = w, right = -1, top = h, bottom = -1;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      const differs = a0 < 128 ? data[i + 3] > 32
        : Math.abs(data[i] - r0) + Math.abs(data[i + 1] - g0) + Math.abs(data[i + 2] - b0) > 24;
      if (differs) {
        if (x < left) left = x;
        if (x > right) right = x;
        if (y < top) top = y;
        if (y > bottom) bottom = y;
      }
    }
  }
  return right < 0 ? null : { x: left / w, y: top / h, width: (right - left + 1) / w, height: (bottom - top + 1) / h };
}

export default {
  components: { Icon },
  props: {
    model: { type: String, required: true }, // .ply (or .spz, .sog) address
    camera: String,                          // camera json address, or null: start from the front
    label: String,                           // what is shown, on the top left
    intro: Object,                           // { photo: url or null } to play the opening once, or null
  },
  setup(props) {
    const box = ref(null);
    const status = ref('loading'); // loading | ready | error
    const message = ref('');
    const spinning = ref(false);
    // The opening: 'picture' (the picture shows, the 3D waits hidden), 'handoff' (one fades into the other), 'none'.
    // Read once: it plays for the file shown first, never again for similar objects picked afterwards.
    const phase = ref(props.intro ? 'picture' : 'none');
    const photo = props.intro && props.intro.photo;
    const slow = ref(false);
    const introModel = props.intro ? props.model : null;
    const settle = ref(''); // the transform that puts the picture's object on the 3D's
    let openedAt = 0;

    // three.js and Spark objects stay outside Vue's reactivity: Vue would wrap them in watching Proxies, which slows
    // every frame and can break them. Plain variables in this closure are enough.
    let viewer = null;
    let wanted = null; // the newest file asked for; files asked for while one loads are skipped but for the last
    let busy = false;
    let closed = false;
    let themeWatch = null;
    let slowTimer = 0;

    async function playIntro() {
      const quiet = calm();
      const picture = photo ? new Promise(resolve => { // wait for the picture too, so it never pops in mid-fade
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = () => resolve(null);
        img.src = photo;
      }) : Promise.resolve(null);
      const [img] = await Promise.all([picture, viewer.whenVisible(),
        wait(quiet ? 0 : Math.max(0, PICTURE_MS - (performance.now() - openedAt)))]);
      if (closed) return;
      const shown = !!img;
      if (shown && !quiet) {
        await wait(80); // a frame or two more, so Spark has sorted the whole object
        const box3d = !closed && viewer ? await viewer.objectBox() : null;
        const box2d = pictureBox(img);
        const stage = box.value;
        if (box3d && box2d && stage && !closed) {
          // where the picture is drawn (object-fit: contain), then the same for its object, in the stage's pixels
          const fit = Math.min(stage.clientWidth / img.naturalWidth, stage.clientHeight / img.naturalHeight);
          const pw = img.naturalWidth * fit, ph = img.naturalHeight * fit;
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
      if (!quiet && viewer) await viewer.turnOnce();
    }

    async function show() {
      wanted = { model: props.model, camera: props.camera || null };
      if (busy || !viewer) return;
      busy = true;
      while (wanted && !closed) {
        const next = wanted;
        wanted = null;
        status.value = 'loading';
        try {
          await viewer.load(next.model, { camera: next.camera });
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
          }
        }
      }
      busy = false;
      if (closed && viewer) viewer.dispose(); // the screen went away while a file was loading
    }

    onMounted(() => {
      openedAt = performance.now();
      if (phase.value === 'picture') slowTimer = setTimeout(() => { slow.value = true; }, SLOW_MS);
      try {
        viewer = createViewer(box.value, { background: backgroundOf(box.value) });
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
    });
    watch(() => [props.model, props.camera], show);
    onBeforeUnmount(() => {
      closed = true;
      clearTimeout(slowTimer);
      if (themeWatch) themeWatch.disconnect();
      if (viewer && !busy) viewer.dispose();
    });

    return {
      box, status, message, spinning, phase, photo, slow, settle,
      reset: () => viewer && viewer.resetView(),
      spin() {
        spinning.value = !spinning.value;
        if (viewer) viewer.setAutoRotate(spinning.value);
      },
    };
  },
  template: `
    <div class="viewer">
      <div ref="box" class="stage" :class="{ hold: phase === 'picture' }"></div>
      <img v-if="photo && phase !== 'none'" class="intro-photo" :class="{ out: phase === 'handoff' }" :src="photo"
        :style="settle ? { transform: settle } : null" alt="" aria-hidden="true">
      <div class="corner-slot"><slot /></div>
      <div v-if="label" class="label chip">{{ label }}</div>
      <div v-if="status === 'loading' && (phase === 'none' || slow)" class="overlay">3D 불러오는 중…</div>
      <div v-else-if="status === 'error'" class="overlay error-text">3D를 보여 줄 수 없습니다.<br><small>{{ message }}</small></div>
      <div class="tools">
        <button class="chip" @click="reset"><Icon name="target" /> 처음 시점</button>
        <button class="chip" :aria-pressed="spinning" @click="spin"><Icon name="rotate" /> 자동 회전</button>
      </div>
    </div>
  `,
};
