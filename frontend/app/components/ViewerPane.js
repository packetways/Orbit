// The 3D view: wraps viewer.js (지시 10). One viewer for the whole result screen; picking a similar object loads that
// file into the same one (phones allow only a few WebGL contexts). The colour behind the object is app.css's
// --viewer-bg, so it follows the light/dark look. The default slot goes on the top left (the "새 사진" button).
import { ref, watch, onMounted, onBeforeUnmount } from 'vue';
import { createViewer } from '../../viewer/viewer.js';
import Icon from './Icon.js';

const backgroundOf = el => getComputedStyle(el).getPropertyValue('--viewer-bg').trim() || '#1d1f24';

export default {
  components: { Icon },
  props: {
    model: { type: String, required: true }, // .ply (or .spz, .sog) address
    camera: String,                          // camera json address, or null: start from the front
    label: String,                           // what is shown, on the top left
  },
  setup(props) {
    const box = ref(null);
    const status = ref('loading'); // loading | ready | error
    const message = ref('');
    const spinning = ref(false);

    // three.js and Spark objects stay outside Vue's reactivity: Vue would wrap them in watching Proxies, which slows
    // every frame and can break them. Plain variables in this closure are enough.
    let viewer = null;
    let wanted = null; // the newest file asked for; files asked for while one loads are skipped but for the last
    let busy = false;
    let closed = false;
    let themeWatch = null;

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
          if (!wanted) status.value = 'ready';
        } catch (error) {
          if (!wanted) {
            status.value = 'error';
            message.value = error.message || String(error);
          }
        }
      }
      busy = false;
      if (closed && viewer) viewer.dispose(); // the screen went away while a file was loading
    }

    onMounted(() => {
      try {
        viewer = createViewer(box.value, { background: backgroundOf(box.value) });
      } catch (error) { // no WebGL2
        status.value = 'error';
        message.value = error.message;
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
      if (themeWatch) themeWatch.disconnect();
      if (viewer && !busy) viewer.dispose();
    });

    return {
      box, status, message, spinning,
      reset: () => viewer && viewer.resetView(),
      spin() {
        spinning.value = !spinning.value;
        if (viewer) viewer.setAutoRotate(spinning.value);
      },
    };
  },
  template: `
    <div class="viewer">
      <div ref="box" class="stage"></div>
      <div class="corner-slot"><slot /></div>
      <div v-if="label" class="label chip">{{ label }}</div>
      <div v-if="status === 'loading'" class="overlay">3D 불러오는 중…</div>
      <div v-else-if="status === 'error'" class="overlay error-text">3D를 보여 줄 수 없습니다.<br><small>{{ message }}</small></div>
      <div class="tools">
        <button class="chip" @click="reset"><Icon name="target" /> 처음 시점</button>
        <button class="chip" :aria-pressed="spinning" @click="spin"><Icon name="rotate" /> 자동 회전</button>
      </div>
    </div>
  `,
};
