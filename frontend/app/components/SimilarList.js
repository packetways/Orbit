// Similar objects (recommendation v1: DINOv3 class token, cosine, top 5) as ranked rows with a bar (bar end = 1.0).
// Tapping one shows it in the viewer. A phone shows the first 3 and "N개 더"; a computer shows all (app.css).
import { ref, computed, watch } from 'vue';

// Below this best score the list is not shown: in the demo pictures nothing under ~0.2 looked alike (README
// "비슷한 물체 추천 v1"). A number picked by looking, not a measured threshold; docs/api.md 11-4.
export const NO_MATCH_BELOW = 0.2;
const FIRST = 3; // rows shown on a phone before "더 보기"; also the nearest ones shown, faded, when nothing is alike

export default {
  props: {
    items: { type: Array, default: () => [] },
    loading: Boolean,
    error: String,
    selected: String, // id of the item in the viewer, or null
    photoOnly: { type: Array, default: () => [] }, // ids whose 3D did not load: they show only a picture
  },
  emits: ['pick'],
  setup(props) {
    const open = ref(false);
    const noMatch = computed(() => !props.items.length || props.items[0].similarity < NO_MATCH_BELOW);
    // nothing alike: say why, and still show the nearest few, faded, so the list is not just an empty word
    const rows = computed(() => noMatch.value ? props.items.slice(0, FIRST) : props.items);
    const rest = computed(() => rows.value.slice(FIRST));
    const bar = s => `${Math.round(Math.max(0, Math.min(1, s)) * 100)}%`;
    watch(() => props.items, () => { open.value = false; });
    // 지시 19-1: catalog objects from Google Scanned Objects (CC BY 4.0) are credited under the list when shown
    const gso = computed(() => props.items.some(item => String(item.id).startsWith('demo:gso-')));
    return { open, noMatch, rows, rest, bar, FIRST, gso };
  },
  template: `
    <section class="similar">
      <div class="sec-head">
        <h3>닮은 물체</h3>
        <span v-if="!loading && !error && !noMatch" class="muted">{{ items.length }}개, 유사도 높은 순</span>
      </div>
      <p v-if="loading" class="muted">찾는 중…</p>
      <p v-else-if="error" class="muted">{{ error }}</p>
      <p v-else-if="!items.length" class="muted">닮은 물체 없음</p>
      <template v-else>
        <p v-if="noMatch" class="muted no-match">추천 목록에 아직 비슷한 물체가 없습니다(가장 가까운 것도 유사도
          {{ items[0].similarity.toFixed(2) }}). 참고로 가까운 순서대로 보여 드립니다.</p>
        <ol class="ranks" :class="{ open, weak: noMatch }">
          <li v-for="(item, i) in rows" :key="item.id" :class="{ extra: i >= FIRST }" :style="{ '--i': i - FIRST }">
            <button class="rank-row" :class="{ selected: item.id === selected }" :aria-pressed="item.id === selected"
              @click="$emit('pick', item)">
              <span class="rank">{{ i + 1 }}</span>
              <img :src="item.thumbnail_url" :alt="item.name" loading="lazy">
              <span class="mid">
                <span class="name">{{ item.name }}<span v-if="photoOnly.includes(item.id)" class="photo-badge">사진</span></span>
                <span class="track"><span class="fill" :style="{ width: bar(item.similarity) }"></span></span>
              </span>
              <span class="score">{{ item.similarity.toFixed(2) }}</span>
            </button>
          </li>
        </ol>
        <button v-if="rest.length && !open" class="more" @click="open = true">
          {{ rest.length }}개 더 보기
        </button>
        <p class="muted tip">누르면 3D 창에서 그 물체를 봅니다</p>
      </template>
      <p v-if="gso" class="muted tip credit">사진 출처: <a href="https://fuel.gazebosim.org/1.0/GoogleResearch/models" target="_blank" rel="noopener">Google Scanned Objects</a> (Google Research), CC BY 4.0</p>
    </section>
  `,
};
