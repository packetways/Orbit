// 글쓰기 / 고치기 (시안 F). #/community/write, #/community/write?job=<id> (from ③ "커뮤니티에 올리기": my result is
// attached), #/community/write?edit=<id> (고치기: the post's password is asked again).
// On a computer a preview on the left shows how the post will look in the feed.
import { reactive, ref, computed, watch } from 'vue';
import * as community from '../../community-api.js';
import PostStage from './PostStage.js';
import Icon from '../Icon.js';

export default {
  components: { PostStage, Icon },
  props: {
    job: String,         // the job id to attach, or null
    jobPicture: String,  // the picture the model saw, when this page has it (③ came first), else null
    edit: Object,        // the post being changed (getPost reply), or null
    example: Boolean,    // the backend has no community yet: nothing is sent
    theme: String,
  },
  emits: ['posted'],
  setup(props, { emit }) {
    const form = reactive({ tag: props.job ? 'show' : 'ask', title: '', body: '', nickname: community.savedNick(), password: '' });
    watch(() => props.edit, p => { if (p) Object.assign(form, { tag: p.tag, title: p.title, body: p.body, nickname: p.nickname }); }, { immediate: true });
    const note = ref('');
    const sending = ref(false);
    const preview = computed(() => ({
      id: 0, tag: form.tag, title: form.title || '제목', body: form.body || '내용', nickname: form.nickname || '닉네임',
      created_at: new Date().toISOString(), views: 0, up: 0, down: 0, comment_count: 0, best: false,
      model: props.job ? { job_id: props.job, thumbnail_url: props.jobPicture, model_url: null } : (props.edit ? props.edit.model : null),
    }));
    async function submit() {
      note.value = '';
      if (!form.title.trim() || !form.body.trim() || !form.nickname.trim() || !form.password) {
        note.value = '제목, 내용, 닉네임, 비밀번호를 모두 적어 주세요.';
        return;
      }
      sending.value = true;
      try {
        const fields = { tag: form.tag, title: form.title.trim(), body: form.body.trim(), password: form.password };
        const post = props.edit
          ? await community.editPost(props.edit.id, fields)
          : await community.createPost({ ...fields, nickname: form.nickname.trim(), job_id: props.job || null });
        community.keepNick(form.nickname.trim());
        emit('posted', post.id);
      } catch (error) {
        note.value = error.status === 403 ? '비밀번호가 맞지 않습니다.' : error.message;
      } finally {
        sending.value = false;
        form.password = '';
      }
    }
    // the field hint and the button follow the 말머리 (design/sub-mockups 2): the button says what is sent
    const TITLE_HINT = { show: '무엇을 만들었나요?', tip: '어떤 팁인가요?', ask: '무엇이 궁금한가요?' };
    const SEND = { show: '자랑 올리기', tip: '팁 올리기', ask: '질문 올리기' };
    const titleHint = computed(() => TITLE_HINT[form.tag] || '');
    const sendLabel = computed(() => props.edit ? '고치기' : (SEND[form.tag] || '올리기'));
    return { TAGS: community.TAGS, form, note, sending, preview, submit, titleHint, sendLabel };
  },
  template: `
    <div class="community-write">
      <div class="preview" aria-hidden="true">
        <span class="cap">피드에 이렇게 보입니다</span>
        <div class="c-card"><div class="head"><span class="avatar">{{ preview.nickname.slice(0, 1) }}</span>
          <span class="who"><b>{{ preview.nickname }}</b><span>방금</span></span><span class="grow"></span><span class="tag">{{ TAGS[preview.tag] }}</span></div>
          <PostStage v-if="preview.model && preview.model.thumbnail_url" :post="preview" :theme="theme" :badge="false" />
          <div v-else-if="preview.model" class="post-stage pending"><Icon name="cube" /><span>내 3D</span></div>
          <PostStage v-else :post="preview" :theme="theme" />
          <div class="words"><h3>{{ preview.title }}</h3><p>{{ preview.body }}</p></div></div>
      </div>

      <form class="write" @submit.prevent="submit">
        <fieldset class="field tag-field"><legend>말머리</legend>
          <div class="segmented">
            <label v-for="(name, key) in TAGS" :key="key" :class="{ on: form.tag === key }">
              <input type="radio" name="tag" :value="key" v-model="form.tag" class="sr-only">{{ name }}</label>
          </div>
        </fieldset>
        <div class="field"><span class="field-head"><label for="w-title">제목</label>
            <span id="w-title-count" class="count">{{ form.title.length }}/60</span></span>
          <input id="w-title" v-model="form.title" maxlength="60" required :placeholder="titleHint" aria-describedby="w-title-count"></div>
        <div class="field"><span class="field-head"><label for="w-body">내용</label>
            <span id="w-body-count" class="count">{{ form.body.length }}/3000</span></span>
          <textarea id="w-body" v-model="form.body" rows="6" maxlength="3000" required aria-describedby="w-body-count"></textarea></div>
        <div v-if="job || (edit && edit.model)" class="field"><span>붙인 3D</span>
          <div class="attach">
            <PostStage v-if="preview.model.thumbnail_url" :post="preview" :theme="theme" :badge="false" />
            <span v-else class="post-stage pending"><Icon name="cube" /></span>
            <span><b>{{ job ? '내 결과 · 작업 ' + job.slice(0, 8) : '붙어 있는 3D' }}</b>
              <small class="muted">{{ job ? '결과 화면의 "커뮤니티에 올리기"에서 붙었습니다. 올린 3D는 1시간이 지나도 지워지지 않게 서버가 따로 보관합니다.' : '고칠 때는 3D를 바꾸지 않습니다.' }}</small></span>
          </div>
        </div>
        <div class="who-row">
          <label class="field"><span>닉네임</span><input v-model="form.nickname" maxlength="12" autocomplete="nickname" :readonly="!!edit" required placeholder="12자까지"></label>
          <label class="field"><span>비밀번호</span><input v-model="form.password" type="password" minlength="4" maxlength="32" autocomplete="off" required
            :placeholder="edit ? '처음 정한 비밀번호' : '4자 이상'"></label>
        </div>
        <p class="muted small"><Icon name="lock" /> 비밀번호는 글을 고치거나 지울 때만 씁니다. 이 브라우저에는 남기지 않습니다.</p>
        <p v-if="example" class="notice" role="status">예시 화면입니다. 서버에 커뮤니티가 열리기 전에는 글을 보내지 않습니다.</p>
        <p v-if="note" class="notice error" role="alert">{{ note }}</p>
        <button class="primary wide" type="submit" :disabled="sending || example">{{ sendLabel }}</button>
      </form>
    </div>
  `,
};
