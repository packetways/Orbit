// 글 하나 (시안 F): A's page (the 3D big; on a computer the 3D on the left, the words and comments on the right) with
// C's big 추천 / 비추 buttons and 수정 / 삭제. #/community/<id>.
// No accounts (유동닉): a comment carries a nickname and a password; deleting asks the password again. The nickname
// is kept on this device, the password never. Words are shown as text only (Vue escapes them), never as HTML.
import { ref, reactive, computed } from 'vue';
import * as community from '../../community-api.js';
import PostStage from './PostStage.js';
import Icon from '../Icon.js';

export default {
  components: { PostStage, Icon },
  props: {
    post: Object,      // getPost reply, or null while loading
    error: String,
    theme: String,
  },
  emits: ['changed', 'deleted'],
  setup(props, { emit }) {
    const note = ref('');           // what happened to the last button pressed (blocked in example mode, wrong password…)
    const sending = ref(false);
    const form = reactive({ nickname: community.savedNick(), password: '', body: '', parent: null });
    const owner = reactive({ open: '', password: '' }); // '' | 'delete': the password row under the post
    const remove = reactive({ id: null, password: '' }); // a comment being deleted
    const voted = computed(() => props.post ? community.votedOn(props.post.id) : 0);
    const counts = reactive({ up: null, down: null });

    const fail = error => { note.value = error.message; };

    async function vote(value) {
      note.value = '';
      try {
        const reply = await community.vote(props.post.id, value);
        counts.up = reply.up; counts.down = reply.down;
      } catch (error) {
        fail(error.code === 'already_voted' ? { message: '이 글에는 이미 추천이나 비추천을 했습니다.' } : error);
      }
    }
    async function comment() {
      note.value = '';
      if (!form.nickname.trim() || !form.password || !form.body.trim()) { note.value = '닉네임, 비밀번호, 댓글을 모두 적어 주세요.'; return; }
      sending.value = true;
      try {
        await community.addComment(props.post.id, { nickname: form.nickname.trim(), password: form.password, body: form.body.trim(),
          parent_id: form.parent });
        community.keepNick(form.nickname.trim());
        form.body = ''; form.password = ''; form.parent = null;
        emit('changed');
      } catch (error) { fail(error); } finally { sending.value = false; }
    }
    async function deletePost() {
      note.value = '';
      try {
        await community.deletePost(props.post.id, owner.password);
        emit('deleted');
      } catch (error) {
        fail(error.status === 403 ? { message: '비밀번호가 맞지 않습니다.' } : error);
      } finally { owner.password = ''; }
    }
    async function deleteComment() {
      note.value = '';
      try {
        await community.deleteComment(remove.id, remove.password);
        remove.id = null;
        emit('changed');
      } catch (error) {
        fail(error.status === 403 ? { message: '비밀번호가 맞지 않습니다.' } : error);
      } finally { remove.password = ''; }
    }
    const replyTo = c => { form.parent = c.id; note.value = ''; };
    const parentName = computed(() => {
      if (!form.parent || !props.post) return '';
      const c = props.post.comments.find(x => x.id === form.parent);
      return c ? c.nickname : '';
    });
    async function share() {
      const url = location.href;
      try {
        if (navigator.share) await navigator.share({ title: props.post.title, url });
        else { await navigator.clipboard.writeText(url); note.value = '주소를 복사했습니다.'; }
      } catch { /* closed the share sheet */ }
    }
    return { TAGS: community.TAGS, ago: community.ago, note, sending, form, owner, remove, voted, counts,
      vote, comment, deletePost, deleteComment, replyTo, parentName, share };
  },
  template: `
    <div class="community-post">
      <p v-if="error" class="notice error" role="alert">{{ error }} <a href="#/community">목록으로</a></p>
      <p v-else-if="!post" class="muted c-loading">불러오는 중…</p>
      <article v-else class="post">
        <PostStage class="post-3d" :post="post" :theme="theme" big />
        <div class="side">
          <div class="body">
            <div class="meta"><span class="tag">{{ TAGS[post.tag] }}</span><span v-if="post.best" class="hot"><Icon name="flame" />인기글</span>
              <b>{{ post.nickname }}</b><span>{{ ago(post.created_at) }}</span><span>조회 <span class="num">{{ post.views }}</span></span></div>
            <h2>{{ post.title }}</h2>
            <p class="text">{{ post.body }}</p>
            <div class="votes">
              <button class="vote up" :class="{ on: voted === 1 }" type="button" @click="vote(1)" :aria-pressed="voted === 1" :disabled="post.example">
                <Icon name="up" />추천 <b class="num">{{ counts.up ?? post.up }}</b></button>
              <button class="vote" :class="{ on: voted === -1 }" type="button" @click="vote(-1)" :aria-pressed="voted === -1" :disabled="post.example">
                <Icon name="down" />비추 <b class="num">{{ counts.down ?? post.down }}</b></button>
            </div>
            <div class="owner">
              <button class="plain" type="button" @click="share"><Icon name="share" />공유</button><span class="grow"></span>
              <a class="plain" :href="'#/community/write?edit=' + post.id"><Icon name="edit" />수정</a>
              <button class="plain" type="button" :aria-expanded="owner.open === 'delete'" @click="owner.open = owner.open === 'delete' ? '' : 'delete'"><Icon name="trash" />삭제</button>
            </div>
            <form v-if="owner.open === 'delete'" class="pw-row" @submit.prevent="deletePost">
              <label class="sr-only" for="del-pw">글 비밀번호</label>
              <input id="del-pw" v-model="owner.password" type="password" placeholder="글을 쓸 때 정한 비밀번호" autocomplete="off" required>
              <button class="danger" type="submit">지우기</button>
            </form>
            <p v-if="note" class="notice" role="status">{{ note }}</p>
          </div>

          <section class="comments" aria-labelledby="cm-h">
            <h3 id="cm-h">댓글 <span class="num">{{ post.comment_count }}</span></h3>
            <p v-if="!post.comments.length" class="muted">아직 댓글이 없습니다.</p>
            <ul>
              <li v-for="c in post.comments" :key="c.id" class="comment">
                <p v-if="c.deleted" class="muted">지운 댓글입니다.</p>
                <template v-else>
                <div class="who"><b>{{ c.nickname }}</b><span v-if="c.is_author" class="me">글쓴이</span><span class="muted">{{ ago(c.created_at) }}</span></div>
                <p>{{ c.body }}</p>
                </template>
                <div v-if="!c.deleted" class="acts"><button type="button" @click="replyTo(c)">답글</button><button type="button" @click="remove.id = c.id">삭제</button></div>
                <form v-if="remove.id === c.id" class="pw-row" @submit.prevent="deleteComment">
                  <label class="sr-only" :for="'cdel-' + c.id">댓글 비밀번호</label>
                  <input :id="'cdel-' + c.id" v-model="remove.password" type="password" placeholder="댓글 비밀번호" autocomplete="off" required>
                  <button class="danger" type="submit">지우기</button>
                </form>
                <ul v-if="c.replies.length" class="replies">
                  <li v-for="r in c.replies" :key="r.id" class="comment">
                    <div class="who"><b>{{ r.nickname }}</b><span v-if="r.is_author" class="me">글쓴이</span><span class="muted">{{ ago(r.created_at) }}</span></div>
                    <p>{{ r.body }}</p>
                    <div class="acts"><button type="button" @click="remove.id = r.id">삭제</button></div>
                    <form v-if="remove.id === r.id" class="pw-row" @submit.prevent="deleteComment">
                      <label class="sr-only" :for="'cdel-' + r.id">댓글 비밀번호</label>
                      <input :id="'cdel-' + r.id" v-model="remove.password" type="password" placeholder="댓글 비밀번호" autocomplete="off" required>
                      <button class="danger" type="submit">지우기</button>
                    </form>
                  </li>
                </ul>
              </li>
            </ul>

            <form class="compose" @submit.prevent="comment">
              <p v-if="parentName" class="replying">{{ parentName }} 님에게 답글 · <button type="button" class="link" @click="form.parent = null">취소</button></p>
              <div class="who-row">
                <label><span class="sr-only">닉네임</span><input v-model="form.nickname" maxlength="12" placeholder="닉네임" autocomplete="nickname"></label>
                <label><span class="sr-only">비밀번호</span><input v-model="form.password" type="password" minlength="4" maxlength="32" placeholder="비밀번호 (지울 때)" autocomplete="off"></label>
              </div>
              <div class="send">
                <label><span class="sr-only">댓글</span><input v-model="form.body" maxlength="500" placeholder="댓글을 남겨 주세요"></label>
                <button class="primary" type="submit" :disabled="sending || post.example">등록</button>
              </div>
              <p v-if="post.example" class="muted small">예시 화면이라 추천과 댓글은 보내지 않습니다.</p>
            </form>
          </section>
        </div>
      </article>
    </div>
  `,
};
