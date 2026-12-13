// Waiting: the photo with a scan line, place in the queue or seconds so far, then the steps.
// A failed job stays on this screen with the backend's message.
import { computed } from 'vue';
import StageSteps, { PHOTO_STAGES } from './StageSteps.js';
import ErrorNotice from './ErrorNotice.js';

export default {
  components: { StageSteps, ErrorNotice },
  props: {
    job: { type: Object, required: true }, // the last status reply; status 'unknown' until the first one
    photoUrl: String,                      // the photo picked on this page, if it was not reloaded
    reconnecting: Boolean,
  },
  emits: ['home'],
  setup(props) {
    const failed = computed(() => props.job.status === 'failed');
    const running = computed(() => props.job.status === 'running');
    const queue = computed(() => {
      const { queue_position: place, estimate_s: wait } = props.job;
      if (place == null) return null;
      return {
        number: place <= 1 ? '다음' : String(place),
        unit: place <= 1 ? '차례' : '번째',
        wait: wait == null ? '' : wait < 60 ? `약 ${Math.max(1, Math.round(wait))}초 뒤 시작` : `약 ${Math.ceil(wait / 60)}분 뒤 시작`,
      };
    });
    const seconds = computed(() => {
      const s = props.job.elapsed_s;
      return s == null ? '00' : String(Math.floor(s)).padStart(2, '0');
    });
    const chip = computed(() => {
      if (failed.value) return '만들지 못함';
      if (props.job.status === 'queued') return '차례 기다리는 중';
      const i = PHOTO_STAGES.findIndex(s => s.key === props.job.stage);
      return running.value && i >= 0 ? `${PHOTO_STAGES[i].label} ${i + 1}/${PHOTO_STAGES.length}` : '연결하는 중';
    });
    return { failed, running, queue, seconds, chip };
  },
  template: `
    <section class="screen progress">
      <h2 class="ptitle">{{ failed ? '만들지 못했습니다' : '3D 만드는 중' }}</h2>

      <div class="scan" :class="{ failed }">
        <!-- .scan-photo lets a look keep the passing light on the photo itself (showcase.css); app.css lays it flat -->
        <div class="scan-photo">
          <img v-if="photoUrl" :src="photoUrl" alt="올린 사진">
          <div v-else class="scan-empty">올린 사진은 그 기기에서만 보입니다</div>
          <div v-if="!failed" class="sweep"><div class="band"></div><div class="line"></div></div>
        </div>
        <span class="chip"><i class="dot"></i>{{ chip }}</span>
      </div>

      <div class="status">
        <template v-if="failed">
          <ErrorNotice :message="(job.error && job.error.message) || '3D를 만들지 못했습니다.'" />
          <p class="muted num">작업 {{ job.job_id }}</p>
          <button class="primary" @click="$emit('home')">새 사진 올리기</button>
        </template>
        <template v-else>
          <div v-if="job.status === 'queued' && queue" class="numrow">
            <div><p class="label">대기열</p><div class="bignum">{{ queue.number }}<small>{{ queue.unit }}</small></div></div>
            <div class="typical">{{ queue.wait }}</div>
          </div>
          <div v-else-if="running" class="numrow">
            <div><p class="label">지난 시간</p><div class="bignum">{{ seconds }}<small>초</small></div></div>
            <div class="typical">보통<b>10~30초</b></div>
          </div>
          <p v-else class="muted">상태를 묻는 중…</p>
          <StageSteps :stage="running ? job.stage : null" />
          <p class="muted" aria-live="polite">
            {{ reconnecting ? '연결이 잠깐 끊겼습니다. 다시 묻는 중…' : '창을 닫아도 서버는 계속 만듭니다. 이 주소로 돌아오면 이어서 봅니다.' }}
          </p>
          <button class="link" @click="$emit('home')">새 사진 올리기</button>
        </template>
      </div>
    </section>
  `,
};
