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
  // 커뮤니티 (지시 18)
  up: ['M12 19V5', 'M6 11l6-6 6 6'],
  down: ['M12 5v14', 'M6 13l6 6 6-6'],
  chat: ['M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-9l-5 4v-4H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z'],
  share: ['M12 15V3', 'M7 8l5-5 5 5', 'M5 13v6a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-6'],
  flame: ['M12 21c-4 0-7-2.7-7-6.5 0-3 2-5 3.5-6.5.3 2 1.5 3 2.5 3.5C11 8 12 5 15 3c-.5 3 1 4.5 2.5 6.5 1 1.3 1.5 2.8 1.5 4.5C19 18.3 16 21 12 21z'],
  pen: ['M4 20h4L19 9l-4-4L4 16v4z', 'M13 7l4 4'],
  search: ['M10.5 17a6.5 6.5 0 1 0 0-13a6.5 6.5 0 0 0 0 13z', 'M15.5 15.5L20 20'],
  list: ['M8 6h12M8 12h12M8 18h12', 'M4 6h.01M4 12h.01M4 18h.01'],
  grid: ['M4 4h7v7H4z', 'M13 4h7v7h-7z', 'M4 13h7v7H4z', 'M13 13h7v7h-7z'],
  cube: ['M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z', 'M12 12l8-4.5', 'M12 12v9', 'M12 12L4 7.5'],
  edit: ['M4 20h4L19 9l-4-4L4 16v4z'],
  trash: ['M4 7h16', 'M10 11v6M14 11v6', 'M6 7l1 13h10l1-13', 'M9 7V4h6v3'],
  lock: ['M6 11h12v9H6z', 'M8.5 11V8a3.5 3.5 0 0 1 7 0v3'],
  people: ['M9 11a3.5 3.5 0 1 0 0-7a3.5 3.5 0 0 0 0 7z', 'M2.5 20a6.5 6.5 0 0 1 13 0', 'M16 4.5a3.5 3.5 0 0 1 0 6.5', 'M18 14a6 6 0 0 1 3.5 6'],
  info: ['M12 21a9 9 0 1 0 0-18a9 9 0 0 0 0 18z', 'M12 11v5', 'M12 8h.01'],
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
