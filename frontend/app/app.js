// The page (지시 12-3): photo -> waiting -> 3D, similar objects, downloads. Vue without a build step.
// One page for phones and computers: app.css changes the layout by screen width, nothing here does.
//
// All the state lives here in one reactive object; the screens only show it and say what happened (events).
// Screens: 'upload' (address #/), 'progress' and 'result' (address #/job/<id>, so a reload keeps the job).
import { createApp, reactive, ref, computed, nextTick, onMounted, onBeforeUnmount } from 'vue';
import * as api from './api.js';
import UploadScreen from './components/UploadScreen.js';
import ProgressScreen from './components/ProgressScreen.js';
import ResultScreen from './components/ResultScreen.js';
import SettingsSheet from './components/SettingsSheet.js';
import Icon from './components/Icon.js';

const POLL_MS = 1000; // how often the status is asked while the job is waiting or running
const SIMILAR_COUNT = 5;
const THEME_KEY = 'idol-theme'; // 'system' | 'light' | 'dark', kept on this device once chosen in the settings
const THEME_COLOR = { light: '#ffffff', dark: '#0b0c10' }; // phone status bar colour

const darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
function savedChoice() {
  try { const t = localStorage.getItem(THEME_KEY); return t === 'light' || t === 'dark' ? t : 'system'; } catch { return 'system'; }
}
/** The look to show for a choice: 'system' asks the device. */
const resolve = choice => choice === 'system' ? (darkQuery && darkQuery.matches ? 'dark' : 'light') : choice;
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = THEME_COLOR[theme];
}

