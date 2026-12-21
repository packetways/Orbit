// 커뮤니티 (지시 18): talks to /api/v1/community/* (community-api.md), the contract handed to the backend.
//
// Until the backend has these addresses it answers 404 (or 501). Then the page shows the example posts in
// fixtures/community.json (Django fixture format, so the backend can `loaddata` the same file) and says "예시".
// In example mode nothing is sent: writing, votes and comments are blocked, and the page says so. It never pretends
// that an example post was saved.
import { API_BASE, ApiError, getHealth } from './api.js';

const BASE = '/api/v1/community';
export const BEST_AT = 20;       // 추천이 이만큼 넘으면 인기글 (the backend decides; this is for example mode only)
export const PAGE_SIZE = 20;
export const TAGS = { show: '결과 자랑', tip: '촬영 팁', ask: '질문' };
const NICK_KEY = 'idol-nick';   // the nickname is kept on this device; the password never is
const VOTED_KEY = 'idol-voted';  // posts this browser already voted on (the backend keeps the real record)

let example = null;   // null: not known yet; true: the backend has no community API; false: it has
let fixture = null;   // the example data, loaded once
let probing = null;

/** Ask /health first (community-api.md: it says "community": "ready" once the API is there), so a server without
    the community API is never asked for it: no 404 in the console on every visit. A 404/501 later still means example. */
function probe() {
  if (example !== null) return Promise.resolve();
  if (!probing) probing = getHealth().then(h => { if (!h || h.community !== 'ready') example = true; }, () => { example = true; });
  return probing;
}

async function call(path, options = {}) {
  let response;
  try {
    response = await fetch(API_BASE + BASE + path, { cache: 'no-store', ...options,
      headers: options.body ? { 'Content-Type': 'application/json', ...(options.headers || {}) } : options.headers });
  } catch {
    throw new ApiError('network', '서버에 연결하지 못했습니다. 와이파이 연결을 확인해 주세요.', 0);
  }
  let body = null;
  try { body = response.status === 204 ? null : await response.json(); } catch { /* not JSON */ }
  if (!response.ok) {
    const error = (body && body.error) || {};
    throw new ApiError(error.code || `http_${response.status}`,
      error.message || `서버가 요청을 처리하지 못했습니다 (HTTP ${response.status}).`, response.status);
  }
  return body;
}

/** 404 or 501 on a community address = the backend has no community yet: example mode. Anything else is a real error. */
const missing = error => error && (error.status === 404 || error.status === 501) && !/^(post|comment)_not_found$/.test(error.code);

async function loadFixture() {
  if (fixture) return fixture;
  const response = await fetch(new URL('fixtures/community.json', import.meta.url), { cache: 'no-cache' });
  const rows = await response.json();
  const posts = rows.filter(r => r.model === 'community.post').map(r => ({ id: r.pk, ...r.fields }));
  const comments = rows.filter(r => r.model === 'community.comment').map(r => ({ id: r.pk, ...r.fields }));
  fixture = { posts, comments };
  return fixture;
}

/** A fixture row -> the reply shape of community-api.md */
function summary(p, comments) {
  return {
    id: p.id, tag: p.tag, title: p.title, body: p.body, nickname: p.nickname, created_at: p.created_at,
    views: p.views, up: p.up, down: p.down, best: p.up >= BEST_AT,
    comment_count: comments.filter(c => c.post === p.id).length,
    model: p.thumbnail_url || p.model_url ? { job_id: p.job_id, thumbnail_url: p.thumbnail_url, model_url: p.model_url, camera_url: p.camera_url } : null,
  };
}
function tree(postId, comments, author) {
  const mine = comments.filter(c => c.post === postId);
  const shape = c => ({ id: c.id, nickname: c.nickname, body: c.body, created_at: c.created_at, up: c.up,
    is_author: c.nickname === author, replies: [] });
  const top = mine.filter(c => !c.parent).map(shape);
  for (const c of mine.filter(c => c.parent)) {
    const parent = top.find(t => t.id === c.parent);
    if (parent) parent.replies.push(shape(c));
  }
  return top;
}

function matches(p, { tag, best, q }) {
  if (best && !(p.up >= BEST_AT)) return false;
  if (tag && p.tag !== tag) return false;
  if (q) {
    const s = q.trim().toLowerCase();
    if (s && ![p.title, p.body, p.nickname].some(t => (t || '').toLowerCase().includes(s))) return false;
  }
  return true;
}

