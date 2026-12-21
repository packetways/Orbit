/* Community mockups (지시 18, 1단계): data, icons, the turntable and the little router the five mockups share.
   Plain script (no module) so a mockup also opens straight from the disk.
   Every name, post and number below is made up for the mockup ("예시"). The pictures are the app's showcase renders.

   Addresses are the ones 2단계 will use:
     #/community            list (feed)        #/community/best   인기글
     #/community/<id>       one post           #/community/write  글쓰기
   ?theme=dark|light picks the look (otherwise the device's), ?shot=1 freezes things for screenshots. */
(function () {
  const q = new URLSearchParams(location.search);
  const SHOT = q.has('shot');
  const dark = q.get('theme') ? q.get('theme') === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';

  const MEDIA = '../../app/media/showcase/';
  const folder = () => MEDIA + (document.documentElement.dataset.theme === 'dark' ? 'dark/' : '');
  const pad = (n) => String(n).padStart(2, '0');
  const pic = (model) => model === 'turn' ? folder() + 'turn-04.jpg' : folder() + 'card-' + model + '.jpg';
  const photo = (model) => model === 'turn' ? null : MEDIA + 'photo-' + model + '.jpg';

  const TAGS = { all: '전체', show: '결과 자랑', tip: '촬영 팁', ask: '질문' };
  const BEST_AT = 20; // 추천이 이 수를 넘으면 인기글

  const POSTS = [
    { id: 1, tag: 'show', title: '주말에 타는 스쿠터, 사진 한 장으로 3D 떠 봤어요',
      body: '정면에서 한 장 찍었는데 뒷바퀴까지 그럴듯하게 나와서 놀랐어요. 끌어서 돌려 보세요. 빠른 모드로 7초쯤 걸렸습니다.',
      nick: '주말라이더', mins: 3, up: 42, down: 1, comments: 12, views: 318, model: 'turn' },
    { id: 2, tag: 'tip', title: '흰 접시 위에 놓고 찍으면 딸기가 깔끔하게 나와요',
      body: '배경이 복잡하면 물체 찾기에서 테두리가 흔들립니다. 접시 하나만 깔아도 훨씬 낫더라고요.',
      nick: '딸기농부', mins: 18, up: 31, down: 0, comments: 7, views: 204, model: 'food-strawberry' },
    { id: 3, tag: 'show', title: '에그 체어 뒤쪽이 생각보다 잘 나왔어요',
      body: '의자 뒤는 사진에 없는데 모양이 자연스럽게 이어졌어요. 다리 쪽만 살짝 두꺼워요.',
      nick: '의자수집가', mins: 52, up: 27, down: 2, comments: 5, views: 166, model: 'fur-egg-chair' },
    { id: 4, tag: 'ask', title: '붐박스 뒤쪽이 뭉개지는데 정상인가요?',
      body: '앞은 선명한데 뒷면 스피커 구멍이 흐려요. 사진 한 장이면 원래 이런 건가요?',
      nick: '레트로', mins: 75, up: 9, down: 0, comments: 4, views: 88, model: 'nb-boombox' },
    { id: 5, tag: 'ask', title: '유리 향수병은 왜 반쯤 투명하게 나오죠',
      body: '병이 비치는 부분이 3D에서 구멍처럼 보여요. 불투명한 물체만 잘 되는 걸까요?',
      nick: '향기', mins: 130, up: 6, down: 1, comments: 3, views: 71, model: 'obj-perfume' },
    { id: 6, tag: 'show', title: '책상 위 외계인 피규어',
      body: '작은 피규어도 크게 찍으니 잘 나오네요. 3D 출력용으로 STL 받아 뒀습니다.',
      nick: '초록이', mins: 200, up: 18, down: 0, comments: 2, views: 120, model: 'fig-alien' },
    { id: 7, tag: 'tip', title: '창가 말고 방 안 조명 아래에서 찍는 게 나았어요',
      body: '햇빛이 한쪽에서만 들어오면 그림자 쪽이 3D에서 어둡게 굳어 버려요. 고르게 밝은 곳이 좋습니다.',
      nick: '빛잡이', mins: 300, up: 14, down: 0, comments: 6, views: 140, model: null },
    { id: 8, tag: 'ask', title: '결과가 1시간 뒤 지워지면 여기 올린 글의 3D도 사라지나요?',
      body: '결과 화면에 1시간 보관이라고 나와서요. 커뮤니티에 올리면 계속 남는지 궁금합니다.',
      nick: '궁금이', mins: 420, up: 3, down: 0, comments: 2, views: 52, model: null },
  ];
  for (const p of POSTS) p.best = p.up >= BEST_AT;

  const COMMENTS = [
    { nick: '딸기농부', mins: 2, text: '뒷바퀴 진짜 그럴듯하네요. 사진은 어디서 찍으셨어요?', up: 5,
      replies: [{ nick: '주말라이더', mins: 1, text: '주차장 흰 벽 앞에서요. 배경이 단순하니 잘 잡히더라고요.', up: 2, author: true }] },
    { nick: '레트로', mins: 2, text: '반사되는 부분도 꽤 살아 있네요.', up: 2 },
    { nick: '초록이', mins: 1, text: 'GLB로 받아서 3D 출력해 봐도 좋겠어요.', up: 1,
      replies: [{ nick: '의자수집가', mins: 0, text: 'STL도 같이 받을 수 있어요. 출력은 STL이 편해요.', up: 0 }] },
  ];

  const ago = (m) => m < 1 ? '방금' : m < 60 ? m + '분 전' : m < 1440 ? Math.floor(m / 60) + '시간 전' : Math.floor(m / 1440) + '일 전';
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // small line icons drawn here (24 × 24, stroke = text colour); none are taken from another service
  const P = {
    up: ['M12 19V5', 'M6 11l6-6 6 6'],
    down: ['M12 5v14', 'M6 13l6 6 6-6'],
    chat: ['M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-9l-5 4v-4H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z'],
    share: ['M12 15V3', 'M7 8l5-5 5 5', 'M5 13v6a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-6'],
    eye: ['M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z', 'M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0'],
    flame: ['M12 21c-4 0-7-2.7-7-6.5 0-3 2-5 3.5-6.5.3 2 1.5 3 2.5 3.5C11 8 12 5 15 3c-.5 3 1 4.5 2.5 6.5 1 1.3 1.5 2.8 1.5 4.5C19 18.3 16 21 12 21z'],
    pen: ['M4 20h4L19 9l-4-4L4 16v4z', 'M13 7l4 4'],
    search: ['M10.5 17a6.5 6.5 0 1 0 0-13a6.5 6.5 0 0 0 0 13z', 'M15.5 15.5L20 20'],
    home: ['M4 11l8-7 8 7', 'M6 9.5V20h12V9.5'],
    back: ['M15 5l-7 7 7 7'],
    close: ['M6 6l12 12', 'M18 6L6 18'],
    rotate: ['M20 12a8 8 0 1 1-2.3-5.6', 'M20 4v5h-5'],
    cube: ['M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z', 'M12 12l8-4.5', 'M12 12v9', 'M12 12L4 7.5'],
    more: ['M5 12h.01M12 12h.01M19 12h.01'],
    lock: ['M6 11h12v9H6z', 'M8.5 11V8a3.5 3.5 0 0 1 7 0v3'],
    user: ['M12 12a4 4 0 1 0 0-8a4 4 0 0 0 0 8z', 'M4 21a8 8 0 0 1 16 0'],
    grid: ['M4 4h7v7H4z', 'M13 4h7v7h-7z', 'M4 13h7v7H4z', 'M13 13h7v7h-7z'],
    list: ['M8 6h12M8 12h12M8 18h12', 'M4 6h.01M4 12h.01M4 18h.01'],
    reply: ['M9 14L4 9l5-5', 'M4 9h10a6 6 0 0 1 6 6v4'],
    trash: ['M4 7h16', 'M10 11v6M14 11v6', 'M6 7l1 13h10l1-13', 'M9 7V4h6v3'],
    edit: ['M4 20h4L19 9l-4-4L4 16v4z'],
    sun: ['M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0', 'M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'],
    info: ['M12 21a9 9 0 1 0 0-18a9 9 0 0 0 0 18z', 'M12 11v5', 'M12 8h.01'],
  };
  const icon = (n, cls) => `<svg class="icon ${cls || ''}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${(P[n] || []).map((d) => `<path d="${d}"/>`).join('')}</svg>`;

  // the 3D box. The scooter turns (18 frames of a render, drag to turn); the others are one render each in the mockup
  const stage = (p, cls, opts) => {
    opts = opts || {};
    if (!p.model) return `<div class="textcard ${cls || ''}"><span class="tag">${TAGS[p.tag]}</span><p>${esc(p.title)}</p></div>`;
    const badge = opts.badge === false ? '' :
      `<span class="badge3d">${icon(p.model === 'turn' ? 'rotate' : 'cube')}${p.model === 'turn' ? '끌어서 돌리기' : '3D'}</span>`;
    return `<div class="stage ${cls || ''}" data-model="${p.model}">
      <img src="${pic(p.model)}" alt="${esc(p.title)}의 3D 결과" draggable="false">${badge}</div>`;
  };

  function turntables(root) {
    for (const el of (root || document).querySelectorAll('.stage[data-model="turn"]')) {
      if (el._turn) continue;
      el._turn = true;
      const img = el.querySelector('img');
      const frames = Array.from({ length: 18 }, (_, k) => folder() + 'turn-' + pad(k) + '.jpg');
      frames.forEach((u) => { new Image().src = u; });
      let k = 4, x0 = null, k0 = 4;
      const show = () => { img.src = frames[((k % 18) + 18) % 18]; };
      el.addEventListener('pointerdown', (e) => { x0 = e.clientX; k0 = k; el.setPointerCapture(e.pointerId); el.style.cursor = 'grabbing'; });
      el.addEventListener('pointermove', (e) => { if (x0 === null) return; k = k0 - Math.round((e.clientX - x0) / 14); show(); });
      const end = () => { x0 = null; el.style.cursor = ''; };
      el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end);
      el.tabIndex = 0;
      el.setAttribute('role', 'img');
      el.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowLeft') { k++; show(); } else if (e.key === 'ArrowRight') { k--; show(); }
      });
    }
  }

  // routes, as 2단계 will have them
  function route() {
    const h = location.hash.replace(/^#/, '') || '/community';
    const m = h.match(/^\/community(?:\/(best|write|\d+))?/);
    if (!m) return { name: 'list', tab: 'all' };
    if (!m[1]) return { name: 'list', tab: new URLSearchParams(h.split('?')[1] || '').get('tag') || 'all' };
    if (m[1] === 'best') return { name: 'list', tab: 'best' };
    if (m[1] === 'write') return { name: 'write' };
    return { name: 'post', post: POSTS.find((p) => p.id === +m[1]) || POSTS[0] };
  }

  function listFor(tab) {
    if (tab === 'best') return POSTS.filter((p) => p.best);
    if (tab && tab !== 'all') return POSTS.filter((p) => p.tag === tab);
    return POSTS;
  }

  function boot(render) {
    const root = document.getElementById('root');
    const draw = () => {
      const r = route();
      root.innerHTML = render[r.name](r);
      document.body.dataset.screen = r.name;
      turntables(root);
      if (render.after) render.after(r, root);
      if (!SHOT) window.scrollTo(0, 0);
    };
    addEventListener('hashchange', draw);
    draw();
    // in the mockup nothing is sent: forms and buttons just stay where they are
    root.addEventListener('submit', (e) => e.preventDefault());
  }

  // pieces several mockups use the same way
  const one = (c) => `<li class="comment">
      <div class="who"><b>${esc(c.nick)}</b>${c.author ? '<span class="me">글쓴이</span>' : ''}<span class="muted">${ago(c.mins)}</span></div>
      <p>${esc(c.text)}</p>
      <div class="acts"><button type="button">${icon('up', 'sm')} <span class="num">${c.up}</span><span class="sr">추천</span></button>
        <button type="button">답글</button><button type="button">삭제</button></div>
      ${c.replies ? `<ul class="replies">${c.replies.map(one).join('')}</ul>` : ''}
    </li>`;
  const comments = () => `<ul class="comments">${COMMENTS.map(one).join('')}</ul>`;

  const compose = () => `<form class="compose" aria-label="댓글 쓰기">
      <div class="who-row">
        <label class="field"><span class="sr">닉네임</span><input class="input" placeholder="닉네임" value="오늘의방문자" autocomplete="nickname"></label>
        <label class="field"><span class="sr">비밀번호</span><input class="input" type="password" placeholder="비밀번호 (삭제용)" autocomplete="off"></label>
      </div>
      <div class="send"><label class="field" style="flex:1"><span class="sr">댓글</span><input class="input" placeholder="댓글을 남겨 주세요"></label>
        <button class="btn primary" type="submit">등록</button></div>
    </form>`;

  const voteBar = (p) => `<div class="vote" role="group" aria-label="추천">
      <button type="button" class="on">${icon('up')}<span class="sr">추천</span></button><span class="count">${p.up}</span>
      <button type="button">${icon('down')}<span class="sr">비추천</span></button></div>`;

  // the write form: 말머리, title, body, the attached result, nickname + password
  const writeForm = (opts) => {
    opts = opts || {};
    const att = POSTS[0];
    return `<form class="write ${opts.cls || ''}" aria-label="글쓰기">
      <div class="seg" role="radiogroup" aria-label="말머리">
        ${['show', 'tip', 'ask'].map((t, i) => `<button type="button" role="radio" aria-checked="${i === 0}" class="${i === 0 ? 'on' : ''}">${TAGS[t]}</button>`).join('')}
      </div>
      <label class="field"><span>제목</span><input class="input" value="주말에 타는 스쿠터, 사진 한 장으로 3D 떠 봤어요"></label>
      <label class="field"><span>내용</span><textarea class="input">정면에서 한 장 찍었는데 뒷바퀴까지 그럴듯하게 나와서 놀랐어요.</textarea></label>
      <div class="field"><span>붙인 3D</span>
        <div class="attach">${stage(att, '', { badge: false })}<div><b>내 결과 · 작업 3f9a…</b>
          <span class="hint">결과 화면의 "커뮤니티에 올리기"에서 붙었습니다. 올리면 1시간 뒤에도 지워지지 않습니다.</span></div></div></div>
      <div class="who-row" style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
        <label class="field"><span>닉네임</span><input class="input" value="주말라이더" autocomplete="nickname"></label>
        <label class="field"><span>비밀번호</span><input class="input" type="password" value="1234" autocomplete="off"></label>
      </div>
      <p class="hint">${icon('lock', 'sm')} 비밀번호는 글을 고치거나 지울 때만 씁니다. 이 브라우저에는 닉네임만 기억하고 비밀번호는 남기지 않습니다.</p>
      ${opts.noSubmit ? '' : '<button class="btn primary wide" type="submit">올리기</button>'}
    </form>`;
  };

  window.M = { POSTS, COMMENTS, TAGS, BEST_AT, SHOT, ago, esc, icon, stage, pic, photo, turntables, route, listFor, boot,
    comments, compose, voteBar, writeForm };
})();