const App = {
  components: { UploadScreen, ProgressScreen, ResultScreen, SettingsSheet, Icon },
  setup() {
    const state = reactive({
      screen: 'upload',     // upload | progress | result
      photo: null,          // { file, url } picked on this page (a reload forgets it; the job does not)
      sending: false,
      uploadError: null,    // { code, message } when the upload was refused
      job: null,            // the last status reply (docs/api.md 5)
      reconnecting: false,  // status requests are failing; still asking
      result: null,         // job.result once done
      similar: { items: [], loading: false, error: null },
      viewing: null,        // null: my result in the viewer; else the similar item being looked at
      themeChoice: savedChoice(), // what was chosen in the settings: system | light | dark
      theme: document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light', // what is shown (index.html sets it first)
      settingsOpen: false,
    });
    const settingsButton = ref(null);

    // Not reactive: a timer is not something the screen shows.
    let timer = 0;
    let polling = null; // the job id being asked about; replies for any other id are dropped
    let failures = 0;

    const jobInAddress = () => (location.hash.match(/^#\/job\/([\w-]+)$/) || [])[1] || null;

    function stopPolling() {
      clearTimeout(timer);
      polling = null;
    }

    function setPhoto(file) {
      if (state.photo) URL.revokeObjectURL(state.photo.url);
      state.photo = file ? { file, url: URL.createObjectURL(file) } : null;
      state.uploadError = null;
    }

    async function poll(jobId) {
      let reply = null;
      try {
        reply = await api.getJob(jobId);
      } catch (error) {
        if (polling !== jobId) return;
        if (error.status === 404) { // the server does not know this job (wrong address, or it was restarted)
          state.job = { job_id: jobId, status: 'failed', error: { code: error.code, message: error.message } };
          return stopPolling();
        }
        failures += 1;
        state.reconnecting = failures >= 2; // one miss is normal on a phone; say so from the second
      }
      if (polling !== jobId) return;
      if (reply) {
        failures = 0;
        state.reconnecting = false;
        state.job = reply;
        if (reply.status === 'done') {
          state.result = reply.result;
          state.screen = 'result';
          stopPolling();
          return loadSimilar(jobId);
        }
        if (reply.status === 'failed') return stopPolling();
      }
      timer = setTimeout(() => poll(jobId), POLL_MS);
    }

    function openJob(jobId, firstReply = null) {
      stopPolling();
      polling = jobId;
      failures = 0;
      state.reconnecting = false;
      state.job = firstReply || { job_id: jobId, status: 'unknown' };
      state.result = null;
      state.viewing = null;
      state.similar = { items: [], loading: false, error: null };
      state.screen = 'progress';
      poll(jobId);
    }

    async function loadSimilar(jobId) {
      state.similar = { items: [], loading: true, error: null };
      try {
        const reply = await api.getSimilar(jobId, SIMILAR_COUNT);
        if (state.job && state.job.job_id === jobId) state.similar = { items: reply.items, loading: false, error: null };
      } catch (error) {
        if (state.job && state.job.job_id === jobId) state.similar = { items: [], loading: false, error: error.message };
      }
    }

    /** Follow the address: back/forward, a reload, or an address typed by hand. */
    function route() {
      const jobId = jobInAddress();
      if (!jobId) {
        stopPolling();
        state.screen = 'upload';
        state.job = state.result = state.viewing = null;
        return;
      }
      if (state.job && state.job.job_id === jobId) return; // already showing it
      openJob(jobId);
    }

    async function send() {
      if (!state.photo || state.sending) return;
      state.sending = true;
      state.uploadError = null;
      try {
        const reply = await api.uploadPhoto(state.photo.file);
        history.pushState(null, '', `${location.pathname}${location.search}#/job/${reply.job_id}`);
        openJob(reply.job_id, reply);
      } catch (error) {
        state.uploadError = { code: error.code, message: error.message };
      } finally {
        state.sending = false;
      }
    }

    /** "새 사진" / "새 사진 올리기": a fresh start (the job goes on in the server). */
    function goHome() {
      setPhoto(null);
      history.pushState(null, '', `${location.pathname}${location.search}`);
      route();
    }

    /** 1 올리기 · 2 기다리기 · 3 결과, for the steps in the top bar. */
    const step = computed(() => ({ upload: 1, progress: 2, result: 3 })[state.screen]);

    /** Settings, the look: 기기 설정 따르기 (system) / 밝게 (F) / 어둡게 (E). Kept on this device. The 3D is not loaded
     *  again: ViewerPane only repaints its background (지시 15-2). */
    function chooseTheme(choice) {
      state.themeChoice = choice;
      try { localStorage.setItem(THEME_KEY, choice); } catch { /* private mode: just this visit */ }
      state.theme = resolve(choice);
      applyTheme(state.theme);
    }
    /** The device switched light/dark (by hand, or at sunset): follow it at once when the choice is 'system'. */
    function systemThemeChanged() {
      if (state.themeChoice !== 'system') return;
      state.theme = resolve('system');
      applyTheme(state.theme);
    }
    async function closeSettings() {
      state.settingsOpen = false;
      await nextTick();
      if (settingsButton.value) settingsButton.value.focus(); // back where the keyboard was
    }

    onMounted(() => {
      window.addEventListener('popstate', route);
      window.addEventListener('hashchange', route);
      if (darkQuery) darkQuery.addEventListener('change', systemThemeChanged);
      applyTheme(state.theme);
      route();
    });
    onBeforeUnmount(() => {
      stopPolling();
      window.removeEventListener('popstate', route);
      window.removeEventListener('hashchange', route);
      if (darkQuery) darkQuery.removeEventListener('change', systemThemeChanged);
    });

    return { state, step, settingsButton, chooseTheme, closeSettings, setPhoto, send, goHome,
      view: item => { state.viewing = item; } };
  },
  template: `
    <header class="bar"><div class="wrap">
      <a class="logo" href="#/" @click.prevent="goHome">IDOL 3D</a>
      <ol class="stepper" aria-label="단계">
        <li v-for="(name, i) in ['올리기', '기다리기', '결과']" :key="name" :class="{ now: step === i + 1 }"
          :aria-current="step === i + 1 ? 'step' : null">
          <span class="n">{{ i + 1 }}</span> <span class="t">{{ name }}</span>
        </li>
      </ol>
      <button ref="settingsButton" class="round settings-button" aria-label="설정" title="설정" aria-haspopup="dialog"
        :aria-expanded="state.settingsOpen" @click="state.settingsOpen = true">
        <Icon name="settings" />
      </button>
    </div></header>
    <main><div class="wrap">
      <UploadScreen v-if="state.screen === 'upload'"
        :photo="state.photo" :sending="state.sending" :error="state.uploadError"
        @pick="setPhoto" @send="send" />
      <ProgressScreen v-else-if="state.screen === 'progress'"
        :job="state.job" :photo-url="state.photo && state.photo.url" :reconnecting="state.reconnecting"
        @home="goHome" />
      <ResultScreen v-else
        :result="state.result" :similar="state.similar" :viewing="state.viewing"
        @view="view" @home="goHome" />
    </div></main>
    <SettingsSheet :open="state.settingsOpen" :choice="state.themeChoice" :theme="state.theme"
      @choose="chooseTheme" @close="closeSettings" />
  `,
};

createApp(App).mount('#app');
