// 지시 19-3: one line before the photo is sent, while the server cannot take it. app.js asks /api/v1/health (every
// 10 s while it is not ready, every 60 s once it is), so the line goes away by itself when the server is back.
// A status line, not an error: nothing has gone wrong for the person yet.
import Icon from './Icon.js';

export default {
  components: { Icon },
  props: { server: String }, // 'ok' | 'warming' | 'down' | 'unknown' (before the first answer)
  template: `
    <p class="server-note" role="status" aria-live="polite">
      <template v-if="server === 'down'"><span class="dot" aria-hidden="true"></span>
        <span><b>지금 서버가 꺼져 있어요.</b> 사진을 보내도 3D를 만들 수 없습니다. 서버가 켜지면 이 줄이 사라집니다.</span></template>
      <template v-else-if="server === 'warming'"><span class="dot warming" aria-hidden="true"></span>
        <span><b>서버가 켜지는 중이에요.</b> 모델을 올리는 데 몇 분 걸립니다. 준비되면 이 줄이 사라집니다.</span></template>
    </p>
  `,
};
