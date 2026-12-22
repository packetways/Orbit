// Talks to the backend (docs/api.md). The only file that knows where the server is.
//
// Page address options (for testing; a normal visit needs none):
//   ?api=http://host:port   the API on another address (that server must allow this page with CORS)
//   ?mode=quality           ask for the quality mode instead of the default (fast)
//   ?mock=no_object|failed  mock server only: the job fails like a real one would
const params = new URLSearchParams(location.search);
export const API_BASE = (params.get('api') || '').replace(/\/+$/, ''); // '' = the address this page came from
export const MODE = params.get('mode') || 'fast'; // the mode asked for; the server's default is fast
const MODE_ASKED = params.get('mode');
const MOCK = params.get('mock');

/** A refused request: code and message as the backend sent them (docs/api.md 2), status 0 when there was no answer. */
export class ApiError extends Error {
  constructor(code, message, status) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(API_BASE + path, { cache: 'no-store', ...options });
  } catch {
    throw new ApiError('network', '서버에 연결하지 못했습니다. 와이파이 연결을 확인해 주세요.', 0);
  }
  let body = null;
  try {
    body = await response.json();
  } catch {
    // not JSON: the message below is used
  }
  if (!response.ok) {
    const error = (body && body.error) || {};
    throw new ApiError(error.code || `http_${response.status}`,
      error.message || `서버가 요청을 처리하지 못했습니다 (HTTP ${response.status}).`, response.status);
  }
  return body;
}

/** POST /api/v1/jobs/photo -> { job_id, status: 'queued', queue_position, ... } */
export function uploadPhoto(file) {
  const form = new FormData();
  form.append('file', file, file.name || 'photo.jpg');
  if (MODE_ASKED) form.append('mode', MODE_ASKED);
  const query = MOCK ? `?mock=${encodeURIComponent(MOCK)}` : '';
  return request(`/api/v1/jobs/photo${query}`, { method: 'POST', body: form });
}

/** What a video may be (docs/api.md 4). The page checks these before sending; the server checks them again. */
export const VIDEO_LIMIT = { bytes: 200 * 1024 * 1024, seconds: 60 };

/** Some computers give a .mov no type at all, so the name counts too. */
export const isVideo = file => file.type.startsWith('video/') || (!file.type && /\.(mp4|mov)$/i.test(file.name));

/** Why this video cannot be sent, as a sentence for the screen, or null. `seconds`: its length, once it is known. */
export function videoProblem(file, seconds) {
  if (file.type && !/^video\/(mp4|quicktime)$/.test(file.type)) return 'MP4나 MOV 동영상을 올려 주세요.';
  if (file.size > VIDEO_LIMIT.bytes) {
    return `동영상이 ${Math.ceil(file.size / 1024 / 1024)}MB입니다. ${VIDEO_LIMIT.bytes / 1024 / 1024}MB까지 올릴 수 있으니 짧게 자르거나 화질을 낮춰 주세요.`;
  }
  if (seconds >= VIDEO_LIMIT.seconds + 1) { // a phone's "60 s" clip is often a few frames longer
    return `동영상이 ${Math.floor(seconds)}초입니다. ${VIDEO_LIMIT.seconds}초까지 올릴 수 있으니 짧게 잘라 주세요.`;
  }
  return null;
}

/** POST /api/v1/jobs/video (docs/api.md 4) -> the same reply as a photo, with "kind": "video". Offered only while
 *  health says the video worker is on; the backend answers 501 not_implemented until then. */
export function uploadVideo(file) {
  const form = new FormData();
  form.append('file', file, file.name || 'video.mp4');
  return request('/api/v1/jobs/video', { method: 'POST', body: form });
}

/** GET /api/v1/health -> { photo_worker, queue_length, video_worker } ('disabled' while the video path is off) */
export function getHealth() {
  return request('/api/v1/health');
}

/** GET /api/v1/jobs/{id} -> queued | running | done (with result) | failed (with error) */
export function getJob(jobId) {
  return request(`/api/v1/jobs/${encodeURIComponent(jobId)}`);
}

/** GET /api/v1/jobs/{id}/similar -> { items: [{ id, name, thumbnail_url, model_url, camera_url, similarity }] } */
export function getSimilar(jobId, limit = 5) {
  return request(`/api/v1/jobs/${encodeURIComponent(jobId)}/similar?limit=${limit}`);
}

/** File addresses come from the backend as they are; one that starts with '/' lives on the API server. */
export function fileUrl(url) {
  if (!url) return null;
  return url.startsWith('/') && !url.startsWith('//') ? API_BASE + url : url;
}
