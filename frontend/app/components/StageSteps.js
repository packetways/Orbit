// The four steps of a job (docs/api.md 5; a photo's unless `stages` says otherwise), numbered 1–4: done, running now,
// still to come.
// 12/13: one orange band (.mark) marks the running step and slides down to the next one when it starts, and the tick
// of a finished step draws itself (app.css). The band is measured from the row, so a row that wraps still fits.
import { computed, reactive, ref, watch, onMounted, onBeforeUnmount } from 'vue';
import Icon from './Icon.js';

// One name per step, the same in the blocks and in the chip on the photo (지시 15-1).
export const PHOTO_STAGES = [
  { key: 'find_object', label: '물체 찾기' },
  { key: 'generate', label: '3D 만들기' },
  { key: 'fit_camera', label: '카메라 맞추기' },
  { key: 'saving', label: '저장' },
];
// A video's (지시 20). The keys are the ones proposed to the backend in docs/api.md 5.
export const VIDEO_STAGES = [
  { key: 'extract_frames', label: '프레임 뽑기' },
  { key: 'find_cameras', label: '카메라 위치 찾기' },
  { key: 'train', label: '3D 학습' },
  { key: 'saving', label: '저장' },
];

export default {
  components: { Icon },
  props: {
    stage: String, // the running stage, or null before the job starts
    stages: { type: Array, default: () => PHOTO_STAGES },
  },
  setup(props) {
    const now = computed(() => props.stages.findIndex(s => s.key === props.stage));
    const steps = computed(() => props.stages.map((s, i) => ({
      ...s, number: String(i + 1),
      state: now.value < 0 ? 'todo' : i < now.value ? 'done' : i === now.value ? 'now' : 'todo',
    })));

    // y and h: where the running row is. `moves` turns on the slide only after the band first shows, so a page opened
    // in the middle of a job puts it on its row at once instead of sliding it down from the top.
    const list = ref(null);
    const mark = reactive({ y: 0, h: 0, on: false, moves: false });
    let sizes = null, settle = 0;
    function place() {
      const row = list.value && list.value.querySelector('li.now');
      if (!row) { mark.on = false; return; }
      mark.y = row.offsetTop;
      mark.h = row.offsetHeight;
      if (!mark.on) {
        mark.on = true;
        clearTimeout(settle);
        settle = setTimeout(() => { mark.moves = true; }, 50);
      }
    }
    watch(now, place, { flush: 'post' });
    onMounted(() => {
      place();
      if (window.ResizeObserver) { sizes = new ResizeObserver(place); sizes.observe(list.value); }
    });
    onBeforeUnmount(() => { clearTimeout(settle); if (sizes) sizes.disconnect(); });
    return { steps, list, mark };
  },
  template: `
    <ol ref="list" class="steps">
      <li class="mark" :class="{ on: mark.on, moves: mark.moves }" aria-hidden="true"
        :style="{ transform: 'translateY(' + mark.y + 'px)', height: mark.h + 'px' }"></li>
      <li v-for="step in steps" :key="step.key" :class="step.state">
        <span class="num">{{ step.number }}</span>
        <span class="t">{{ step.label }}</span>
        <Transition name="pop"><Icon v-if="step.state === 'done'" name="check" /></Transition>
        <span v-if="step.state === 'now'" class="pill">진행 중</span>
      </li>
    </ol>
  `,
};
