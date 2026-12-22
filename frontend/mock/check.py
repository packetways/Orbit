"""Walk through the API of docs/api.md against a running backend and say what matched.

usage: python frontend/mock/check.py [--base http://127.0.0.1:8797] [--real] [--root ORBIT_FOLDER]

Uploads demo pictures, follows each job until it ends, fetches every file the result names, asks for similar
objects, and tries the error cases. Made for the mock backend (server.py), but the same walk works against the real
backend: give its address with --base and --real, which skips the steps that make a job fail on purpose (only the
mock fails on request). Videos: if health says the video worker is on (mock: server.py --video), a video is sent and
followed to its scene (--video-file for a real backend; the mock looks only at the first bytes); if it is off, a video
must get 501. Standard library only."""
import argparse
import json
import os
import sys
import time
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

# frontend/ in the Orbit repository, or the top of packetways/Orbit-frontend; the demo pictures are in the Orbit folder
FRONTEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FRONTEND)
results = []


def check(what: str, ok: bool, detail: str = ''):
    results.append(ok)
    print(f"{'통과' if ok else '실패'}  {what}" + (f'  ({detail})' if detail else ''), flush=True)


def call(base: str, path: str, method: str = 'GET', body: bytes = None, headers: dict = None):
    """-> (status, headers, parsed JSON or raw bytes)"""
    request = Request(base + path, data=body, method=method, headers=headers or {})
    try:
        with urlopen(request, timeout=30) as reply:
            status, head, data = reply.status, reply.headers, reply.read()
    except HTTPError as error:
        status, head, data = error.code, error.headers, error.read()
    if (head.get('Content-Type') or '').startswith('application/json'):
        data = json.loads(data)
    return status, head, data


def upload(base: str, filename: str, data: bytes, fields: dict = None, query: str = '', kind: str = 'photo'):
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (fields or {}).items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                 f'Content-Type: application/octet-stream\r\n\r\n'.encode() + data + b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    return call(base, f'/api/v1/jobs/{kind}' + query, 'POST', b''.join(parts),
                {'Content-Type': f'multipart/form-data; boundary={boundary}'})


def follow(base: str, job_id: str, limit_s: float = 120) -> tuple:
    """Ask every 0.5 s until done/failed. -> (last reply, statuses seen in order, e.g. ['queued', 'running:generate'])
    """
    seen, end = [], time.time() + limit_s
    while time.time() < end:
        _, _, reply = call(base, f'/api/v1/jobs/{job_id}')
        label = reply['status'] + (':' + reply['stage'] if reply.get('stage') else '')
        if not seen or seen[-1] != label:
            seen.append(label)
        if reply['status'] in ('done', 'failed'):
            return reply, seen
        time.sleep(0.5)
    return reply, seen


