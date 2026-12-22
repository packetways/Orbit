// Waiting: the photo with a scan line, place in the queue or seconds so far, then the steps.
// A failed job stays on this screen with the backend's message.
import { computed } from 'vue';
import { MODE } from '../api.js';
import StageSteps, { PHOTO_STAGES, VIDEO_STAGES } from './StageSteps.js';
import ErrorNotice from './ErrorNotice.js';

// Seconds one photo takes on the server's GPU, by mode. 12/21, 10 people at once (100 jobs): 6.42–6.67 s a photo in the
// fast mode, and the n-th in line started after about n × 6.5 s. 7 rounds that up, so the wait shown is rarely too short.
// The server's own estimate_s counts 10 s a place; it is used only where we have no measured number (quality, video).
export const SECONDS_PER_PHOTO = { fast: 7 };
const TYPICAL = { fast: '6~8초' }; // what one photo takes once it is its turn
// A video, measured 12/22 on an RTX 5060 Ti (71 s of drone video, 235 frames): cameras 2 min 19 s, then training
// 2 min 18 s (7,000 steps) or 13 min 2 s (30,000). Narrow it down once the server's own steps are set.
const TYPICAL_VIDEO = '5~15분';

export default {
  components: { StageSteps, ErrorNotice },
  props: {
    job: { type: Object, required: true }, // the last status reply; status 'unknown' until the first one
    photoUrl: String,                      // the photo (or video) picked on this page, if it was not reloaded
    isVideo: Boolean,                      // what was picked is a video
    reconnecting: Boolean,
  },
  emits: ['home'],
  setup(props) {
    const failed = computed(() => props.job.status === 'failed');
    const running = computed(() => props.job.status === 'running');
    const video = computed(() => props.job.kind === 'video' || props.isVideo);
    // 404: this browser cannot open the job, or the server already removed it (results are kept 1 hour)
    const missing = computed(() => failed.value && props.job.error && props.job.error.code === 'not_found');
    const perPhoto = computed(() => video.value ? null : SECONDS_PER_PHOTO[MODE]);
    const queue = computed(() => {
      const { queue_position: place, estimate_s: estimate } = props.job;
      if (place == null) return null;
      // place 1 = next: it starts when the job on the GPU now is done, at most one photo's time
      const wait = perPhoto.value ? place * perPhoto.value : estimate;
      return {
        number: place <= 1 ? '다음' : String(place),
        unit: place <= 1 ? '차례' : '번째',
        wait: wait == null ? '' : wait < 60 ? `약 ${Math.max(1, Math.round(wait))}초 뒤 시작` : `약 ${Math.ceil(wait / 60)}분 뒤 시작`,
      };
    });
    const stages = computed(() => video.value ? VIDEO_STAGES : PHOTO_STAGES);
    // seconds for a photo ("07" 초); a video goes past a minute ("12" 분 05초)
    const elapsed = computed(() => {
      const s = Math.floor(props.job.elapsed_s || 0);
      const two = n => String(n).padStart(2, '0');
      return video.value && s >= 60 ? { number: String(Math.floor(s / 60)), unit: `분 ${two(s % 60)}초` } : { number: two(s), unit: '초' };
    });
    const chip = computed(() => {
      if (missing.value) return '찾지 못함';
      if (failed.value) return '만들지 못함';
      if (props.job.status === 'queued') return '차례 기다리는 중';
      const i = stages.value.findIndex(s => s.key === props.job.stage);
      if (running.value) return i >= 0 ? `${stages.value[i].label} ${i + 1}/${stages.value.length}` : '만드는 중';
      return '연결하는 중';
    });
    const typical = computed(() => video.value ? TYPICAL_VIDEO : TYPICAL[MODE] || '10~30초');
    return { failed, running, video, missing, queue, stages, elapsed, chip, typical };
  },
  template: `
    <section class="screen progress">
      <h2 class="ptitle">{{ missing ? '결과를 찾지 못했습니다' : failed ? '만들지 못했습니다' : '3D 만드는 중' }}</h2>

      <div class="scan" :class="{ failed }">
        <!-- .scan-photo lets a look keep the passing light on the photo itself (showcase.css); app.css lays it flat -->
        <div class="scan-photo">
          <video v-if="photoUrl && isVideo" :src="photoUrl" muted playsinline loop autoplay aria-label="올린 동영상"></video>
          <img v-else-if="photoUrl" :src="photoUrl" alt="올린 사진">
          <div v-else class="scan-empty">올린 {{ video ? '동영상' : '사진' }}은 그 기기에서만 보입니다</div>
          <div v-if="!failed" class="sweep"><div class="band"></div><div class="line"></div></div>
        </div>
        <span class="chip"><i class="dot"></i>{{ chip }}</span>
      </div>

      <div class="status">
        <template v-if="failed">
          <ErrorNotice :message="(job.error && job.error.message) || '3D를 만들지 못했습니다.'" />
          <p v-if="missing" class="muted">결과는 올린 브라우저에서만 열리고, 완료 1시간 뒤 서버에서 지워집니다.
            시간이 지났거나 다른 브라우저·기기에서 연 주소라면 다시 올려 주세요.</p>
          <p class="muted num">작업 {{ job.job_id }}</p>
          <button class="primary" @click="$emit('home')">새로 만들기</button>
        </template>
        <template v-else>
          <div v-if="job.status === 'queued' && queue" class="numrow">
            <div><p class="label">대기열</p><div class="bignum">{{ queue.number }}<small>{{ queue.unit }}</small></div></div>
            <div class="typical">{{ queue.wait }}</div>
          </div>
          <div v-else-if="running" class="numrow">
            <div><p class="label">지난 시간</p><div class="bignum">{{ elapsed.number }}<small>{{ elapsed.unit }}</small></div></div>
            <div class="typical">보통<b>{{ typical }}</b></div>
          </div>
          <p v-else class="muted">상태를 묻는 중…</p>
          <StageSteps :stages="stages" :stage="running ? job.stage : null" />
          <p class="muted" aria-live="polite">
            {{ reconnecting ? '연결이 잠깐 끊겼습니다. 다시 묻는 중…' : '창을 닫아도 서버는 계속 만듭니다. 이 주소로 돌아오면 이어서 봅니다.' }}
          </p>
          <button class="link" @click="$emit('home')">새로 만들기</button>
        </template>
      </div>
    </section>
  `,
};
