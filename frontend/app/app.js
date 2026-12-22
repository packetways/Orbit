// The page (지시 12-3): photo -> waiting -> 3D, similar objects, downloads. Vue without a build step.
// One page for phones and computers: app.css changes the layout by screen width, nothing here does.
//
// All the state lives here in one reactive object; the screens only show it and say what happened (events).
// Screens: 'upload' (address #/), 'progress' and 'result' (address #/job/<id>, so a reload keeps the job).
import { createApp, reactive, ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue';
import * as api from './api.js';
import UploadScreen from './components/UploadScreen.js';
import ProgressScreen from './components/ProgressScreen.js';
import ResultScreen from './components/ResultScreen.js';
import SettingsSheet from './components/SettingsSheet.js';
import Icon from './components/Icon.js';
import CommunityPage from './components/community/CommunityPage.js';
import AboutPage from './components/AboutPage.js';
import { fileUrl } from './api.js';

// ?look=glass (12/15, 보고 54): index.html marks it and loads glass.css; glass.js adds the bar's scroll edge
if (document.documentElement.dataset.look === 'glass') import('./glass.js');
// 12/21 점검: 기본 모양에서도 막대 밑 선은 스크롤했을 때만 (glass.js도 같은 class를 씁니다)
else {
  const edge = () => document.documentElement.classList.toggle('scrolled', window.scrollY > 4);
  addEventListener('scroll', edge, { passive: true }); edge();
}

const POLL_MS = 1000; // how often the status is asked while the job is waiting or running
const SIMILAR_COUNT = 5;
const THEME_KEY = 'idol-theme'; // 'system' | 'light' | 'dark', kept on this device once chosen in the settings
// The backend blocks and removes a job's files 1 hour after it is done (Orbit-backend protection.py, TTL = 3600).
// Its reply has no "done at", so this page keeps the moment it first saw the job done, per job, on this device.
const KEEP_MS = 60 * 60 * 1000;
const DONE_KEY = 'idol-done:';
function doneAt(jobId, seenNow) {
  try {
    const kept = Number(localStorage.getItem(DONE_KEY + jobId));
    if (kept) return kept;
    if (!seenNow) return null; // opened after it was done, on a page that never saw it finish: we do not know when
    const now = Date.now();
    localStorage.setItem(DONE_KEY + jobId, String(now));
    for (let i = localStorage.length - 1; i >= 0; i--) { // forget jobs whose files are gone anyway
      const key = localStorage.key(i);
      if (key && key.startsWith(DONE_KEY) && now - Number(localStorage.getItem(key)) > KEEP_MS) localStorage.removeItem(key);
    }
    return now;
  } catch { return seenNow ? Date.now() : null; } // private mode: just this visit
}
// The last answer to "does the server take videos?", so a visit starts with the right words instead of changing them
// when the server answers a moment later.
const VIDEO_KEY = 'idol-video';
const videoBefore = () => { try { return localStorage.getItem(VIDEO_KEY) === 'on'; } catch { return false; } };
const NOT_FOUND = '이 결과를 열 수 없습니다.';

const darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
const calmQuery = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null; // "reduce motion"
const SCREEN_ORDER = { upload: 0, progress: 1, result: 2 };

/** Where a photo shows inside a box that fits it whole (object-fit: contain), in page-window pixels. `photo` is an
 *  <img> that has loaded (its natural size is the photo's). */
function photoRect(photo, box = photo.getBoundingClientRect()) {
  const scale = Math.min(box.width / photo.naturalWidth, box.height / photo.naturalHeight);
  const width = photo.naturalWidth * scale, height = photo.naturalHeight * scale;
  return { x: box.left + (box.width - width) / 2, y: box.top + (box.height - height) / 2, width, height };
}

/** 지시 15-3 U2: the photo on ① flies to its place on ② instead of vanishing and coming back. A copy of it is put over
 *  the page at the place it ends up, then moved there from where it was with transform only (translate + one scale:
 *  both boxes show the whole photo, so its shape never changes). The real one shows again when the copy lands. */
function flyPhoto(shown, from) {
  const img = document.querySelector('.progress .scan img');
  if (!from || !img || (calmQuery && calmQuery.matches) || !img.animate) return;
  // The new screen is still at its starting place (24 px to the right, app.css "go-forward"): take that off.
  const shift = new DOMMatrixReadOnly(getComputedStyle(img.closest('.screen')).transform);
  const box = img.getBoundingClientRect();
  const to = photoRect(shown, { left: box.left - shift.m41, top: box.top - shift.m42, width: box.width, height: box.height });
  const copy = Object.assign(document.createElement('img'), { src: img.src, alt: '', className: 'flyer' });
  copy.setAttribute('aria-hidden', 'true');
  Object.assign(copy.style, { left: `${to.x}px`, top: `${to.y}px`, width: `${to.width}px`, height: `${to.height}px` });
  document.body.appendChild(copy);
  img.style.opacity = '0';
  shown.style.opacity = '0'; // ① is leaving; its photo is now the one in flight
  const start = `translate(${from.x - to.x}px, ${from.y - to.y}px) scale(${from.width / to.width})`;
  const flight = copy.animate([{ transform: start }, { transform: 'none' }], { duration: 400, easing: 'cubic-bezier(.32, .72, 0, 1)' });
  const land = () => { img.style.opacity = ''; copy.remove(); };
  flight.onfinish = flight.oncancel = land;
  setTimeout(land, 700); // in a tab in the background the "finished" signal waits; never leave the copy on the page
}

/** ② -> ③ the way iOS opens a card (보고 48; the default since 12/14). The browser takes a picture of the lit box on ②, makes
 *  the change, and grows the box into the 3D box on ③ while the photo fades and the 3D box shows through it; the
 *  rest of the page crosses over. Uses View Transitions; a browser without them, or "reduce motion", keeps the usual
 *  slide. `change` makes ③; `instant` turns the usual slide off for this change. Returns a promise of the end. */
function zoomInto(change, instant) {
  const scan = document.querySelector('.progress .scan');
  if (!document.startViewTransition || (calmQuery && calmQuery.matches) || !scan) {
    change();
    return Promise.resolve();
  }
  scan.style.viewTransitionName = 'stage';
  instant(true);
  const named = [];
  const swap = document.startViewTransition(async () => {
    change();
    await nextTick();
    for (const [selector, name] of [['.result .viewer', 'stage'], ['.result .panel', 'panel']]) {
      const el = document.querySelector(selector);
      if (el) { el.style.viewTransitionName = name; named.push(el); }
    }
  });
  swap.ready.catch(() => {}); // a phone turned or resized in the middle: ③ simply shows, nothing to report
  return swap.finished.catch(() => {}).finally(() => {
    for (const el of named) el.style.viewTransitionName = '';
    instant(false);
  });
}
function savedChoice() {
  try { const t = localStorage.getItem(THEME_KEY); return t === 'light' || t === 'dark' ? t : 'system'; } catch { return 'system'; }
}
/** The look to show for a choice: 'system' asks the device. */
const resolve = choice => choice === 'system' ? (darkQuery && darkQuery.matches ? 'dark' : 'light') : choice;
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  // the phone's status bar takes the page colour of the theme in use
  if (meta) meta.content = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim() || '#ffffff';
}