/** GET /posts?tag=&best=1&q=&page= -> { items, page, page_size, total, example } */
export async function listPosts({ tag = '', best = false, q = '', page = 1 } = {}) {
  await probe();
  if (example !== true) {
    const query = new URLSearchParams();
    if (tag) query.set('tag', tag);
    if (best) query.set('best', '1');
    if (q) query.set('q', q);
    query.set('page', String(page));
    query.set('page_size', String(PAGE_SIZE));
    try {
      const reply = await call(`/posts?${query}`);
      example = false;
      return { ...reply, example: false };
    } catch (error) {
      if (!missing(error)) throw error;
      example = true;
    }
  }
  const { posts, comments } = await loadFixture();
  const all = posts.filter(p => matches(p, { tag, best, q }))
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
  const items = all.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map(p => summary(p, comments));
  return { items, page, page_size: PAGE_SIZE, total: all.length, example: true };
}

/** GET /posts/{id} -> one post with its comments (one level of replies) */
export async function getPost(id) {
  await probe();
  if (example !== true) {
    try {
      const reply = await call(`/posts/${encodeURIComponent(id)}`);
      example = false;
      return { ...reply, example: false };
    } catch (error) {
      if (!missing(error)) throw error;
      example = true;
    }
  }
  const { posts, comments } = await loadFixture();
  const p = posts.find(x => String(x.id) === String(id));
  if (!p) throw new ApiError('post_not_found', '글을 찾지 못했습니다. 지워졌을 수 있어요.', 404);
  return { ...summary(p, comments), comments: tree(p.id, comments, p.nickname), example: true };
}

/** Is the backend's community there? (asks once; the list or a post asks the same way) */
export async function isExample() {
  if (example === null) { try { await listPosts({ page: 1 }); } catch { /* a real error: not example mode */ } }
  return example === true;
}

const blocked = () => new ApiError('example_mode', '예시 화면이라 보내지 않았습니다. 서버에 커뮤니티가 열리면 올릴 수 있어요.', 0);

/** POST /posts {tag, title, body, nickname, password, job_id?} -> 201 the post */
export async function createPost(fields) {
  if (await isExample()) throw blocked();
  return call('/posts', { method: 'POST', body: JSON.stringify(fields) });
}
/** PATCH /posts/{id} {password, title?, body?, tag?} -> the post; 403 wrong_password */
export async function editPost(id, fields) {
  if (await isExample()) throw blocked();
  return call(`/posts/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(fields) });
}
/** DELETE /posts/{id} {password} -> 204; 403 wrong_password */
export async function deletePost(id, password) {
  if (await isExample()) throw blocked();
  return call(`/posts/${encodeURIComponent(id)}`, { method: 'DELETE', body: JSON.stringify({ password }) });
}
/** POST /posts/{id}/votes {value: 1 | -1} -> { up, down }; 409 already_voted */
export async function vote(id, value) {
  if (await isExample()) throw blocked();
  const reply = await call(`/posts/${encodeURIComponent(id)}/votes`, { method: 'POST', body: JSON.stringify({ value }) });
  remember(id, value);
  return reply;
}
/** POST /posts/{id}/comments {nickname, password, body, parent_id?} -> 201 the comment */
export async function addComment(id, fields) {
  if (await isExample()) throw blocked();
  return call(`/posts/${encodeURIComponent(id)}/comments`, { method: 'POST', body: JSON.stringify(fields) });
}
/** DELETE /comments/{id} {password} -> 204; 403 wrong_password */
export async function deleteComment(id, password) {
  if (await isExample()) throw blocked();
  return call(`/comments/${encodeURIComponent(id)}`, { method: 'DELETE', body: JSON.stringify({ password }) });
}

export function savedNick() { try { return localStorage.getItem(NICK_KEY) || ''; } catch { return ''; } }
export function keepNick(nick) { try { if (nick) localStorage.setItem(NICK_KEY, nick); } catch { /* private mode */ } }
export function votedOn(id) {
  try { return (JSON.parse(localStorage.getItem(VOTED_KEY) || '{}'))[id] || 0; } catch { return 0; }
}
function remember(id, value) {
  try {
    const all = JSON.parse(localStorage.getItem(VOTED_KEY) || '{}');
    all[id] = value;
    localStorage.setItem(VOTED_KEY, JSON.stringify(all));
  } catch { /* private mode */ }
}

/** "3분 전", "2시간 전", "3일 전", then the date */
export function ago(iso) {
  const ms = Date.now() - new Date(iso).getTime();
  const m = Math.floor(ms / 60000);
  if (m < 1) return '방금';
  if (m < 60) return `${m}분 전`;
  if (m < 1440) return `${Math.floor(m / 60)}시간 전`;
  if (m < 1440 * 7) return `${Math.floor(m / 1440)}일 전`;
  return new Date(iso).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' });
}
