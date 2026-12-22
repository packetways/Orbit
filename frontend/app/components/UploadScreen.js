// First screen: pick a photo (or take one, or drop one on a computer), look at it, send it.
// Until a photo is picked, the product page (Showcase.js) stands here; then the picked photo on its tile (12/14, 보고 52).
// Video → 3D is the backend's other path (3DGS). The page asks the server (health) and offers a video only while that
// path is on; until then one quiet line says what is taken today (지시 15-3 U3: no button that cannot be pressed).
import { computed, ref, watch } from 'vue';
import { isVideo, videoProblem } from '../api.js';
import ErrorNotice from './ErrorNotice.js';
import Icon from './Icon.js';
import ServerNote from './ServerNote.js';
import Showcase from './Showcase.js';

export default {
  components: { ErrorNotice, Icon, ServerNote, Showcase },
  props: {
    photo: Object,      // { file, url } or null
    sending: Boolean,
    error: Object,      // { code, message } or null
    videoOpen: Boolean, // the server takes videos now (health video_worker is on)
    server: String,     // ok | warming | down | unknown (app.js asks /health): a line before sending while not ok
    theme: String,      // the look in use, for the first screen's pictures
  },
  emits: ['pick', 'send'],
  setup(props, { emit }) {
    const gallery = ref(null);
    const camera = ref(null);
    const film = ref(null);   // the video picker, only while videoOpen
    const dragging = ref(false);
    const size = ref('');     // "768 × 768" once the picked photo has loaded
    const seconds = ref(0);   // the picked video's length, once it is known

    function picked(event) {
      const file = event.target.files && event.target.files[0];
      event.target.value = ''; // picking the same photo again still counts as a pick
      if (file) emit('pick', file);
    }
    /** A file dragged from the computer onto the photo box. Only the first image counts. */
    function dropped(event) {
      dragging.value = false;
      if (props.sending) return;
      const files = [...(event.dataTransfer && event.dataTransfer.files || [])];
      const file = files.find(f => f.type.startsWith('image/')) || (props.videoOpen && files.find(isVideo));
      if (file) emit('pick', file);
    }
    function loaded(event) {
      const t = event.target;
      if (t.tagName === 'VIDEO') seconds.value = Number.isFinite(t.duration) ? t.duration : 0;
      size.value = t.tagName === 'VIDEO'
        ? `${t.videoWidth} × ${t.videoHeight}${seconds.value ? `, ${Math.floor(seconds.value)}초` : ''}`
        : `${t.naturalWidth} × ${t.naturalHeight}`;
    }
    watch(() => props.photo, () => { size.value = ''; seconds.value = 0; });
    // too big or too long: said here, before minutes of sending
    const problem = computed(() => props.photo && props.photo.video ? videoProblem(props.photo.file, seconds.value) : null);
    // the product page until a photo is picked
    const hero = computed(() => !props.photo);
    return { gallery, camera, film, dragging, size, picked, dropped, loaded, hero, problem };
  },
  template: `
    <section class="screen" :class="hero ? 'showcase' : 'upload'">
      <template v-if="hero">
      <Showcase :sending="sending" :dragging="dragging" :video-open="videoOpen" :server="server" :theme="theme"
        @gallery="gallery.click()" @camera="camera.click()" @video="film.click()"
        @dragover.prevent="dragging = !sending" @dragleave.self="dragging = false" @drop.prevent="dropped" />
      <ErrorNotice v-if="error" :message="error.message" />
      </template>
      <template v-else>
      <div class="intro">
        <h2 v-if="photo.video">동영상을<br>올려 주세요</h2>
        <h2 v-else>물체 사진을<br>올려 주세요</h2>
        <p v-if="photo.video" class="hint">물체나 공간 둘레를 천천히 한 바퀴, 1분 안쪽으로 찍은 동영상이 잘 됩니다.</p>
        <p v-else class="hint">물체 하나가 크게, 단순한 배경 앞에서 정면으로 찍은 사진이 잘 됩니다. 배경은 지워집니다.</p>
      </div>

      <div class="finder-col">
        <!-- another photo dropped on this one takes its place -->
        <div class="finder" :class="{ dragging }"
          @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="dropped">
          <video v-if="photo.video" :key="photo.url" :src="photo.url" muted playsinline loop autoplay
            aria-label="고른 동영상" @loadedmetadata="loaded" @error="size = '미리 보기 안 됨'"></video>
          <img v-else :key="photo.url" :src="photo.url" alt="고른 사진" @load="loaded">
        </div>
        <div class="file-name num"><span>{{ photo.file.name }}</span><span>{{ size }}</span></div>
      </div>

      <div class="actions">
        <ServerNote v-if="server === 'down' || server === 'warming'" :server="server" />
        <button class="primary" :disabled="sending || !!problem" @click="$emit('send')">
          {{ sending ? '올리는 중…' : '3D 만들기' }}
        </button>
        <div class="pair">
          <button :disabled="sending" @click="gallery.click()"><Icon name="image" /> {{ photo.video ? '사진' : '다른 사진' }}</button>
          <button v-if="videoOpen" :disabled="sending" @click="film.click()"><Icon name="video" /> {{ photo.video ? '다른 동영상' : '동영상' }}</button>
          <button v-else class="touch-only" :disabled="sending" @click="camera.click()"><Icon name="camera" /> 카메라</button>
        </div>
        <p v-if="!videoOpen" class="soon-line"><Icon name="video" />
          <span>지금은 사진만 받습니다. 동영상으로 만들기는 곧 여기에 나타납니다.</span></p>
        <ErrorNotice v-if="problem || error" :message="problem || error.message" />
      </div>
      </template>

      <!-- capture opens the camera on a phone; a computer just shows the file picker -->
      <input ref="gallery" type="file" accept="image/*" hidden @change="picked">
      <input ref="camera" type="file" accept="image/*" capture="environment" hidden @change="picked">
      <input v-if="videoOpen" ref="film" type="file" accept="video/mp4,video/quicktime,video/*" hidden @change="picked">
    </section>
  `,
};
