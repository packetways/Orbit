// The first screen as a product page, after apple.com's (보고 49 tried it as ?try=showcase; the default since 12/14, 보고 52).
// What was taken from there is the way, not the things: a product name over a big short headline that ends in a full
// stop, two pill buttons, one big object photographed on light grey with a soft shadow, a row of rounded cards that
// slide sideways with a pill of dots under them, small grey notes at the end. Every picture here is our own: renders
// of our own 3D results (media/showcase/, made with gsplat from idol-sdk's demo photos); no picture, font or icon of
// theirs is used.
// Shown by UploadScreen until a photo is picked; showcase.css dresses it.
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import Icon from './Icon.js';
import ServerNote from './ServerNote.js';
import { listPosts } from '../community-api.js';
import { picture } from './community/PostStage.js';

// turn-00 … turn-17: one full turn, 20° apart (frame 0 = the front three-quarter). 18, not 36, to spare a phone's data:
// about 0.5 MB for the turn instead of 1 MB (12/14, 보고 52).
const FRAMES = 18;
// The renders are on the light grey. In the dark look the same pictures with a dark ground are used (media/showcase/dark/,
// made from these by tools/make_dark_showcase.py, 12/21), so the first screen is not a big light panel.
const folder = theme => theme === 'dark' ? 'media/showcase/dark/' : 'media/showcase/';
const frameUrl = (k, theme) => `${folder(theme)}turn-${String(k).padStart(2, '0')}.jpg`;
const TURN_MS = 2600;                   // the one turn it makes by itself once every frame is in

const CARDS = [
  { id: 'fig-alien', name: '외계인 피규어.', line: '앞에서 찍은 사진 한 장이면 됩니다.' },
  { id: 'food-strawberry', name: '딸기.', line: '씨가 박힌 겉면까지 살아 있습니다.' },
  { id: 'fur-egg-chair', name: '에그 체어.', line: '사진에 안 보이던 뒤쪽까지 채웁니다.' },
  { id: 'nb-boombox', name: '카세트 라디오.', line: '각진 모서리와 손잡이도 그대로.' },
  { id: 'obj-perfume', name: '향수병.', line: '비치는 유리와 술 장식까지.' },
];

