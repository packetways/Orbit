// The 3D of a community post (지시 18): the lit box with what the post carries.
// - a real post with a 3D file, opened big (the post page): the Gaussian viewer (ViewerPane), the same as ③
// - a picture of it (list, feed, thumbnails, and the example posts): the picture on the lit box
// - the example scooter: the showcase's 18 frames, turned by dragging (as on the first screen)
// - no 3D (a question or a tip): the title on the plain box
import { computed, ref, watch, onBeforeUnmount } from 'vue';
import { fileUrl } from '../../api.js';
import ViewerPane from '../ViewerPane.js';
import Icon from '../Icon.js';
import { TAGS } from '../../community-api.js';

const TURN = /media\/showcase\/turn-\d+\.jpg$/;
/** Example pictures come from the showcase; in the dark look use their dark copies (media/showcase/dark/). */
export function picture(url, theme) {
  if (!url) return null;
  if (theme === 'dark' && /^media\/showcase\/[^/]+\.jpg$/.test(url)) return url.replace('media/showcase/', 'media/showcase/dark/');
  return fileUrl(url);
}

export default {
  components: { ViewerPane, Icon },
  props: {
    post: { type: Object, required: true },
    theme: String,
    big: Boolean,        // the post page: the real 3D when there is one
    badge: { type: Boolean, default: true },
  },
  setup(props) {
    const model = computed(() => props.post.model);
    const live = computed(() => props.big && model.value && model.value.model_url);
    const turns = computed(() => !!(model.value && model.value.thumbnail_url && TURN.test(model.value.thumbnail_url)));
    const frame = ref(4);
    const src = computed(() => {
      if (!model.value) return null;
      if (turns.value) return picture(`media/showcase/turn-${String(((frame.value % 18) + 18) % 18).padStart(2, '0')}.jpg`, props.theme);
      return picture(model.value.thumbnail_url, props.theme);
    });
    // preload the frames once, so a drag does not wait for the network
    watch([turns, () => props.theme], ([on]) => {
      if (!on) return;
      for (let k = 0; k < 18; k++) new Image().src = picture(`media/showcase/turn-${String(k).padStart(2, '0')}.jpg`, props.theme);
    }, { immediate: true });
    let x0 = null, f0 = 0;
    const down = e => { if (!turns.value) return; x0 = e.clientX; f0 = frame.value; e.currentTarget.setPointerCapture(e.pointerId); };
    const move = e => { if (x0 !== null) frame.value = f0 - Math.round((e.clientX - x0) / 14); };
    const up = () => { x0 = null; };
    const key = e => {
      if (!turns.value) return;
      if (e.key === 'ArrowLeft') { frame.value += 1; e.preventDefault(); }
      if (e.key === 'ArrowRight') { frame.value -= 1; e.preventDefault(); }
    };
    onBeforeUnmount(up);
    return { model, live, turns, src, down, move, up, key, fileUrl, TAGS };
  },
  template: `
    <ViewerPane v-if="live" class="post-stage live" :model="fileUrl(model.model_url)" :camera="model.camera_url ? fileUrl(model.camera_url) : null"
      :label="post.title" :intro="null" />
    <div v-else-if="model" class="post-stage" :class="{ turns }" :tabindex="turns ? 0 : null"
      :role="turns ? 'img' : null" :aria-label="turns ? post.title + ', 끌거나 좌우 화살표로 돌리기' : null"
      @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="up" @keydown="key">
      <img :src="src" :alt="turns ? '' : post.title + '의 3D 결과'" draggable="false" loading="lazy">
      <span v-if="badge" class="chip3d"><Icon :name="turns ? 'rotate' : 'cube'" />{{ turns ? '끌어서 돌리기' : '3D' }}</span>
    </div>
    <div v-else class="post-stage text"><span class="tag">{{ TAGS[post.tag] }}</span><p>{{ post.title }}</p></div>
  `,
};
