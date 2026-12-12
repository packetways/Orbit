// Similar objects (recommendation v1: DINOv3 class token, cosine, top 5). Tapping one shows it in the viewer above.
import { computed } from 'vue';

// Below this best score the list is not shown: in the demo pictures nothing under ~0.2 looked alike (README
// "비슷한 물체 추천 v1"). A number picked by looking, not a measured threshold; docs/api.md 11-4.
export const NO_MATCH_BELOW = 0.2;

export default {
  props: {
    items: { type: Array, default: () => [] },
    loading: Boolean,
    error: String,
    selected: String, // id of the item in the viewer, or null
  },
  emits: ['pick'],
  setup(props) {
    const noMatch = computed(() => !props.items.length || props.items[0].similarity < NO_MATCH_BELOW);
    return { noMatch };
  },
  template: `
    <section class="similar">
      <h2>비슷한 물체 <span v-if="!loading && !error && !noMatch" class="muted">누르면 위에서 봅니다</span></h2>
      <p v-if="loading" class="muted">찾는 중…</p>
      <p v-else-if="error" class="muted">{{ error }}</p>
      <p v-else-if="noMatch" class="muted">비슷한 물체 없음</p>
      <ul v-else class="cards">
        <li v-for="item in items" :key="item.id">
          <button :class="{ selected: item.id === selected }" :aria-pressed="item.id === selected" @click="$emit('pick', item)">
            <img :src="item.thumbnail_url" :alt="item.name" loading="lazy">
            <span class="name">{{ item.name }}</span>
            <span class="muted">유사도 {{ item.similarity.toFixed(2) }}</span>
          </button>
        </li>
      </ul>
    </section>
  `,
};
