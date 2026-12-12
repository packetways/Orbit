// Similar objects (recommendation v1: DINOv3 class token, cosine, top 5) as ranked rows with a bar (bar end = 1.0).
// Tapping one shows it in the viewer. A phone shows the first 3 and "N개 더"; a computer shows all (app.css).
import { ref, computed, watch } from 'vue';

// Below this best score the list is not shown: in the demo pictures nothing under ~0.2 looked alike (README
// "비슷한 물체 추천 v1"). A number picked by looking, not a measured threshold; docs/api.md 11-4.
export const NO_MATCH_BELOW = 0.2;
const FIRST = 3; // rows shown on a phone before "더 보기"

export default {
  props: {
    items: { type: Array, default: () => [] },
    loading: Boolean,
    error: String,
    selected: String, // id of the item in the viewer, or null
  },
  emits: ['pick'],
  setup(props) {
    const open = ref(false);
    const noMatch = computed(() => !props.items.length || props.items[0].similarity < NO_MATCH_BELOW);
    const rest = computed(() => props.items.slice(FIRST));
    const bar = s => `${Math.round(Math.max(0, Math.min(1, s)) * 100)}%`;
    watch(() => props.items, () => { open.value = false; });
    return { open, noMatch, rest, bar, FIRST };
  },
  template: `
    <section class="similar">
      <div class="sec-head">
        <h3>닮은 물체 <span v-if="!loading && !error && !noMatch" class="tag">TOP {{ items.length }}</span></h3>
        <span v-if="!loading && !error && !noMatch" class="muted">유사도 높은 순</span>
      </div>
      <p v-if="loading" class="muted">찾는 중…</p>
      <p v-else-if="error" class="muted">{{ error }}</p>
      <p v-else-if="noMatch" class="muted">닮은 물체 없음</p>
      <template v-else>
        <ol class="ranks" :class="{ open }">
          <li v-for="(item, i) in items" :key="item.id" :class="{ extra: i >= FIRST }" :style="{ '--i': i - FIRST }">
            <button class="rank-row" :class="{ selected: item.id === selected }" :aria-pressed="item.id === selected"
              @click="$emit('pick', item)">
              <span class="rank">{{ i + 1 }}</span>
              <img :src="item.thumbnail_url" :alt="item.name" loading="lazy">
              <span class="mid">
                <span class="name">{{ item.name }}</span>
                <span class="track"><span class="fill" :style="{ width: bar(item.similarity) }"></span></span>
              </span>
              <span class="score">{{ item.similarity.toFixed(2) }}</span>
            </button>
          </li>
        </ol>
        <button v-if="rest.length && !open" class="more" @click="open = true">
          + {{ rest.length }}개 더 보기 · {{ rest.map(r => r.name).join(', ') }}
        </button>
        <p class="muted tip">누르면 3D 창에서 그 물체를 봅니다</p>
      </template>
    </section>
  `,
};
