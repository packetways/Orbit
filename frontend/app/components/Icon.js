// Small line icons drawn for this page (24 × 24, stroke = the text colour). No icon font, no icon package.
// pathLength="1" changes nothing on its own; it lets CSS draw a line in (stroke-dashoffset 1 → 0), as the tick does.
import { computed } from 'vue';

const PATHS = {
  arrow: ['M5 12h14', 'M13 6l6 6-6 6'],
  back: ['M15 5l-7 7 7 7'],
  image: ['M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z',
    'M7 10a2 2 0 1 0 4 0a2 2 0 1 0-4 0', 'M21 16l-5-5-10 9'],
  camera: ['M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z',
    'M8.5 13a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0-7 0'],
  video: ['M5 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z', 'M15 10.5l6-3.5v10l-6-3.5'],
  download: ['M12 4v11', 'M7 10l5 5 5-5', 'M5 20h14'],
  check: ['M5 12.5l4.5 4.5L19 7'],
  sun: ['M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0',
    'M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'],
  moon: ['M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z'],
  target: ['M12 3v4M12 17v4M3 12h4M17 12h4', 'M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0'],
  settings: ['M4 7h9M19 7h1', 'M13 7a3 3 0 1 0 6 0a3 3 0 1 0-6 0', 'M4 17h1M11 17h9', 'M5 17a3 3 0 1 0 6 0a3 3 0 1 0-6 0'],
  close: ['M6 6l12 12', 'M18 6L6 18'],
  clock: ['M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0', 'M12 7v5l3 2'],
  rotate: ['M20 12a8 8 0 1 1-2.3-5.6', 'M20 4v5h-5'],
};

export default {
  props: {
    name: { type: String, required: true },
  },
  setup(props) {
    return { paths: computed(() => PATHS[props.name] || []) };
  },
  template: `
    <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path v-for="d in paths" :key="d" :d="d" pathLength="1" />
    </svg>
  `,
};
