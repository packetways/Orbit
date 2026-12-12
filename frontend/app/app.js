// The phone page (지시 12-3): photo -> waiting -> 3D, similar objects, downloads. Vue without a build step.
//
// All the state lives here in one reactive object; the screens only show it and say what happened (events).
// Screens: 'upload' (address #/), 'progress' and 'result' (address #/job/<id>, so a reload keeps the job).
import { createApp, reactive, computed, onMounted, onBeforeUnmount } from 'vue';
import * as api from './api.js';
import UploadScreen from './components/UploadScreen.js';
import ProgressScreen from './components/ProgressScreen.js';
import ResultScreen from './components/ResultScreen.js';

const POLL_MS = 1000; // how often the status is asked while the job is waiting or running
const SIMILAR_COUNT = 5;

const App = {
  components: { UploadScreen, ProgressScreen, ResultScreen },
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
    });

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

    /** The buttons "처음으로", "새 사진", "다른 사진 올리기": a fresh start (the job goes on in the server). */
    function goHome() {
      setPhoto(null);
      history.pushState(null, '', `${location.pathname}${location.search}`);
      route();
    }

    const title = computed(() => {
      if (state.screen === 'result') return '내 3D';
      if (state.screen === 'progress') return state.job && state.job.status === 'failed' ? '만들지 못했어요' : '3D 만드는 중';
      return '사진 한 장으로 3D';
    });

    onMounted(() => {
      window.addEventListener('popstate', route);
      window.addEventListener('hashchange', route);
      route();
    });
    onBeforeUnmount(() => {
      stopPolling();
      window.removeEventListener('popstate', route);
      window.removeEventListener('hashchange', route);
    });

    return { state, title, setPhoto, send, goHome, view: item => { state.viewing = item; } };
  },
  template: `
    <header class="bar">
      <h1>{{ title }}</h1>
      <button v-if="state.screen === 'progress'" class="link" @click="goHome">처음으로</button>
      <button v-else-if="state.screen === 'result'" class="link" @click="goHome">새 사진</button>
    </header>
    <main>
      <UploadScreen v-if="state.screen === 'upload'"
        :photo="state.photo" :sending="state.sending" :error="state.uploadError"
        @pick="setPhoto" @send="send" />
      <ProgressScreen v-else-if="state.screen === 'progress'"
        :job="state.job" :photo-url="state.photo && state.photo.url" :reconnecting="state.reconnecting"
        @home="goHome" />
      <ResultScreen v-else
        :result="state.result" :similar="state.similar" :viewing="state.viewing"
        @view="view" />
    </main>
  `,
};

createApp(App).mount('#app');
