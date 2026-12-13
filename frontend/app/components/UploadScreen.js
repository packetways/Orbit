// First screen: pick a photo (or take one, or drop one on a computer), look at it, send it.
// Until a photo is picked, the product page (Showcase.js) stands here; then the picked photo on its tile (12/14, 보고 52).
// Video is still to come: one quiet line says so (지시 15-3 U3), not a button that cannot be pressed.
import { computed, ref, watch } from 'vue';
import ErrorNotice from './ErrorNotice.js';
import Icon from './Icon.js';
import Showcase from './Showcase.js';

export default {
  components: { ErrorNotice, Icon, Showcase },
  props: {
    photo: Object,      // { file, url } or null
    sending: Boolean,
    error: Object,      // { code, message } or null
  },
  emits: ['pick', 'send'],
  setup(props, { emit }) {
    const gallery = ref(null);
    const camera = ref(null);
    const dragging = ref(false);
    const size = ref('');     // "768 × 768" once the picked photo has loaded

    function picked(event) {
      const file = event.target.files && event.target.files[0];
      event.target.value = ''; // picking the same photo again still counts as a pick
      if (file) emit('pick', file);
    }
    /** A file dragged from the computer onto the photo box. Only the first image counts. */
    function dropped(event) {
      dragging.value = false;
      if (props.sending) return;
      const file = [...(event.dataTransfer && event.dataTransfer.files || [])].find(f => f.type.startsWith('image/'));
      if (file) emit('pick', file);
    }
    function loaded(event) {
      size.value = `${event.target.naturalWidth} × ${event.target.naturalHeight}`;
    }
    watch(() => props.photo, () => { size.value = ''; });
    // the product page until a photo is picked
    const hero = computed(() => !props.photo);
    return { gallery, camera, dragging, size, picked, dropped, loaded, hero };
  },
  template: `
    <section class="screen" :class="hero ? 'showcase' : 'upload'">
      <template v-if="hero">
      <Showcase :sending="sending" :dragging="dragging" @gallery="gallery.click()" @camera="camera.click()"
        @dragover.prevent="dragging = !sending" @dragleave.self="dragging = false" @drop.prevent="dropped" />
      <ErrorNotice v-if="error" :message="error.message" />
      </template>
      <template v-else>
      <div class="intro">
        <h2>물체 사진을<br>올려 주세요</h2>
        <p class="hint">물체 하나가 크게 나온 사진이 잘 됩니다. 배경은 지워집니다.</p>
      </div>

      <div class="finder-col">
        <!-- another photo dropped on this one takes its place -->
        <div class="finder" :class="{ dragging }"
          @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="dropped">
          <img :key="photo.url" :src="photo.url" alt="고른 사진" @load="loaded">
        </div>
        <div class="file-name num"><span>{{ photo.file.name }}</span><span>{{ size }}</span></div>
      </div>

      <div class="actions">
        <button class="primary" :disabled="sending" @click="$emit('send')">
          {{ sending ? '올리는 중…' : '3D 만들기' }}
        </button>
        <div class="pair">
          <button :disabled="sending" @click="gallery.click()"><Icon name="image" /> 다른 사진</button>
          <button class="touch-only" :disabled="sending" @click="camera.click()"><Icon name="camera" /> 카메라</button>
        </div>
        <p class="soon-line"><Icon name="video" /> 동영상 올리기는 준비 중입니다</p>
        <ErrorNotice v-if="error" :message="error.message" />
      </div>
      </template>

      <!-- capture opens the camera on a phone; a computer just shows the file picker -->
      <input ref="gallery" type="file" accept="image/*" hidden @change="picked">
      <input ref="camera" type="file" accept="image/*" capture="environment" hidden @change="picked">
    </section>
  `,
};
