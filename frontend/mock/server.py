"""Mock backend: answers the way docs/api.md says the real (Django) backend will, with results made earlier.

usage (from the repository root; run frontend/mock/prepare.py once first):
  python frontend/mock/server.py [--root ORBIT_FOLDER] [--port 8797] [--lan] [--speed 1.0] [--warmup 0] [--video] [--allow-origin URL ...]

Why it exists: the phone page can be built and tried now, before the backend and the GPU worker are joined. It
answers on the same addresses with the same JSON, so pointing the page at the real backend later changes only the
address. Nothing is generated: every photo gets one of the example results (prepare.py), the same photo always the
same one, and an example's own picture (e.g. third_party/idol-sdk/demo/examples/food-avocado.webp) gets its own
result. Uploaded files are looked at (type, size) and then dropped, never saved.

Like the real worker it takes one job at a time, so jobs wait in a queue: queued (place in line) -> running
(find_object 1 s, generate 4 s or 8 s in quality mode, fit_camera 2 s, saving 1 s; --speed scales them) -> done.

--video (지시 20): takes videos too, as the backend is asked to (docs/api.md 4-6). Without it health says
video_worker "disabled" and a video gets 501, as the real backend does today. Every video gets the one scene that
mock/prepare_video.py made, after extract_frames 4 s, find_cameras 12 s, train 20 s and saving 3 s in the same queue
(one GPU); at most 2 videos wait. The result's "frames" and "seconds" are what that scene really took, not the 39 s.

To see failures:
- a photo whose file name has "no_object" or "fail" in it, or the form field mock_outcome=no_object|failed, or
  ?mock=no_object|failed on the upload address: the job fails like the real one would (status failed + error);
- a file that is not JPG/PNG/WEBP (HEIC included): 400 bad_file; over 60 MB: 413 too_large;
- --warmup 30: for 30 s after start, health says warming_up and uploads get 503 warming_up;
- more than --queue-max jobs waiting: 503 queue_full.

Also serves frontend/ (same address, so the page needs no CORS). A page served from elsewhere (e.g. a Vite dev
server) needs --allow-origin with its exact address; there is no "*". Standard library only."""
import argparse
import email.policy
import hashlib
import json
import os
import random
import re
import shutil
import socket
import threading
import time
from datetime import datetime, timezone, timedelta
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

# This folder (app/, mock/, viewer/) is frontend/ in the Orbit repository, or the top of packetways/Orbit-frontend.
FRONTEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Where the example results are (results/outputs/...): the Orbit folder, which is the folder above frontend/ there.
# For the frontend on its own, give the Orbit folder with --root.
ROOT = os.path.dirname(FRONTEND)
CATALOG = os.path.join(FRONTEND, 'samples', 'mock', 'catalog.json')
VIDEO = os.path.join(FRONTEND, 'samples', 'mock', 'video')  # scene.sog, scene.json, thumb.jpg (prepare_video.py)
KST = timezone(timedelta(hours=9))
MAX_BYTES = 60 * 1024 * 1024
VIDEO_MAX_BYTES = 200 * 1024 * 1024
VIDEO_QUEUE = 2  # videos waiting for their turn, besides the one being made
STAGES = {'fast': [('find_object', 1.0), ('generate', 4.0), ('fit_camera', 2.0), ('saving', 1.0)],
          'quality': [('find_object', 1.0), ('generate', 8.0), ('fit_camera', 2.0), ('saving', 1.0)],
          'video': [('extract_frames', 4.0), ('find_cameras', 12.0), ('train', 20.0), ('saving', 3.0)]}
