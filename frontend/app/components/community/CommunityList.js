// 커뮤니티 목록 (시안 F, 12/21): C's board (인기 3D 줄, 말머리, 검색, 글 목록, 쪽 번호) with a "목록 / 피드" switch to
// A's big cards. #/community, #/community/best; ?tag= ?q= ?page= ?view=feed in the address, so a reload keeps them.
import { ref, computed, watch } from 'vue';
import { TAGS, ago } from '../../community-api.js';
import PostStage from './PostStage.js';
import Icon from '../Icon.js';

/** The address of a list view */
export function listHref({ tag = '', best = false, q = '', page = 1, view = 'list' } = {}) {
  const query = new URLSearchParams();
  if (tag) query.set('tag', tag);
  if (q) query.set('q', q);
  if (page > 1) query.set('page', String(page));
  if (view === 'feed') query.set('view', 'feed');
  const s = query.toString();
  return `#/community${best ? '/best' : ''}${s ? '?' + s : ''}`;
}

export default {
  components: { PostStage, Icon },
  props: {
    where: { type: Object, required: true },  // { tag, best, q, page, view }
    reply: Object,                            // listPosts reply, or null while loading
    popular: Array,                           // posts for the 인기 3D row
    error: String,
    theme: String,
  },
  setup(props) {
    const query = ref(props.where.q || '');
    watch(() => props.where.q, q => { query.value = q || ''; });
    const tabs = computed(() => [
      { key: 'all', name: '전체', href: listHref({ view: props.where.view }), on: !props.where.tag && !props.where.best },
      { key: 'best', name: '인기', href: listHref({ best: true, view: props.where.view }), on: props.where.best },
      ...Object.entries(TAGS).map(([key, name]) => ({ key, name, href: listHref({ tag: key, view: props.where.view }), on: props.where.tag === key })),
    ]);
    const viewHref = view => listHref({ ...props.where, page: 1, view });
    const pages = computed(() => {
      if (!props.reply) return [];
      const n = Math.max(1, Math.ceil(props.reply.total / props.reply.page_size));
      return Array.from({ length: n }, (_, i) => i + 1);
    });
    function search() {
      location.hash = listHref({ ...props.where, q: query.value.trim(), page: 1 });
    }
    return { TAGS, ago, tabs, viewHref, pages, query, search, listHref };
  },
  template: `
    <div class="community-list">
      <section v-if="popular && popular.length" class="ring" aria-labelledby="ring-h">
        <h2 id="ring-h"><Icon name="flame" />지금 인기 3D</h2>
        <ol>
          <li v-for="p in popular" :key="p.id"><a :href="'#/community/' + p.id">
            <PostStage :post="p" :theme="theme" :badge="false" />
            <span class="cap">{{ p.nickname }}</span><span class="up">추천 <span class="num">{{ p.up }}</span></span>
          </a></li>
        </ol>
      </section>

      <div class="c-tools">
        <div class="r1">
          <nav class="segmented tabs" aria-label="말머리">
            <a v-for="t in tabs" :key="t.key" :href="t.href" :class="{ on: t.on }" :aria-current="t.on ? 'page' : null">{{ t.name }}</a>
          </nav>
          <div class="view-switch" role="group" aria-label="보기">
            <a :href="viewHref('list')" :class="{ on: where.view !== 'feed' }" :aria-current="where.view !== 'feed' ? 'true' : null" aria-label="목록으로 보기" title="목록"><Icon name="list" /></a>
            <a :href="viewHref('feed')" :class="{ on: where.view === 'feed' }" :aria-current="where.view === 'feed' ? 'true' : null" aria-label="피드로 보기" title="피드"><Icon name="grid" /></a>
          </div>
        </div>
        <form class="c-search" role="search" @submit.prevent="search">
          <Icon name="search" /><label class="sr-only" for="c-q">검색</label>
          <input id="c-q" v-model="query" type="search" placeholder="제목·내용·닉네임 검색" enterkeyhint="search">
        </form>
      </div>

      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <p v-else-if="!reply" class="muted c-loading">불러오는 중…</p>
      <template v-else>
        <p v-if="where.q" class="muted c-found">"{{ where.q }}" 검색 결과 {{ reply.total }}개 · <a :href="listHref({ ...where, q: '', page: 1 })">검색 지우기</a></p>
        <p v-if="!reply.items.length" class="c-empty muted">{{ where.best ? '아직 인기글이 없습니다. 추천 20개를 넘으면 여기에 올라옵니다.' : '아직 글이 없습니다. 첫 글을 써 보세요.' }}</p>

        <ul v-else-if="where.view !== 'feed'" class="rows">
          <li class="head-row" aria-hidden="true"><span>말머리</span><span>제목</span><span>글쓴이</span><span>작성</span><span class="r">조회</span><span class="r">추천</span></li>
          <li v-for="p in reply.items" :key="p.id"><a :href="'#/community/' + p.id">
            <span class="cell-tag"><span class="tag">{{ TAGS[p.tag] }}</span></span>
            <span class="main">
              <span class="t"><span class="tag">{{ TAGS[p.tag] }}</span><Icon v-if="p.model" name="cube" class="cube" /><span class="ttl">{{ p.title }}</span>
                <span class="c num" :aria-label="'댓글 ' + p.comment_count">[{{ p.comment_count }}]</span>
                <span v-if="p.best" class="hot" title="인기글"><Icon name="flame" /><span class="sr-only">인기글</span></span></span>
              <span class="meta"><b>{{ p.nickname }}</b><span>{{ ago(p.created_at) }}</span><span>조회 <span class="num">{{ p.views }}</span></span><span>추천 <span class="num">{{ p.up }}</span></span></span>
            </span>
            <span class="wide who">{{ p.nickname }}</span><span class="wide">{{ ago(p.created_at) }}</span>
            <span class="wide num r">{{ p.views }}</span><span class="wide num r">{{ p.up }}</span>
            <PostStage v-if="p.model" class="thumb" :post="p" :theme="theme" :badge="false" /><span v-else></span>
          </a></li>
        </ul>

        <ul v-else class="feed">
          <li v-for="p in reply.items" :key="p.id" class="c-card"><article>
            <div class="head"><span class="avatar" aria-hidden="true">{{ p.nickname.slice(0, 1) }}</span>
              <span class="who"><b>{{ p.nickname }}</b><span>{{ ago(p.created_at) }} · 조회 <span class="num">{{ p.views }}</span></span></span>
              <span class="grow"></span><span v-if="p.best" class="hot"><Icon name="flame" />인기</span><span class="tag">{{ TAGS[p.tag] }}</span></div>
            <a :href="'#/community/' + p.id" :aria-label="p.title + ' 열기'" class="stage-link"><PostStage :post="p" :theme="theme" /></a>
            <div class="acts">
              <a class="chip-btn" :href="'#/community/' + p.id"><Icon name="up" /><span class="num">{{ p.up }}</span><span class="sr-only">추천</span></a>
              <a class="chip-btn" :href="'#/community/' + p.id"><Icon name="chat" /><span class="num">{{ p.comment_count }}</span><span class="sr-only">댓글</span></a>
            </div>
            <div class="words"><h3><a :href="'#/community/' + p.id">{{ p.title }}</a></h3><p>{{ p.body }}</p>
              <a class="more" :href="'#/community/' + p.id">댓글 {{ p.comment_count }}개 모두 보기</a></div>
          </article></li>
        </ul>

        <nav v-if="pages.length > 1" class="pages" aria-label="쪽">
          <a v-for="n in pages" :key="n" :href="listHref({ ...where, page: n })" :class="{ on: n === where.page }" :aria-current="n === where.page ? 'page' : null">{{ n }}</a>
        </nav>
      </template>
    </div>
  `,
};
