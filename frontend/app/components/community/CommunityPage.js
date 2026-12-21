// 커뮤니티 (지시 18, 시안 F): reads the address and loads what it names. app.js shows this instead of the
// 올리기 → 기다리기 → 결과 screens while the address starts with #/community.
//   #/community            list (?tag= ?q= ?page= ?view=feed)
//   #/community/best       인기글 (추천 20개 이상)
//   #/community/<id>       one post
//   #/community/write      new post (?job=<id> attaches my result, ?edit=<id> changes a post)
import { reactive, watch, computed } from 'vue';
import * as community from '../../community-api.js';
import CommunityList, { listHref } from './CommunityList.js';
import CommunityPost from './CommunityPost.js';
import CommunityWrite from './CommunityWrite.js';
import Icon from '../Icon.js';

/** '#/community/12?view=feed' -> { name: 'post', id: '12', query } */
export function parseCommunity(hash) {
  const [path, search = ''] = hash.replace(/^#/, '').split('?');
  const query = new URLSearchParams(search);
  const m = path.match(/^\/community(?:\/([\w-]+))?\/?$/);
  if (!m) return null;
  const part = m[1] || '';
  if (part === 'write') return { name: 'write', job: query.get('job'), edit: query.get('edit') };
  if (part && part !== 'best') return { name: 'post', id: part };
  return { name: 'list', where: { tag: community.TAGS[query.get('tag')] ? query.get('tag') : '', best: part === 'best',
    q: query.get('q') || '', page: Math.max(1, parseInt(query.get('page'), 10) || 1), view: query.get('view') === 'feed' ? 'feed' : 'list' } };
}

export default {
  components: { CommunityList, CommunityPost, CommunityWrite, Icon },
  props: {
    hash: { type: String, required: true },
    theme: String,
    jobPicture: Function, // job id -> the picture of my result this page already has, or null
  },
  setup(props) {
    const where = computed(() => parseCommunity(props.hash) || { name: 'list', where: { tag: '', best: false, q: '', page: 1, view: 'list' } });
    const data = reactive({ list: null, popular: [], post: null, edit: null, error: '', example: false });
    let asked = 0; // a reply for an address the page already left is dropped

    async function load() {
      const w = where.value;
      const ticket = ++asked;
      data.error = '';
      try {
        if (w.name === 'list') {
          data.list = null;
          const [list, best] = await Promise.all([community.listPosts(w.where), community.listPosts({ best: true })]);
          if (ticket !== asked) return;
          data.list = list;
          data.popular = best.items.filter(p => p.model).slice(0, 10);
          data.example = list.example;
        } else if (w.name === 'post') {
          data.post = null;
          const post = await community.getPost(w.id);
          if (ticket !== asked) return;
          data.post = post;
          data.example = post.example;
        } else {
          data.edit = null;
          data.example = await community.isExample();
          if (w.edit) {
            const post = await community.getPost(w.edit);
            if (ticket !== asked) return;
            data.edit = post;
          }
        }
      } catch (error) {
        if (ticket === asked) data.error = error.message;
      }
    }
    watch(() => props.hash, load, { immediate: true });

    const posted = id => { location.hash = `#/community/${id}`; };
    const deleted = () => { location.hash = listHref(); };
    const title = computed(() => ({ list: where.value.where && where.value.where.best ? '인기글' : '커뮤니티', post: '커뮤니티', write: where.value.edit ? '글 고치기' : '글쓰기' }[where.value.name]));
    return { where, data, load, posted, deleted, title };
  },
  template: `
    <section class="screen community" :class="'c-' + where.name">
      <header class="c-head">
        <a v-if="where.name !== 'list'" class="round back" href="#/community" aria-label="목록으로"><Icon name="back" /></a>
        <h1>{{ title }}</h1>
        <span v-if="data.example" class="ex" title="서버에 커뮤니티가 아직 없어 예시 글을 보여 줍니다">예시</span>
        <span class="grow"></span>
        <a v-if="where.name !== 'write'" class="pill" href="#/community/write"><Icon name="pen" />글쓰기</a>
      </header>
      <p v-if="data.example && where.name === 'list'" class="ex-note">서버에 커뮤니티가 아직 열리지 않아 예시 글을 보여 드립니다. 글쓰기·추천·댓글은 보내지 않습니다.</p>
      <CommunityList v-if="where.name === 'list'" :where="where.where" :reply="data.list" :popular="data.popular" :error="data.error" :theme="theme" />
      <CommunityPost v-else-if="where.name === 'post'" :post="data.post" :error="data.error" :theme="theme" @changed="load" @deleted="deleted" />
      <template v-else>
        <p v-if="data.error" class="notice error" role="alert">{{ data.error }}</p>
        <CommunityWrite v-else-if="!where.edit || data.edit" :key="hash" :job="where.job" :job-picture="where.job && jobPicture ? jobPicture(where.job) : null"
          :edit="data.edit" :example="data.example" :theme="theme" @posted="posted" />
      </template>
    </section>
  `,
};