CONFIGS = {'quality': 'int8_steps20_g131072'}  # fast: the examples' own config (catalog.json)
ERRORS = {
    'bad_file': (400, '사진 파일을 열 수 없습니다. JPG, PNG, WEBP 사진을 올려 주세요.'),
    'heic': (400, '아이폰 HEIC 사진은 아직 열 수 없습니다. JPG로 바꿔 올려 주세요.'),
    'bad_video': (400, '동영상을 열 수 없습니다. MP4나 MOV 동영상을 올려 주세요.'),
    'bad_request': (400, '보낸 값이 올바르지 않습니다.'),
    'too_large': (413, '파일이 너무 큽니다. 60 MB 이하로 올려 주세요.'),
    'too_large_video': (413, '동영상이 너무 큽니다. 200 MB 이하로 올려 주세요.'),
    'not_found': (404, '작업을 찾을 수 없습니다.'),
    'not_ready': (409, '작업이 아직 끝나지 않았습니다.'),
    'not_implemented': (501, '동영상 올리기는 준비 중입니다.'),
    'queue_full': (503, '지금은 기다리는 작업이 많습니다. 잠시 뒤에 다시 올려 주세요.'),
    'warming_up': (503, '서버가 막 켜져서 준비 중입니다. 잠시 뒤에 다시 올려 주세요.'),
    'no_object': (200, '사진에서 물체를 찾지 못했습니다. 물체 하나가 크게 나온 사진을 넣어 주세요.'),
    'failed': (200, '3D를 만들다 문제가 생겼습니다. 다시 올려 주세요.'),
}
TYPES = {'.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.html': 'text/html',
         '.css': 'text/css', '.wasm': 'application/wasm', '.png': 'image/png', '.jpg': 'image/jpeg',
         '.webp': 'image/webp', '.ply': 'application/octet-stream', '.spz': 'application/octet-stream',
         '.sog': 'application/octet-stream', '.glb': 'model/gltf-binary', '.stl': 'model/stl', '.svg': 'image/svg+xml'}


def error_body(code: str, message: str = '') -> dict:
    sent = {'heic': 'bad_file', 'bad_video': 'bad_file', 'too_large_video': 'too_large'}.get(code, code)
    return {'error': {'code': sent, 'message': message or ERRORS[code][1]}}


def photo_type(data: bytes) -> str:
    """'jpg' | 'png' | 'webp' | 'heic' | '' from the first bytes (the name and the browser's type can lie)."""
    if data[:3] == b'\xff\xd8\xff':
        return 'jpg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    if data[4:8] == b'ftyp' and data[8:12] in (b'heic', b'heix', b'mif1', b'msf1', b'hevc'):
        return 'heic'
    return ''


def is_video(data: bytes) -> bool:
    """MP4 or MOV by its first box (ftyp, or an older MOV's moov/mdat/wide/free), and not a HEIC photo."""
    return data[4:8] in (b'ftyp', b'moov', b'mdat', b'wide', b'free') and photo_type(data) != 'heic'


def parse_form(content_type: str, body: bytes) -> dict:
    """multipart/form-data -> {field: str or (filename, bytes)}."""
    message = BytesParser(policy=email.policy.HTTP).parsebytes(
        b'Content-Type: ' + content_type.encode('latin-1') + b'\r\n\r\n' + body)
    fields = {}
    for part in message.iter_parts():
        name = part.get_param('name', header='content-disposition')
        data = part.get_payload(decode=True) or b''
        filename = part.get_filename()
        fields[name] = (filename, data) if filename is not None else data.decode('utf-8', 'replace')
    return fields


