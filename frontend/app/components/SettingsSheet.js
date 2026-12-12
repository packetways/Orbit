// Settings (지시 15-2): opened by the button on the top bar. A phone gets a sheet that slides up from the bottom; a
// computer gets a small window under the button (app.css, "settings"). For now one setting: the look.
//
// The look is three radio buttons drawn as one segmented control. Real radio inputs, so the keyboard (arrow keys) and
// screen readers already know how to use them; the drawing is CSS only.
import { ref, computed, watch, nextTick } from 'vue';
import Icon from './Icon.js';

export const THEME_CHOICES = [
  { value: 'system', label: '기기 설정 따르기' },
  { value: 'light', label: '밝게' },
  { value: 'dark', label: '어둡게' },
];

export default {
  components: { Icon },
  props: {
    open: Boolean,
    choice: { type: String, required: true }, // 'system' | 'light' | 'dark'
    theme: { type: String, required: true },  // what the page shows now: 'light' | 'dark'
  },
  emits: ['close', 'choose'],
  setup(props, { emit }) {
    const card = ref(null);
    const note = computed(() => props.choice === 'system'
      ? `휴대폰이나 컴퓨터의 화면 설정을 따릅니다. 지금은 ${props.theme === 'dark' ? '어둡게' : '밝게'} 보입니다.`
      : '기기 설정과 상관없이 이 모양으로 보입니다.');

    // Open: put the keyboard on the chosen option, so arrow keys work at once. Closing gives the focus back to the
    // button that opened it (app.js).
    watch(() => props.open, async open => {
      if (!open) return;
      await nextTick();
      const checked = card.value && card.value.querySelector('input:checked');
      (checked || card.value)?.focus();
    });

    /** Tab stays inside the open sheet (it is modal); Escape closes it. */
    function keydown(event) {
      if (event.key === 'Escape') { event.stopPropagation(); return emit('close'); }
      if (event.key !== 'Tab' || !card.value) return;
      const stops = [...card.value.querySelectorAll('button, input:checked')];
      if (!stops.length) return;
      const first = stops[0], last = stops[stops.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }

    return { card, note, keydown, THEME_CHOICES };
  },
  // :duration because the moving parts are children of the root: Vue cannot read their times from the root itself.
  template: `
    <Transition name="sheet" :duration="{ enter: 360, leave: 260 }">
      <div v-if="open" class="sheet-layer" @keydown="keydown">
        <div class="sheet-backdrop" @click="$emit('close')"></div>
        <section ref="card" class="sheet-card" role="dialog" aria-modal="true" aria-labelledby="settings-title" tabindex="-1">
          <div class="grabber" aria-hidden="true"></div>
          <header class="sheet-head">
            <h2 id="settings-title">설정</h2>
            <button class="round" aria-label="닫기" title="닫기" @click="$emit('close')"><Icon name="close" /></button>
          </header>
          <div class="setting">
            <p id="theme-label" class="setting-name">화면 테마</p>
            <div class="segmented" role="radiogroup" aria-labelledby="theme-label">
              <label v-for="option in THEME_CHOICES" :key="option.value" :class="{ on: choice === option.value }">
                <input type="radio" name="theme" :value="option.value" :checked="choice === option.value"
                  @change="$emit('choose', option.value)">
                <span>{{ option.label }}</span>
              </label>
            </div>
            <p class="muted" aria-live="polite">{{ note }}</p>
          </div>
          <p class="muted kept">고른 값은 이 기기에만 남습니다.</p>
        </section>
      </div>
    </Transition>
  `,
};
