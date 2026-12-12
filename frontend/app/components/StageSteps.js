// The four steps of a photo job (docs/api.md 5) as blocks 01–04: done, running now, still to come.
import { computed } from 'vue';
import Icon from './Icon.js';

// One name per step, the same in the blocks and in the chip on the photo (지시 15-1).
export const PHOTO_STAGES = [
  { key: 'find_object', label: '물체 찾기' },
  { key: 'generate', label: '3D 만들기' },
  { key: 'fit_camera', label: '카메라 맞추기' },
  { key: 'saving', label: '저장' },
];

export default {
  components: { Icon },
  props: {
    stage: String, // the running stage, or null before the job starts
  },
  setup(props) {
    const now = computed(() => PHOTO_STAGES.findIndex(s => s.key === props.stage));
    const steps = computed(() => PHOTO_STAGES.map((s, i) => ({
      ...s, number: String(i + 1).padStart(2, '0'),
      state: now.value < 0 ? 'todo' : i < now.value ? 'done' : i === now.value ? 'now' : 'todo',
    })));
    return { steps };
  },
  template: `
    <ol class="steps">
      <li v-for="step in steps" :key="step.key" :class="step.state">
        <span class="num">{{ step.number }}</span>
        <span class="t">{{ step.label }}</span>
        <Transition name="pop"><Icon v-if="step.state === 'done'" name="check" /></Transition>
        <span v-if="step.state === 'now'" class="pill">진행 중</span>
      </li>
    </ol>
  `,
};