class Jobs:
    """The queue of a single worker, worked out from the clock: each job's start is when the one before it ends."""

    def __init__(self, catalog: dict, speed: float, queue_max: int, scene: dict = None):
        self.scene = scene  # prepare_video.py's scene.json, or None: no videos
        self.catalog, self.speed, self.queue_max = catalog, speed, queue_max
        self.items = {item['id']: item for item in catalog['items']}
        self.order = [item['id'] for item in catalog['items']]
        self.jobs, self.free_at, self.lock = {}, 0.0, threading.RLock()  # pages ask while others upload

    def waiting(self, now: float) -> int:
        return sum(1 for job in self.jobs.values() if job['end'] > now)

    def add(self, example: str, mode: str, fit_camera: bool, outcome: str) -> dict:
        with self.lock:
            now = time.time()
            if self.waiting(now) >= self.queue_max:
                return None
            if mode == 'video' and sum(1 for job in self.jobs.values()
                                       if job['mode'] == 'video' and job['start'] > now) >= VIDEO_QUEUE:
                return None
            stages = [(name, seconds * self.speed) for name, seconds in STAGES[mode]
                      if fit_camera or name != 'fit_camera']
            if outcome == 'no_object':  # found no object: stops after the first stage
                stages = stages[:1]
            elif outcome == 'failed':  # broke halfway through generating
                stages = stages[:1] + [(stages[1][0], stages[1][1] / 2)]
            start = max(now, self.free_at)
            end = start + sum(seconds for _, seconds in stages)
            self.free_at = end
            stamp = datetime.fromtimestamp(now, KST)
            job_id = f"{'v' if mode == 'video' else 'p'}_{stamp:%Y%m%d_%H%M%S}_{random.getrandbits(16):04x}"
            self.jobs[job_id] = {'id': job_id, 'example': example, 'mode': mode, 'fit_camera': fit_camera,
                                 'outcome': outcome, 'created': now, 'start': start, 'end': end, 'stages': stages}
            return self.status(job_id, now)

    def status(self, job_id: str, now: float = None) -> dict:
        with self.lock:
            return self._status(job_id, time.time() if now is None else now)

    def _status(self, job_id: str, now: float) -> dict:
        job = self.jobs[job_id]
        reply = {'job_id': job_id, 'kind': 'video' if job['mode'] == 'video' else 'photo'}
        if now < job['start']:
            ahead = sum(1 for other in self.jobs.values() if now < other['start'] < job['start'])
            reply.update(status='queued', queue_position=ahead + 1, estimate_s=round(job['start'] - now, 1),
                         created_at=datetime.fromtimestamp(job['created'], KST).isoformat(timespec='seconds'))
        elif now < job['end']:
            elapsed, passed = now - job['start'], 0.0
            for stage, seconds in job['stages']:
                passed += seconds
                if elapsed < passed:
                    break
            reply.update(status='running', stage=stage, elapsed_s=round(elapsed, 1))
        elif job['outcome']:
            reply.update(status='failed', error=error_body(job['outcome'])['error'])
        else:
            reply.update(status='done', result=self.result(job))
        return reply

    def result(self, job: dict) -> dict:
        if job['mode'] == 'video':
            base, scene = f"/media/jobs/{job['id']}/", self.scene
            return {'model': {'url': base + 'model.sog', 'format': 'sog', 'bytes': scene['bytes'],
                              'gaussians': scene['gaussians']},
                    'camera': None, 'mesh': None, 'input_url': None, 'thumbnail_url': base + 'thumb.jpg',
                    'frames': scene['frames'], 'seconds': scene['seconds'],
                    'wait_s': round(job['start'] - job['created'], 1)}
        item, base = self.items[job['example']], f"/media/jobs/{job['id']}/"
        mesh = item.get('mesh')
        if mesh:  # the files to download: GLB for 3D programs, STL for 3D printers
            glb, stl = mesh['glb'], mesh['stl']
            mesh = {'faces': mesh['faces'],
                    'glb': {'url': base + 'model.glb', 'bytes': glb['bytes'], 'draco': glb['draco']} if glb else None,
                    'stl': {'url': base + 'model.stl', 'bytes': stl['bytes'], 'size_mm': stl['size_mm']} if stl
                    else None}
        return {
            'model': {'url': base + 'model.ply', 'format': 'ply', 'bytes': item['ply_bytes'],
                      'gaussians': item['gaussians']},
            # reliable: the camera was fitted to the photo (fit_camera); without it the viewer starts from the front
            'camera': {'url': base + 'camera.json', 'reliable': job['fit_camera']},
            'mesh': mesh,
            'input_url': base + 'input.png', 'thumbnail_url': base + 'thumb.jpg',
            'mode': job['mode'], 'config': CONFIGS.get(job['mode'], self.catalog['config']),
            'seconds': round(job['end'] - job['start'], 1), 'wait_s': round(job['start'] - job['created'], 1)}

    def similar(self, job_id: str, limit: int) -> dict:
        if self.jobs[job_id]['mode'] == 'video':  # a place, not an object
            return {'job_id': job_id, 'items': []}
        item = self.items[self.jobs[job_id]['example']]
        rows = []
        for other_id, score in item['similar'][:limit]:
            other, name = self.items[other_id], other_id.split(':', 1)[1]
            base = f'/media/catalog/demo/{name}'
            rows.append({'id': other_id, 'name': other['name'], 'source': 'demo', 'thumbnail_url': base + '.jpg',
                         'model_url': base + '.ply', 'camera_url': base + '_camera.json', 'similarity': score})
        return {'job_id': job_id, 'items': rows}

    def pick(self, filename: str, data: bytes) -> str:
        """The example with the photo's own name, else one chosen by the photo's bytes (same photo, same result)."""
        stem = os.path.splitext(os.path.basename(filename or ''))[0]
        if 'demo:' + stem in self.items:
            return 'demo:' + stem
        return self.order[int(hashlib.sha1(data).hexdigest(), 16) % len(self.order)]


