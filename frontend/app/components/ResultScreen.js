// The result: my 3D, then downloads and similar objects (below on a phone, on the right on a computer). Picking a
// similar object swaps what the viewer shows; "내 결과로" brings mine back. The downloads are always for my result.
import { computed } from 'vue';
import { fileUrl } from '../api.js';
import ViewerPane from './ViewerPane.js';
import SimilarList from './SimilarList.js';
import DownloadPanel from './DownloadPanel.js';
import Icon from './Icon.js';

const MODE_NAMES = { fast: '빠른 모드', quality: '품질 모드' };

export default {
  components: { ViewerPane, SimilarList, DownloadPanel, Icon },
  props: {
    result: { type: Object, required: true }, // docs/api.md 5, status done
    similar: { type: Object, required: true }, // { items, loading, error }
    viewing: Object,                           // a similar item, or null for my result
  },
  emits: ['view', 'home'],
  setup(props) {
    const shown = computed(() => {
      const item = props.viewing;
      if (item) {
        return { model: fileUrl(item.model_url), camera: fileUrl(item.camera_url),
          label: `${item.name}, 유사도 ${item.similarity.toFixed(2)}` };
      }
      const { model, camera, seconds, mode } = props.result;
      // a camera that did not fit the photo is not used: the viewer starts from the front (docs/api.md 6)
      const parts = ['내 결과', seconds != null ? `${seconds.toFixed(1)}초` : null, MODE_NAMES[mode] || mode];
      return { model: fileUrl(model.url), camera: camera && camera.reliable ? fileUrl(camera.url) : null,
        label: parts.filter(Boolean).join(', ') };
    });
    const items = computed(() => props.similar.items.map(item => ({ ...item, thumbnail_url: fileUrl(item.thumbnail_url) })));
    // The opening plays each time this screen opens (it opens only from ②): the picture the model saw, then the 3D.
    const intro = { photo: props.result.input_url ? fileUrl(props.result.input_url) : null };
    return { shown, items, intro };
  },
  template: `
    <section class="screen result">
      <ViewerPane :model="shown.model" :camera="shown.camera" :label="shown.label" :intro="viewing ? null : intro">
        <button class="chip" @click="$emit('home')"><Icon name="back" /> 새 사진</button>
      </ViewerPane>
      <aside class="panel">
        <!-- a heading only a look shows (showcase.css); app.css and app-figma.css keep it hidden -->
        <div class="result-head"><h2>3D가 완성됐습니다</h2><p>끌어서 돌려 보고, 파일로 내려받으세요.</p></div>
        <button v-if="viewing" class="primary" @click="$emit('view', null)">내 결과로 돌아가기</button>
        <DownloadPanel :mesh="result.mesh" />
        <SimilarList :items="items" :loading="similar.loading" :error="similar.error"
          :selected="viewing && viewing.id" @pick="$emit('view', $event)" />
      </aside>
    </section>
  `,
};