def check_video(base: str, health: dict, path: str, real: bool):
    data = b'\x00\x00\x00\x18ftypmp42' + bytes(64)
    if path:
        with open(path, 'rb') as f:
            data = f.read()
    status, _, reply = upload(base, 'walk.mp4', data, kind='video')
    if health.get('video_worker', 'disabled') == 'disabled':
        return check('동영상이 꺼져 있으면 -> 501 not_implemented',
                     status == 501 and reply['error']['code'] == 'not_implemented')
    check('동영상 올리기 -> 202, kind video', status == 202 and reply.get('kind') == 'video', json.dumps(reply))
    reply, seen = follow(base, reply['job_id'], 3600 if real else 120)
    stages = [s.split(':')[1] for s in seen if ':' in s]
    check('  단계 4개가 차례로', stages == ['extract_frames', 'find_cameras', 'train', 'saving'], ' -> '.join(seen))
    result = reply.get('result') or {}
    model = result.get('model') or {}
    check('  결과: .sog, camera와 mesh는 null, 장면 수와 시간', reply.get('kind') == 'video' and model.get('format') == 'sog'
          and result.get('camera', 0) is None and result.get('mesh', 0) is None and result.get('frames', 0) > 0
          and result.get('seconds', 0) > 0, f"{result.get('frames')}장, {result.get('seconds')}초")
    status, _, scene = call(base, model.get('url', '/'))
    check('  파일 model.sog', status == 200 and scene[:2] == b'PK' and len(scene) == model.get('bytes'),
          f"{len(scene):,} B, 가우시안 {model.get('gaussians', 0):,}개")
    status, _, similar = call(base, f"/api/v1/jobs/{reply['job_id']}/similar")
    check('  비슷한 물체는 빈 목록', status == 200 and similar.get('items') == [])
    status, _, reply = upload(base, 'note.mp4', b'not a video, only text', kind='video')
    check('동영상이 아닌 파일 -> 400 bad_file', status == 400 and reply['error']['code'] == 'bad_file',
          reply['error']['message'])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', default='http://127.0.0.1:8797')  # localhost tries IPv6 first on Windows: ~2 s a call
    parser.add_argument('--real', action='store_true', help='a real backend: skip the failures on request')
    parser.add_argument('--root', default=ROOT, help='the Orbit folder, for its demo pictures (default: above frontend/)')
    parser.add_argument('--video-file', help='an MP4 or MOV to send (needed for a real backend that takes videos)')
    args = parser.parse_args()
    examples = os.path.join(args.root, 'third_party', 'idol-sdk', 'demo', 'examples')
    base = args.base.rstrip('/')

    status, _, health = call(base, '/api/v1/health')
    check('health', status == 200 and health.get('photo_worker') == 'ready', json.dumps(health))

    photos = [os.path.join(examples, name) for name in ('food-avocado.webp', 'fur-bar-stool.webp')]
    jobs = []
    for path in photos:
        with open(path, 'rb') as f:
            status, _, reply = upload(base, os.path.basename(path), f.read(), {'mode': 'fast'})
        check(f'사진 올리기 {os.path.basename(path)} -> 202', status == 202 and 'job_id' in reply, json.dumps(reply))
        jobs.append(reply)
    check('두 번째 작업은 대기열에서 순번을 받음', jobs[1].get('status') == 'queued' and jobs[1].get('queue_position') == 1,
          f"status={jobs[1].get('status')}, queue_position={jobs[1].get('queue_position')}")

    status, _, reply = call(base, f"/api/v1/jobs/{jobs[0]['job_id']}/similar")
    check('끝나기 전 비슷한 물체 -> 409 not_ready', status == 409 and reply['error']['code'] == 'not_ready')

    start = time.time()
    for job in jobs:
        reply, seen = follow(base, job['job_id'])
        check(f"{job['job_id']} 완료", reply['status'] == 'done', ' -> '.join(seen))
        result = reply.get('result') or {}
        mesh = result.get('mesh') or {}
        files = [('model', result['model']['url'], result['model']['bytes']), ('camera', result['camera']['url'], None),
                 ('input', result['input_url'], None), ('thumbnail', result['thumbnail_url'], None)]
        files += [(f'mesh {kind}', mesh[kind]['url'], mesh[kind]['bytes']) for kind in ('glb', 'stl') if mesh.get(kind)]
        for key, url, want in files:
            status, head, data = call(base, url)
            size = len(data) if isinstance(data, bytes) else len(json.dumps(data))
            check(f'  파일 {key}', status == 200 and (want is None or size == want), f'{url}, {size:,} B')
        check('  내려받을 파일 GLB와 STL', bool(mesh.get('glb')) and bool(mesh.get('stl')),
              f"STL {mesh['stl']['size_mm']} mm" if mesh.get('stl') else 'mesh 없음')
        status, _, similar = call(base, f"/api/v1/jobs/{job['job_id']}/similar?limit=5")
        items = similar.get('items', [])
        scores = [item['similarity'] for item in items]
        check('  비슷한 물체 5개, 점수 큰 순', status == 200 and len(items) == 5 and scores == sorted(scores, reverse=True),
              ', '.join(f"{item['name']} {item['similarity']:.2f}" for item in items))
        if items:
            status, _, _ = call(base, items[0]['model_url'], 'HEAD')
            check('  추천 1위의 3D 파일', status == 200, items[0]['model_url'])
    print(f'  (두 작업 따라가기 {time.time() - start:.1f} s)')

    if not args.real:
        with open(photos[0], 'rb') as f:
            status, _, reply = upload(base, 'photo.webp', f.read(), query='?mock=no_object')
        reply, seen = follow(base, reply['job_id'])
        check('일부러 실패: status failed, error no_object', reply['status'] == 'failed'
              and reply['error']['code'] == 'no_object', ' -> '.join(seen) + ' | ' + reply['error']['message'])

    if not args.real or args.video_file or health.get('video_worker', 'disabled') == 'disabled':
        check_video(base, health, args.video_file, args.real)

    status, _, reply = upload(base, 'note.txt', b'not a picture')
    check('사진이 아닌 파일 -> 400 bad_file', status == 400 and reply['error']['code'] == 'bad_file')
    status, _, reply = upload(base, 'IMG_0001.HEIC', b'\x00\x00\x00\x18ftypheic' + bytes(32))
    check('아이폰 HEIC -> 400 bad_file', status == 400 and reply['error']['code'] == 'bad_file',
          reply['error']['message'])
    status, _, reply = call(base, '/api/v1/jobs/p_00000000_000000_0000')
    check('없는 작업 번호 -> 404 not_found', status == 404 and reply['error']['code'] == 'not_found')
    status, head, _ = call(base, '/api/v1/health', 'OPTIONS', headers={'Origin': 'http://example.invalid'})
    check('허용하지 않은 주소에는 CORS 허락이 없음', head.get('Access-Control-Allow-Origin') is None)

    print(f'\n{sum(results)}/{len(results)} 통과')
    sys.exit(0 if all(results) else 1)


if __name__ == '__main__':
    main()