class Handler(BaseHTTPRequestHandler):
    server_version = 'idol-mock/1'
    jobs: Jobs = None
    allowed: set = set()
    ready_at = 0.0

    # --- replies -----------------------------------------------------------------------------------------------
    def cors(self):
        origin = self.headers.get('Origin')
        if origin and origin in self.allowed:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')

    def send_json(self, status: int, body: dict):
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.cors()
        self.end_headers()
        self.wfile.write(data)

    def send_error_json(self, code: str, message: str = ''):
        self.send_json(ERRORS[code][0], error_body(code, message))

    def send_file(self, path: str, download: str = ''):
        if not os.path.isfile(path):
            return self.send_error_json('not_found', '파일을 찾을 수 없습니다.')
        self.send_response(200)
        self.send_header('Content-Type', TYPES.get(os.path.splitext(path)[1].lower(), 'application/octet-stream'))
        self.send_header('Content-Length', str(os.path.getsize(path)))
        if download:  # a link opened from another address still saves the file instead of showing it
            self.send_header('Content-Disposition', f'attachment; filename="{download}"')
        self.send_header('Cache-Control', 'no-cache')
        self.cors()
        self.end_headers()
        if self.command != 'HEAD':
            with open(path, 'rb') as f:
                shutil.copyfileobj(f, self.wfile)

    def log_message(self, fmt, *args):
        if self.path.startswith(('/api/', '/media/jobs/')):
            print(f'{datetime.now(KST):%H:%M:%S} {self.command} {self.path} {args[1] if len(args) > 1 else ""}',
                  flush=True)

    # --- routes ------------------------------------------------------------------------------------------------
    def do_OPTIONS(self):  # CORS preflight
        self.send_response(204)
        self.cors()
        self.send_header('Access-Control-Allow-Methods', 'GET, POST')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Access-Control-Max-Age', '600')
        self.end_headers()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if path == '/api/v1/health':
            return self.send_json(200, {'photo_worker': 'ready' if time.time() >= self.ready_at else 'warming_up',
                                        'video_worker': 'ready' if self.jobs.scene else 'disabled', 'mock': True})
        match = re.fullmatch(r'/api/v1/jobs/([\w-]+)(/similar)?', path)
        if match:
            job_id = match.group(1)
            if job_id not in self.jobs.jobs:
                return self.send_error_json('not_found')
            if not match.group(2):
                return self.send_json(200, self.jobs.status(job_id))
            if self.jobs.status(job_id)['status'] != 'done':
                return self.send_error_json('not_ready')
            try:
                limit = min(max(int(parse_qs(url.query).get('limit', ['5'])[0]), 1), 10)
            except ValueError:
                limit = 5
            return self.send_json(200, self.jobs.similar(job_id, limit))
        match = re.fullmatch(r'/media/jobs/([\w-]+)/(model\.(?:ply|sog|glb|stl)|camera\.json|input\.png|thumb\.jpg)', path)
        if match:
            job = self.jobs.jobs.get(match.group(1))
            if not job or self.jobs.status(job['id'])['status'] != 'done':
                return self.send_error_json('not_found', '파일을 찾을 수 없습니다.')
            name = match.group(2)
            if job['mode'] == 'video':
                file = {'model.sog': 'scene.sog', 'thumb.jpg': 'thumb.jpg'}.get(name)
                return self.send_file(os.path.join(VIDEO, file) if file else '')
            if name == 'model.sog':
                return self.send_error_json('not_found', '파일을 찾을 수 없습니다.')
            item = self.jobs.items[job['example']]
            if name in ('model.glb', 'model.stl'):
                kind = name[-3:]
                found = (item.get('mesh') or {}).get(kind)  # none for this example: 404
                return self.send_file(os.path.join(ROOT, found['path']) if found else '', f"{job['id']}.{kind}")
            key = {'model.ply': 'ply', 'camera.json': 'camera', 'input.png': 'input', 'thumb.jpg': 'thumbnail'}[name]
            return self.send_file(os.path.join(ROOT, item[key]))
        match = re.fullmatch(r'/media/catalog/demo/([\w-]+?)(\.ply|\.jpg|_camera\.json)', path)
        if match:
            item = self.jobs.items.get('demo:' + match.group(1))
            if not item:
                return self.send_error_json('not_found', '파일을 찾을 수 없습니다.')
            key = {'.ply': 'ply', '.jpg': 'thumbnail', '_camera.json': 'camera'}[match.group(2)]
            return self.send_file(os.path.join(ROOT, item[key]))
        if path.startswith(('/api/', '/media/')):
            return self.send_error_json('not_found', '없는 주소입니다.')
        return self.static(path, url.query)

    def static(self, path: str, query: str = ''):
        """frontend/ as it is (the page and the viewer). '/' says what this is."""
        if path == '/':
            text = ('idol-compress 가짜 백엔드 (frontend/mock/server.py). 주소는 docs/api.md 그대로다:\n'
                    'GET  /api/v1/health\nPOST /api/v1/jobs/photo\nGET  /api/v1/jobs/{job_id}\n'
                    'GET  /api/v1/jobs/{job_id}/similar?limit=5\n'
                    'frontend/ 아래 파일도 같은 주소에서 연다. 휴대폰 화면: /app/\n').encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(text)))
            self.end_headers()
            return self.wfile.write(text)
        full = os.path.realpath(os.path.join(FRONTEND, unquote(path).lstrip('/')))
        if not full.startswith(os.path.realpath(FRONTEND) + os.sep):
            return self.send_error_json('not_found', '없는 주소입니다.')
        if os.path.isdir(full):  # a folder opens its index.html (/app/ is the phone page)
            if not path.endswith('/'):  # so that the page's relative links resolve inside the folder
                self.send_response(301)
                self.send_header('Location', path + '/' + ('?' + query if query else ''))
                self.send_header('Content-Length', '0')
                return self.end_headers()
            full = os.path.join(full, 'index.html')
            if not os.path.isfile(full):
                return self.send_error_json('not_found', '없는 주소입니다.')
        return self.send_file(full)

    def do_POST(self):
        url = urlsplit(self.path)
        video = url.path == '/api/v1/jobs/video'
        if not video and url.path != '/api/v1/jobs/photo':
            return self.send_error_json('not_found', '없는 주소입니다.')
        length = int(self.headers.get('Content-Length') or 0)
        if video and not self.jobs.scene:
            while length > 0 and (chunk := self.rfile.read(min(length, 1 << 20))):
                length -= len(chunk)
            return self.send_error_json('not_implemented')
        max_bytes, too_large = (VIDEO_MAX_BYTES, 'too_large_video') if video else (MAX_BYTES, 'too_large')
        if length > max_bytes + 1024 * 1024:  # the file plus room for the form around it
            while length > 0:  # read it all away, so the browser sees the answer and not a broken connection
                chunk = self.rfile.read(min(length, 1 << 20))
                if not chunk:
                    break
                length -= len(chunk)
            return self.send_error_json(too_large)
        if time.time() < self.ready_at:
            self.rfile.read(length)
            return self.send_error_json('warming_up')
        content_type = self.headers.get('Content-Type', '')
        if not content_type.startswith('multipart/form-data'):
            self.rfile.read(length)
            return self.send_error_json('bad_request', 'multipart/form-data로 보내 주세요.')
        form = parse_form(content_type, self.rfile.read(length))
        upload = form.get('file')
        if not isinstance(upload, tuple):
            return self.send_error_json('bad_file', f"{'동영상' if video else '사진'} 파일(file)이 없습니다.")
        filename, data = upload
        if len(data) > max_bytes:
            return self.send_error_json(too_large)
        if video:
            if not is_video(data):
                return self.send_error_json('bad_video')
            failed = parse_qs(url.query).get('mock', [''])[0] == 'failed' or 'fail' in (filename or '').lower()
            reply = self.jobs.add('', 'video', True, 'failed' if failed else '')
            return self.send_json(202, reply) if reply else self.send_error_json('queue_full')
        kind = photo_type(data)
        if kind != 'jpg' and kind != 'png' and kind != 'webp':
            return self.send_error_json('heic' if kind == 'heic' else 'bad_file')
        mode = form.get('mode', 'fast')
        fit = str(form.get('fit_camera', 'true')).lower()
        if mode not in ('fast', 'quality') or fit not in ('true', 'false') or form.get('photo_kind', 'real') not in ('real',
                                                                                                         'synthetic'):
            return self.send_error_json('bad_request', 'mode, fit_camera, photo_kind 값을 확인해 주세요.')
        outcome = parse_qs(url.query).get('mock', [form.get('mock_outcome', '')])[0]
        if not outcome and re.search(r'no_object|fail', filename or '', re.IGNORECASE):
            outcome = 'no_object'
        if outcome not in ('', 'no_object', 'failed'):
            return self.send_error_json('bad_request', 'mock 값은 no_object나 failed입니다.')
        reply = self.jobs.add(self.jobs.pick(filename, data), mode, fit == 'true', outcome)
        if reply is None:
            return self.send_error_json('queue_full')
        self.send_json(202, reply)


