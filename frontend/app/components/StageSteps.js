// The four steps of a photo job (docs/api.md 5): done, running now, still to come.
import { computed } from 'vue';

export const PHOTO_STAGES = [
  { key: 'find_object', label: '물체 찾기 (배경 지우기)' },
  { key: 'generate', label: '3D 만들기' },
  { key: 'fit_camera', label: '카메라 맞추기' },
  { key: 'saving', label: '저장' },
];

export default {
  props: {
    stage: String, // the running stage, or null before the job starts
  },
  setup(props) {
    const now = computed(() => PHOTO_STAGES.findIndex(s => s.key === props.stage));
    const steps = computed(() => PHOTO_STAGES.map((s, i) => ({
      ...s, state: now.value < 0 ? 'todo' : i < now.value ? 'done' : i === now.value ? 'now' : 'todo',
    })));
    return { steps };
  },
  template: `
    <ol class="steps">
      <li v-for="step in steps" :key="step.key" :class="step.state">
        <span class="dot" aria-hidden="true">{{ step.state === 'done' ? '✓' : '' }}</span>
        <span>{{ step.label }}</span>
      </li>
    </ol>
  `,
};
