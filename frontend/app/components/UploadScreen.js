// First screen: pick a photo (or take one), look at it, send it. The video button waits for the video path.
import { ref } from 'vue';
import ErrorNotice from './ErrorNotice.js';

export default {
  components: { ErrorNotice },
  props: {
    photo: Object,      // { file, url } or null
    sending: Boolean,
    error: Object,      // { code, message } or null
  },
  emits: ['pick', 'send'],
  setup(props, { emit }) {
    const gallery = ref(null);
    const camera = ref(null);
    function picked(event) {
      const file = event.target.files && event.target.files[0];
      event.target.value = ''; // picking the same photo again still counts as a pick
      if (file) emit('pick', file);
    }
    return { gallery, camera, picked };
  },
  template: `
    <section class="screen upload">
      <p class="hint">물체 하나가 크게 나온 사진이 잘 됩니다. 배경은 지워집니다.</p>
      <div class="photo" :class="{ empty: !photo }">
        <img v-if="photo" :src="photo.url" alt="고른 사진">
        <span v-else>사진을 고르면 여기에 보입니다</span>
      </div>

      <button v-if="photo" class="primary" :disabled="sending" @click="$emit('send')">
        {{ sending ? '올리는 중…' : '3D 만들기' }}
      </button>
      <div class="pair">
        <button :class="{ primary: !photo }" :disabled="sending" @click="gallery.click()">
          {{ photo ? '다른 사진' : '사진 고르기' }}
        </button>
        <button :disabled="sending" @click="camera.click()">카메라로 찍기</button>
      </div>
      <button class="soon" disabled>동영상 올리기 · 준비 중</button>

      <!-- capture opens the camera on a phone; a computer just shows the file picker -->
      <input ref="gallery" type="file" accept="image/*" hidden @change="picked">
      <input ref="camera" type="file" accept="image/*" capture="environment" hidden @change="picked">

      <ErrorNotice v-if="error" :message="error.message" />
    </section>
  `,
};
