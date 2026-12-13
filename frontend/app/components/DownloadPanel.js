// Files of my result to keep: GLB (colour, for 3D programs and AR) and STL (3D printers). The screen itself shows the
// Gaussians; these meshes are for places that cannot open Gaussians (docs/api.md 6).
import { fileUrl } from '../api.js';
import Icon from './Icon.js';

// 12/13: pressing a download drops the arrow into the tray once (the arrow falls 4 px, the tray gives a little). The
// download icon's paths are, in order, the shaft, the head and the tray (Icon.js). Off with "reduce motion".
const FALL = [
  { transform: 'translateY(0)', easing: 'cubic-bezier(.55, 0, 1, .45)' },
  { transform: 'translateY(4px)', offset: .35, easing: 'cubic-bezier(.32, .72, 0, 1)' },
  { transform: 'translateY(0)' },
];
const GIVE = [ // the tray waits for the arrow, then widens a little as it lands
  { transform: 'scaleX(1)' },
  { transform: 'scaleX(1)', offset: .25 },
  { transform: 'scaleX(1.2)', offset: .35, easing: 'cubic-bezier(.32, .72, 0, 1)' },
  { transform: 'scaleX(1)' },
];
function drop(event) {
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const [shaft, head, tray] = event.currentTarget.querySelectorAll('.icon path');
  if (!tray || !tray.animate) return;
  const timing = { duration: 520 };
  shaft.animate(FALL, timing);
  head.animate(FALL, timing);
  Object.assign(tray.style, { transformBox: 'fill-box', transformOrigin: 'center' });
  tray.animate(GIVE, timing);
}

function size(bytes) {
  if (bytes == null) return '';
  return bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3))} KB` : `${(bytes / 1e6).toFixed(1)} MB`;
}

export default {
  components: { Icon },
  props: {
    mesh: Object, // result.mesh: { faces, glb: { url, bytes } | null, stl: { url, bytes, size_mm } | null } or null
  },
  setup() {
    return { size, fileUrl, drop };
  },
  template: `
    <section class="downloads">
      <div class="sec-head"><h3>내 결과 내려받기</h3></div>
      <p v-if="!mesh" class="muted">내려받을 파일을 만들지 못했습니다.</p>
      <template v-else>
        <div class="pair">
          <a v-if="mesh.glb" class="button file glb" :href="fileUrl(mesh.glb.url)" download @click="drop">
            <span><b>GLB</b><small>색 있음</small><small class="nb">{{ size(mesh.glb.bytes) }}</small></span><Icon name="download" />
          </a>
          <span v-else class="button file off"><span><b>GLB</b><small>만들지 못함</small></span></span>
          <a v-if="mesh.stl" class="button file" :href="fileUrl(mesh.stl.url)" download @click="drop">
            <span><b>STL</b><small>3D 프린터</small><small class="nb">{{ size(mesh.stl.bytes) }}</small></span><Icon name="download" />
          </a>
          <span v-else class="button file off"><span><b>STL</b><small>만들지 못함</small></span></span>
        </div>
        <p v-if="mesh.stl && mesh.stl.size_mm" class="muted size">
          STL 크기 {{ mesh.stl.size_mm.map(v => Math.round(v)).join(' × ') }} mm (가로 × 세로 × 높이)
        </p>
      </template>
    </section>
  `,
};