const App = {
  components: { UploadScreen, ProgressScreen, ResultScreen, SettingsSheet, Icon, CommunityPage, AboutPage },
  setup() {
    const state = reactive({
      page: 'make',         // make (올리기 → 기다리기 → 결과) | community (#/community…) | about (#/about)
      hash: location.hash,  // the address after #, for the community pages
      screen: 'upload',     // upload | progress | result
      photo: null,          // { file, url } picked on this page (a reload forgets it; the job does not)
      sending: false,
      uploadError: null,    // { code, message } when the upload was refused
      job: null,            // the last status reply (docs/api.md 5)
      reconnecting: false,  // status requests are failing; still asking
      result: null,         // job.result once done
      keptUntil: null,      // when the server removes the result (ms), if known
      videoOpen: false,     // the backend's video worker is on (health): the page offers a video too
      server: 'unknown',    // 지시 19-3: health says ready (ok), warming_up (warming), or does not answer (down)
      similar: { items: [], loading: false, error: null },
      viewing: null,        // null: my result in the viewer; else the similar item being looked at
      themeChoice: savedChoice(), // what was chosen in the settings: system | light | dark
      theme: document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light', // what is shown (index.html sets it first)
      settingsOpen: false,
      motion: 'go-forward', // which way the screens move (app.css "moving between screens")
      ready: false,         // false on the very first screen: a reload does not slide in
      instant: false,       // true while ② -> ③ grows the box instead of sliding the screens (zoomInto)
    });
    state.videoOpen = videoBefore(); // until health answers
    // what the page takes, in its title too (index.html has the photo's words, true either way), and kept for next time
    watch(() => state.videoOpen, on => {
      document.title = on ? '사진이나 동영상으로 3D' : '사진 한 장으로 3D';
      try { localStorage.setItem(VIDEO_KEY, on ? 'on' : 'off'); } catch { /* private mode */ }
    }, { immediate: true });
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
      state.photo = file ? { file, url: URL.createObjectURL(file), video: api.isVideo(file) } : null;
      state.uploadError = null;
    }

    async function poll(jobId) {
      let reply = null;
      try {
        reply = await api.getJob(jobId);
      } catch (error) {
        if (polling !== jobId) return;
        if (error.status === 404) { // the server does not know this job (wrong address, or it was restarted)
          // The backend says only "작업을 찾지 못했습니다"; ProgressScreen adds why (another browser, or past 1 hour).
          state.job = { job_id: jobId, status: 'failed', error: { code: 'not_found', message: NOT_FOUND } };
          return stopPolling();
        }
        failures += 1;
        state.reconnecting = failures >= 2; // one miss is normal on a phone; say so from the second
      }
      if (polling !== jobId) return;
      const wasWaiting = state.job && (state.job.status === 'queued' || state.job.status === 'running');
      if (reply) {
        failures = 0;
        state.reconnecting = false;
        if (reply.status === 'done') {
          stopPolling();
          // seen finishing now if this page watched it queued or running; a reload of a done job keeps the old time
          const at = doneAt(jobId, wasWaiting);
          state.keptUntil = at ? at + KEEP_MS : null;
          // the job changes together with the screen: ② has nothing to say about a done job and would flash "연결하는 중"
          zoomInto(() => { state.job = reply; state.result = reply.result; state.screen = 'result'; }, on => { state.instant = on; });
          return reply.kind === 'video' ? null : loadSimilar(jobId); // a place has no similar objects
        }
        state.job = reply;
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
      state.keptUntil = null;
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
      const before = state.page + state.hash;
      state.hash = location.hash;
      // 지시 18 / 17-1: the community and 작동 원리 pages. A job being watched stops being asked about; coming back
      // to its address asks again (below).
      if (/^#\/community(\/|\?|$)/.test(location.hash)) state.page = 'community';
      else if (/^#\/about\/?$/.test(location.hash)) state.page = 'about';
      else state.page = 'make';
      if (state.page !== 'make') {
        stopPolling();
        if (before !== state.page + state.hash) window.scrollTo(0, 0);
        return;
      }
      const jobId = jobInAddress();
      if (!jobId) {
        stopPolling();
        state.screen = 'upload';
        state.job = state.result = state.viewing = null;
        return;
      }
      if (state.job && state.job.job_id === jobId && (polling === jobId || state.result)) return; // already showing it
      openJob(jobId);
    }

    async function send() {
      if (!state.photo || state.sending) return;
      state.sending = true;
      state.uploadError = null;
      try {
        const reply = state.photo.video ? await api.uploadVideo(state.photo.file) : await api.uploadPhoto(state.photo.file);
        const shown = document.querySelector('.upload .finder img');
        const from = shown && shown.naturalWidth ? photoRect(shown) : null; // where the photo is now, before ② comes
        history.pushState(null, '', `${location.pathname}${location.search}#/job/${reply.job_id}`);
        openJob(reply.job_id, reply);
        await nextTick();
        flyPhoto(shown, from);
      } catch (error) {
        state.uploadError = { code: error.code, message: error.message };
      } finally {
        state.sending = false;
      }
    }

    /** "새로 만들기": a fresh start (the job goes on in the server). */
    function goHome() {
      setPhoto(null);
      history.pushState(null, '', `${location.pathname}${location.search}`);
      route();
    }

    /** 1 올리기 · 2 기다리기 · 3 결과, for the steps in the top bar. */
    const step = computed(() => SCREEN_ORDER[state.screen] + 1);
    // Forward or back, decided before the new screen is drawn (a "pre" watcher runs before the render).
    watch(() => state.screen, (now, before) => {
      state.motion = SCREEN_ORDER[now] >= SCREEN_ORDER[before] ? 'go-forward' : 'go-back';
    });

    /** Settings, the look: 기기 설정 (system) / 밝게 / 어둡게. Kept on this device. The 3D is not loaded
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

    // 지시 19-3: ask the server how it is; again in 10 s while it cannot take a photo, in 60 s once it can.
    // Only while the page is on screen, so a tab left open does not keep asking.
    let healthTimer = 0;
    async function checkHealth() {
      clearTimeout(healthTimer);
      if (document.visibilityState === 'visible') {
        try {
          const h = await api.getHealth();
          state.videoOpen = !!h && !!h.video_worker && h.video_worker !== 'disabled';
          state.server = h && h.photo_worker === 'ready' ? 'ok' : h && h.photo_worker === 'warming_up' ? 'warming' : 'down';
        } catch {
          state.server = 'down';
        }
      }
      healthTimer = setTimeout(checkHealth, state.server === 'ok' ? 60000 : 10000);
    }
    function visible() { if (document.visibilityState === 'visible') checkHealth(); }
    onMounted(() => {
      window.addEventListener('popstate', route);
      document.addEventListener('visibilitychange', visible);
      window.addEventListener('hashchange', route);
      if (darkQuery) darkQuery.addEventListener('change', systemThemeChanged);
      applyTheme(state.theme);
      route();
      // video → 3D is the backend's other path (3DGS); offer it only when the server says it is on
      checkHealth();
      nextTick(() => { state.ready = true; }); // from here on, screens move
    });
    onBeforeUnmount(() => {
      stopPolling();
      clearTimeout(healthTimer);
      document.removeEventListener('visibilitychange', visible);
      window.removeEventListener('popstate', route);
      window.removeEventListener('hashchange', route);
      if (darkQuery) darkQuery.removeEventListener('change', systemThemeChanged);
    });

    /** The picture of my result for the community's write page (③ "커뮤니티에 올리기"), if this page has it. */
    function jobPicture(jobId) {
      if (!state.job || state.job.job_id !== jobId) return null;
      if (state.result && state.result.input_url) return fileUrl(state.result.input_url);
      return state.photo && !state.photo.video ? state.photo.url : null;
    }

    return { state, step, settingsButton, chooseTheme, closeSettings, setPhoto, send, goHome, jobPicture,
      view: item => { state.viewing = item; } };
  },
  template: `
    <header class="bar"><div class="wrap">
      <a class="logo" href="#/" @click.prevent="goHome"><span class="badge">IDOL 3D</span></a>
      <ol v-if="state.page === 'make'" class="stepper" aria-label="단계">
        <li v-for="(name, i) in ['올리기', '기다리기', '결과']" :key="name" :class="{ now: step === i + 1 }"
          :aria-current="step === i + 1 ? 'step' : null">
          <span class="n">{{ i + 1 }}</span> <span class="t">{{ name }}</span>
        </li>
      </ol>
      <nav class="sections" :class="'on-' + state.page" aria-label="메뉴">
        <a v-if="state.page !== 'make'" class="s-make" href="#/" @click.prevent="goHome">만들기</a>
        <a class="s-community" href="#/community" :aria-current="state.page === 'community' ? 'page' : null" title="커뮤니티">
          <Icon name="people" /><span>커뮤니티</span></a>
        <a class="s-about" href="#/about" :aria-current="state.page === 'about' ? 'page' : null">작동 원리</a>
      </nav>
      <button ref="settingsButton" class="round settings-button" aria-label="설정" title="설정" aria-haspopup="dialog"
        :aria-expanded="state.settingsOpen" @click="state.settingsOpen = true">
        <Icon name="settings" />
      </button>
    </div></header>
    <main><div class="wrap" :class="'p-' + state.page">
      <CommunityPage v-if="state.page === 'community'" :hash="state.hash" :theme="state.theme" :job-picture="jobPicture" />
      <AboutPage v-else-if="state.page === 'about'" :video-open="state.videoOpen" />
      <!-- 지시 15-3 G2: screens cross over. :duration covers the result panel, which starts a moment later -->
      <Transition v-else :name="state.motion" :css="state.ready && !state.instant" :duration="{ enter: 460, leave: 300 }">
      <UploadScreen v-if="state.screen === 'upload'"
        :photo="state.photo" :sending="state.sending" :error="state.uploadError" :video-open="state.videoOpen" :server="state.server" :theme="state.theme"
        @pick="setPhoto" @send="send" />
      <ProgressScreen v-else-if="state.screen === 'progress'"
        :job="state.job" :photo-url="state.photo && state.photo.url" :is-video="!!(state.photo && state.photo.video)" :reconnecting="state.reconnecting"
        @home="goHome" />
      <ResultScreen v-else
        :result="state.result" :job-id="state.job && state.job.job_id" :similar="state.similar" :viewing="state.viewing" :kept-until="state.keptUntil"
        :is-video="!!state.job && state.job.kind === 'video'"
        @view="view" @home="goHome" />
      </Transition>
    </div></main>
    <SettingsSheet :open="state.settingsOpen" :choice="state.themeChoice" :theme="state.theme"
      @choose="chooseTheme" @close="closeSettings" />
  `,
};

createApp(App).mount('#app');
