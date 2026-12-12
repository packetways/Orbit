// Waiting: place in the queue, then the steps. A failed job stays on this screen with the backend's message.
import { computed } from 'vue';
import StageSteps from './StageSteps.js';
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
    const queue = computed(() => {
      const { queue_position: place, estimate_s: wait } = props.job;
      if (place == null) return null;
      return {
        place: place <= 1 ? '다음 차례' : `${place}번째`,
        wait: wait == null ? '' : wait < 60 ? `약 ${Math.max(1, Math.round(wait))}초 뒤 시작` : `약 ${Math.ceil(wait / 60)}분 뒤 시작`,
      };
    });
    return { failed, queue };
  },
  template: `
    <section class="screen progress">
      <div class="summary">
        <div class="thumb" :class="{ faded: failed }">
          <img v-if="photoUrl" :src="photoUrl" alt="올린 사진">
        </div>
        <div v-if="failed" class="muted">작업 {{ job.job_id }}</div>
        <div v-else-if="job.status === 'queued' && queue">
          <div class="muted">대기열</div>
          <div class="big">{{ queue.place }}</div>
          <div class="muted">{{ queue.wait }}</div>
        </div>
        <div v-else-if="job.status === 'running'">
          <div class="muted">처리 중</div>
          <div class="big">{{ job.elapsed_s != null ? job.elapsed_s.toFixed(0) + '초' : '' }}</div>
          <div class="muted">한 장에 보통 10~30초</div>
        </div>
        <div v-else class="muted">상태를 묻는 중…</div>
      </div>

      <template v-if="failed">
        <ErrorNotice :message="(job.error && job.error.message) || '3D를 만들지 못했습니다.'" />
        <button class="primary" @click="$emit('home')">다른 사진 올리기</button>
      </template>
      <template v-else>
        <StageSteps :stage="job.status === 'running' ? job.stage : null" />
        <p class="muted" aria-live="polite">
          {{ reconnecting ? '연결이 잠깐 끊겼습니다. 다시 묻는 중…' : '이 화면을 닫아도 서버는 계속 만듭니다.' }}
        </p>
      </template>
    </section>
  `,
};
