// The result: my 3D, then downloads and similar objects (below on a phone, on the right on a computer). Picking a
// similar object swaps what the viewer shows; "내 결과로" brings mine back. The downloads are always for my result.
// A video's result (지시 20) is a place to look around, not one object: no mesh to download and no similar objects, so
// their place says what was made and how it may be used.
import { computed, ref, onMounted } from 'vue';
import { fileUrl } from '../api.js';
import ViewerPane from './ViewerPane.js';
import SimilarList from './SimilarList.js';
import DownloadPanel from './DownloadPanel.js';
import Icon from './Icon.js';
import { isExample } from '../community-api.js';

const MODE_NAMES = { fast: '빠른 모드', quality: '품질 모드' };
// How the viewer shows a video's scene. The file is agreed to have its middle (what the cameras looked at) at 0, the
// same "up" as a photo's .ply and the cameras 1 away on average (docs/api.md 6), so these fit every video.
const SCENE = { shadow: false, distance: 1.1, elevation: 10 };
const took = s => s < 60 ? `${s.toFixed(1)}초` : `${Math.floor(Math.round(s) / 60)}분 ${Math.round(s) % 60}초`;

export default {
  components: { ViewerPane, SimilarList, DownloadPanel, Icon },
  props: {
    result: { type: Object, required: true }, // docs/api.md 5, status done
    similar: { type: Object, required: true }, // { items, loading, error }
    viewing: Object,                           // a similar item, or null for my result
    keptUntil: Number,                         // when the server removes my result (ms), or null if not known
    jobId: String,                             // for "커뮤니티에 올리기" (지시 18)
    isVideo: Boolean,                          // made from a video
  },
  emits: ['view', 'home'],
  setup(props) {
    const shown = computed(() => {
      const item = props.viewing;
      if (item) {
        return { model: fileUrl(item.model_url), camera: fileUrl(item.camera_url), fallback: fileUrl(item.thumbnail_url),
          label: `${item.name}, 유사도 ${item.similarity.toFixed(2)}` };
      }
      const { model, camera, seconds, mode } = props.result;
      // a camera that did not fit the photo is not used: the viewer starts from the front (docs/api.md 6)
      const parts = ['내 결과', seconds != null ? took(seconds) : null, MODE_NAMES[mode] || mode];
      return { model: fileUrl(model.url), camera: camera && camera.reliable ? fileUrl(camera.url) : null,
        label: parts.filter(Boolean).join(', ') };
    });
    const items = computed(() => props.similar.items.map(item => ({ ...item, thumbnail_url: fileUrl(item.thumbnail_url) })));
    // The opening plays each time this screen opens (it opens only from ②): the picture the model saw, then the 3D.
    // a video has no cut-out picture to fade from: its box says "3D 불러오는 중…" at once
    const intro = props.isVideo ? null : { photo: props.result.input_url ? fileUrl(props.result.input_url) : null };
    // "오후 3:42까지": the clock time on this device; without it, just the rule
    const keep = computed(() => {
      if (!props.keptUntil) return null;
      return new Date(props.keptUntil).toLocaleTimeString('ko-KR', { hour: 'numeric', minute: '2-digit' });
    });
    // "커뮤니티에 올리기" only when the server's community answers (지시 17-4): in example mode it could not be sent
    // similar objects whose 3D did not load: marked "사진" in the list, so nobody waits for them again
    const photoOnly = ref([]);
    const failed = () => {
      const id = props.viewing && props.viewing.id;
      if (id && !photoOnly.value.includes(id)) photoOnly.value = [...photoOnly.value, id];
    };
    const communityOn = ref(false);
    onMounted(async () => { try { communityOn.value = !(await isExample()); } catch { communityOn.value = false; } });
    return { shown, items, intro, keep, communityOn, photoOnly, failed, took, SCENE };
  },
  template: `
    <section class="screen result">
      <ViewerPane :model="shown.model" :camera="shown.camera" :label="shown.label" :fallback="shown.fallback" :scene="isVideo ? SCENE : null" @failed="failed" :intro="viewing ? null : intro">
        <button class="chip" @click="$emit('home')"><Icon name="back" /> 새로 만들기</button>
      </ViewerPane>
      <aside class="panel">
        <!-- shown by showcase.css; app.css alone keeps it hidden -->
        <div class="result-head"><h2>3D가 완성됐습니다</h2><p>{{ isVideo ? '끌어서 돌려 보고, 두 손가락이나 휠로 가까이 보세요.' : '끌어서 돌려 보고, 파일로 내려받으세요.' }}</p></div>
        <button v-if="viewing" class="primary" @click="$emit('view', null)">내 결과로 돌아가기</button>
        <section v-if="isVideo" class="made">
          <div class="sec-head"><h3>만든 정보</h3></div>
          <dl>
            <div v-if="result.frames"><dt>쓴 장면</dt><dd>{{ result.frames }}장</dd></div>
            <div v-if="result.seconds != null"><dt>걸린 시간</dt><dd>{{ took(result.seconds) }}</dd></div>
          </dl>
          <p class="muted">동영상으로 만든 3D는 돌려 보기만 됩니다. 연구용 모델 LoopMap(FAIR 비상업 라이선스)으로 만들어 상업적으로 쓸 수 없습니다.</p>
        </section>
        <DownloadPanel v-else :mesh="result.mesh" />
        <p class="keep-note" role="note"><Icon name="clock" />
          <span>결과는 <b>{{ keep ? keep + '까지' : '완료 뒤 1시간 동안' }}</b> 보관되고 그 뒤 서버에서 지워집니다.
            <template v-if="!isVideo">필요하면 GLB·STL을 내려받아 두세요.</template></span></p>
        <!-- not for a video yet: a post opens its 3D as one object -->
        <a v-if="jobId && communityOn && !isVideo" class="pill line share-community" :href="'#/community/write?job=' + encodeURIComponent(jobId)">
          <Icon name="people" />커뮤니티에 올리기</a>
        <SimilarList v-if="!isVideo" :items="items" :loading="similar.loading" :error="similar.error"
          :selected="viewing && viewing.id" :photo-only="photoOnly" @pick="$emit('view', $event)" />
      </aside>
    </section>
  `,
};