export default {
  components: { Icon, ServerNote },
  props: {
    sending: Boolean,
    dragging: Boolean,   // a photo is held over the page (UploadScreen): it will be picked when dropped
    videoOpen: Boolean,  // the server takes videos now: a third button
    server: String,      // 지시 19-3: a line above the buttons while the server cannot take a photo
    theme: { type: String, default: 'light' }, // the look in use: which set of pictures to show
  },
  emits: ['gallery', 'camera', 'video'],
  setup(props) {
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // ---- the turning object: 18 photos of one 3D result, drawn on a canvas; drag (or ← →) turns it ----
    const canvas = ref(null);
    const images = [];
    let frame = 0, drawn = -1, raf = 0, touched = false;

    function draw(k) {
      frame = ((k % FRAMES) + FRAMES) % FRAMES;
      const im = images[frame], c = canvas.value;
      if (!c || !im || !im.complete || !im.naturalWidth || drawn === frame) return;
      if (c.width !== im.naturalWidth) { c.width = im.naturalWidth; c.height = im.naturalHeight; }
      c.getContext('2d').drawImage(im, 0, 0);
      drawn = frame;
    }
    function load(k) {
      const im = new Image();
      im.decoding = 'async';
      im.src = frameUrl(k, props.theme);
      images[k] = im;
      return im.decode().catch(() => {}).then(() => { if (k === frame) { drawn = -1; draw(frame); } });
    }
    /** Once, when every frame is in: one turn, slow at both ends, back to the front. Not after a hand has turned it. */
    function turnOnce() {
      if (calm || touched) return;
      const start = performance.now();
      const step = now => {
        const t = Math.min(1, (now - start) / TURN_MS);
        const eased = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
        draw(Math.round(eased * FRAMES));
        if (t < 1 && !touched) raf = requestAnimationFrame(step);
      };
      raf = requestAnimationFrame(step);
    }

    let dragFrom = null;
    function down(event) {
      touched = true; cancelAnimationFrame(raf);
      dragFrom = { x: event.clientX, frame, width: event.currentTarget.clientWidth };
      try { event.currentTarget.setPointerCapture(event.pointerId); } catch (e) { /* a pointer that is already gone */ }
    }
    function move(event) {
      if (!dragFrom) return;
      // one full turn for a drag across the picture's width; dragging right turns the front to the right
      const per = dragFrom.width / FRAMES;
      draw(dragFrom.frame + Math.round((event.clientX - dragFrom.x) / per));
    }
    function up() { dragFrom = null; }
    function key(event) {
      const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!by) return;
      event.preventDefault(); touched = true; cancelAnimationFrame(raf);
      draw(frame + by);
    }

    // ---- the cards: slide sideways (scroll snap); the dots say which one is in front and go to one ----
    const track = ref(null);
    const at = ref(0);
    function scrolled() {
      const t = track.value; if (!t || !t.children.length) return;
      const step = t.children[1] ? t.children[1].offsetLeft - t.children[0].offsetLeft : t.clientWidth;
      at.value = Math.max(0, Math.min(CARDS.length - 1, Math.round(t.scrollLeft / step)));
    }
    function go(i) {
      const t = track.value; if (!t) return;
      i = Math.max(0, Math.min(CARDS.length - 1, i));
      t.scrollTo({ left: t.children[i].offsetLeft - t.children[0].offsetLeft, behavior: calm ? 'auto' : 'smooth' });
    }

    onMounted(() => {
      load(0).then(() => {
        const rest = [];
        for (let k = 1; k < FRAMES; k++) rest.push(load(k));
        Promise.all(rest).then(turnOnce);
      });
    });
    // the look changed in the settings: the same frame from the other set, then the rest
    watch(() => props.theme, () => {
      load(frame).then(() => { for (let k = 0; k < FRAMES; k++) if (k !== frame) load(k); });
    });
    onBeforeUnmount(() => cancelAnimationFrame(raf));

    // 지시 18: a few popular 3D posts under the examples (example posts until the backend has a community)
    const popular = ref([]);
    onMounted(() => {
      listPosts({ best: true }).then(r => { popular.value = r.items.filter(p => p.model && p.model.thumbnail_url).slice(0, 6); }, () => {});
    });

    return { folder, cards: CARDS, canvas, down, move, up, key, track, at, scrolled, go, popular, picture };
  },
  template: `
    <div class="showcase-page">
      <div class="hero" :class="{ dragging }">
        <div class="hero-words">
          <p class="product">IDOL 3D</p>
          <!-- 지시 20: both only while the server takes videos; else the photo's words, true today, and "곧" -->
          <h2>{{ videoOpen ? '사진도 동영상도,' : '사진 한 장이면,' }}<br>3D.</h2>
          <p v-if="videoOpen" class="sub">물체 사진이나 1분 안쪽 동영상을 올리면, 손으로 돌려 볼 수 있는 3D가 됩니다.</p>
          <p v-else class="sub">물체 사진 하나를 올리면, 손으로 돌려 볼 수 있는 3D가 됩니다. 동영상은 곧 됩니다.</p>
          <ServerNote v-if="server === 'down' || server === 'warming'" :server="server" />
          <div class="ctas">
            <button class="pill" :disabled="sending" @click="$emit('gallery')">사진 고르기</button>
            <button class="pill line touch-only" :disabled="sending" @click="$emit('camera')">카메라로 찍기</button>
            <button v-if="videoOpen" class="pill line" :disabled="sending" @click="$emit('video')">동영상 올리기</button>
            <button class="pill line mouse-only" @click="$refs.more.scrollIntoView({ behavior: 'smooth', block: 'start' })">예시 보기</button>
          </div>
          <!-- what makes a good photo, right under the button that picks one (it was only in the notes at the bottom) -->
          <ul class="photo-tips" aria-label="잘 되는 사진">
            <li>물체 하나가 크게</li><li>단순한 배경</li><li>정면에서</li><li v-if="videoOpen" class="film">동영상은 둘레를 천천히 한 바퀴</li>
          </ul>
          <p class="drop-hint mouse-only">{{ videoOpen ? '사진이나 동영상을' : '사진을' }} 이 화면에 끌어다 놓아도 됩니다.</p>
        </div>
        <div class="hero-media">
          <canvas ref="canvas" class="turn" width="840" height="655" tabindex="0" role="img"
            aria-label="민트색 스쿠터 3D. 끌거나 왼쪽, 오른쪽 화살표 키로 돌려 볼 수 있습니다"
            @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="up" @keydown="key"></canvas>
          <p class="turn-hint">끌어서 돌려 보세요.</p>
        </div>
        <div v-if="dragging" class="drop-veil"><span>{{ videoOpen ? '놓으면 이 파일을 고릅니다.' : '놓으면 이 사진을 고릅니다.' }}</span></div>
      </div>

      <section ref="more" class="highlights" aria-labelledby="highlights-title">
        <h3 id="highlights-title">한 장이면 이렇게 됩니다.</h3>
        <div ref="track" class="cards" @scroll.passive="scrolled">
          <figure v-for="c in cards" :key="c.id" class="card">
            <figcaption><b>{{ c.name }}</b> {{ c.line }}</figcaption>
            <img class="shot" :src="folder(theme) + 'card-' + c.id + '.jpg'" alt="" loading="lazy" width="720" height="720">
            <span class="was">
              <img :src="'media/showcase/photo-' + c.id + '.jpg'" alt="" loading="lazy" width="240" height="240">
              <small>올린 사진</small>
            </span>
          </figure>
        </div>
        <!-- one capsule: back, the dots, next, on a phone too (design/sub-mockups 3); the line below says where -->
        <div class="gallery-nav">
          <div class="capsule">
            <button class="paddle" aria-label="이전 예시" :disabled="at === 0" @click="go(at - 1)"><Icon name="back" /></button>
            <div class="dots" role="group" aria-label="예시 고르기">
              <button v-for="(c, i) in cards" :key="c.id" :class="{ on: at === i }" :aria-label="c.name"
                :aria-current="at === i ? 'true' : null" @click="go(i)"></button>
            </div>
            <button class="paddle next" aria-label="다음 예시" :disabled="at === cards.length - 1" @click="go(at + 1)"><Icon name="back" /></button>
          </div>
          <p class="gallery-count" aria-live="polite">{{ at + 1 }} / {{ cards.length }} · {{ cards[at].name.replace(/\.$/, '') }}</p>
        </div>
      </section>

      <!-- 지시 18: the way from the first screen to the community and to 작동 원리 -->
      <section class="community-band" aria-labelledby="cb-title">
        <div class="cb-words">
          <h3 id="cb-title">다른 사람이 만든 3D도 보세요.</h3>
          <p>커뮤니티에서 결과를 자랑하고, 촬영 팁을 나누고, 궁금한 것을 물어볼 수 있습니다. 로그인 없이 닉네임으로 씁니다.</p>
          <div class="ctas">
            <a class="pill" href="#/community">커뮤니티 둘러보기</a>
            <a class="pill line" href="#/about">작동 원리 보기</a>
          </div>
        </div>
        <ol v-if="popular.length" class="cb-ring" aria-label="지금 인기 3D">
          <li v-for="p in popular" :key="p.id"><a :href="'#/community/' + p.id" :aria-label="p.title">
            <img :src="picture(p.model.thumbnail_url, theme)" alt="" loading="lazy" width="96" height="96">
            <span>{{ p.nickname }}</span></a></li>
        </ol>
      </section>

      <p class="notes">예시는 Idol의 공개 데모 사진으로 만든 결과입니다. 결과는 사진마다 다릅니다.
        물체 하나가 크게 나온 사진이 잘 되고, 배경은 지워집니다.</p>
    </div>
  `,
};