def lan_address() -> str:
    """The address other devices on the network reach this computer at (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1', 9))  # documentation range: only picks the outgoing interface
            return s.getsockname()[0]
        except OSError:
            return '127.0.0.1'


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=ROOT, help='the Orbit folder the catalog\'s files are in (default: above frontend/)')
    parser.add_argument('--port', type=int, default=8797)
    parser.add_argument('--lan', action='store_true', help='let a phone on the same Wi-Fi open it')
    parser.add_argument('--speed', type=float, default=1.0, help='multiplies every stage time (0.2 = 5x faster)')
    parser.add_argument('--warmup', type=float, default=0.0, help='seconds of warming_up after start')
    parser.add_argument('--video', action='store_true', help='take videos too (mock/prepare_video.py first)')
    parser.add_argument('--queue-max', type=int, default=20, help='jobs waiting or running before queue_full')
    parser.add_argument('--allow-origin', nargs='*', default=[],
                        help='pages served from another address that may call this one, e.g. http://localhost:5173')
    args = parser.parse_args()
    ROOT = os.path.abspath(args.root)
    if not os.path.exists(CATALOG):
        raise SystemExit(f'no {CATALOG}: run mock/prepare.py first (with the same --root)')
    with open(CATALOG, encoding='utf-8') as f:
        catalog = json.load(f)
    scene = None
    if args.video:
        if not os.path.exists(os.path.join(VIDEO, 'scene.json')):
            raise SystemExit(f'no scene in {VIDEO}: run mock/prepare_video.py first, or leave out --video')
        with open(os.path.join(VIDEO, 'scene.json'), encoding='utf-8') as f:
            scene = json.load(f)
    Handler.jobs = Jobs(catalog, args.speed, args.queue_max, scene)
    Handler.allowed = set(args.allow_origin)
    Handler.ready_at = time.time() + args.warmup
    ThreadingHTTPServer.request_queue_size = 128  # the default 5 refuses some files when a page asks for 40 at once
    server = ThreadingHTTPServer(('0.0.0.0' if args.lan else '127.0.0.1', args.port), Handler)
    print(f"mock backend: {len(catalog['items'])} examples, http://localhost:{args.port}/api/v1/health", flush=True)
    if args.lan:
        print(f'phone (same Wi-Fi): http://{lan_address()}:{args.port}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
