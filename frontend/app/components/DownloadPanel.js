// Files of my result to keep: GLB (colour, for 3D programs and AR) and STL (3D printers). The screen itself shows the
// Gaussians; these meshes are for places that cannot open Gaussians (docs/api.md 6).
import { fileUrl } from '../api.js';
import Icon from './Icon.js';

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
    return { size, fileUrl };
  },
  template: `
    <section class="downloads">
      <div class="sec-head"><h3>내 결과 내려받기</h3></div>
      <p v-if="!mesh" class="muted">내려받을 파일을 만들지 못했습니다.</p>
      <template v-else>
        <div class="pair">
          <a v-if="mesh.glb" class="button file glb" :href="fileUrl(mesh.glb.url)" download>
            <span><b>GLB</b><small>색 있음 · <span class="nb">{{ size(mesh.glb.bytes) }}</span></small></span><Icon name="download" />
          </a>
          <span v-else class="button file off"><span><b>GLB</b><small>만들지 못함</small></span></span>
          <a v-if="mesh.stl" class="button file" :href="fileUrl(mesh.stl.url)" download>
            <span><b>STL</b><small>3D 프린터 · <span class="nb">{{ size(mesh.stl.bytes) }}</span></small></span><Icon name="download" />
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
