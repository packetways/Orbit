"""Try light Idol in the browser: drop a photo, turn the 3D object with the mouse, download the .ply.

usage: python scripts/lite_app.py [--config configs/int8_steps10.yaml] [--port 8791] [--open]

Runs on this computer only (127.0.0.1) and sends nothing to the internet. Results stay in results/outputs/app.
The page shows pictures that gsplat renders here, so it needs no 3D viewer. All GPU work happens in the main thread,
one job at a time: the compiled DiT stays in the thread that compiled it, and a view never competes with a photo."""
import argparse
import io
import json
import math
import os
import queue
import threading
import time
import traceback
import webbrowser
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import idol_compress  # noqa: F401  (sets the torch.compile cache paths before torch is used)
from PIL import Image, UnidentifiedImageError

from idol_compress.env import REPO_ROOT
from idol_compress.grid import to_uint8
from idol_compress.lite import DEFAULT_CONFIG, IdolLite, require_gsplat
from idol_compress.render import load_ply, orbit_cameras, render

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lite_app.html')
EXAMPLES = os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples')
EXAMPLE_NAMES = ['nb-armchair', 'fig-knight', 'toy-train', 'obj-power-drill', 'food-donut', 'iris-scooter']
OUT = os.path.join(REPO_ROOT, 'results', 'outputs', 'app')
VIEW_SIZE, VIEW_FOV, VIEW_DISTANCE = 720, 36, 2.2
MAX_UPLOAD = 60 * 2 ** 20


class App:
    def __init__(self, config: str):
        self.config = config
        self.jobs = queue.Queue()
        self.lock = threading.Lock()
        self.idol = self.splats = self.result = None
        self.state, self.error, self.since = 'loading', None, time.time()

    def status(self) -> dict:
        return {'state': self.state, 'elapsed': round(time.time() - self.since, 1), 'error': self.error,
                'result': self.result}

    def set_state(self, state: str, error: str = None) -> None:
        self.state, self.error, self.since = state, error, time.time()

    def start_photo(self, image: Image.Image, mode: str, seed: int, drop_loose: bool) -> bool:
        """Queue a photo unless one is being made or the models are still loading."""
        with self.lock:
            if self.state != 'ready':
                return False
            self.set_state('working')
        self.jobs.put((lambda: self.make(image, mode, seed, drop_loose), None))
        return True

    def make(self, image: Image.Image, mode: str, seed: int, drop_loose: bool = True) -> None:
        name, first = time.strftime('%Y%m%d-%H%M%S'), self.state == 'warming'
        try:
            made = self.idol.generate(image, OUT, mode=mode, seed=seed, name=name, drop_loose=drop_loose)
            self.splats = load_ply(made.ply_path)
            # start where the photo was taken: the camera's position in Idol's z-up frame
            x, y, z = (row[3] for row in made.camera['c2w'][:3])
            self.result = {'id': name, 'seconds': None if first else round(made.seconds, 1),  # the first one compiles
                           'azimuth': math.degrees(math.atan2(x, y)),
                           'elevation': math.degrees(math.atan2(z, math.hypot(x, y))), 'gaussians': len(self.splats),
                           'mib': round(os.path.getsize(made.ply_path) / 2 ** 20, 1)}
            self.set_state('ready')
        except Exception as error:  # the page must come back to life whatever the photo was
            traceback.print_exc()
            no_object = isinstance(error, ValueError) and 'object' in str(error)
            self.set_state('ready', '사진에서 물체를 찾지 못했습니다. 물체 하나가 크게 나온 사진을 넣어 주세요.' if no_object
                           else f'만들지 못했습니다: {error}')

    def view(self, azimuth: float, elevation: float, zoom: float) -> bytes:
        rgb, _ = render(self.splats, orbit_cameras([azimuth], elevation, VIEW_DISTANCE / zoom), VIEW_FOV, VIEW_SIZE)
        data = io.BytesIO()
        Image.fromarray(to_uint8(rgb[0])).save(data, 'JPEG', quality=90)
        return data.getvalue()

    def on_gpu(self, function):
        """Run function in the main thread and wait for its result."""
        future = Future()
        self.jobs.put((function, future))
        return future.result(timeout=120)

    def run(self) -> None:
        self.idol = IdolLite(self.config)
        self.set_state('warming')  # the first photo compiles; do it with an example so that the user's photo is fast
        self.make(Image.open(os.path.join(EXAMPLES, EXAMPLE_NAMES[0] + '.webp')), 'synthetic', 42)
        print('ready', flush=True)
        while True:
            try:
                function, future = self.jobs.get(timeout=0.5)  # with a timeout, Ctrl+C works on Windows
            except queue.Empty:
                continue
            try:
                value = function()
                if future:
                    future.set_result(value)
            except Exception as error:
                if future:
                    future.set_exception(error)


class Handler(BaseHTTPRequestHandler):
    app: App = None
    hosts = ()

    def log_message(self, *args):
        pass

    def reply(self, code: int, body, kind: str = 'application/json', headers: dict = None) -> None:
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def local(self) -> bool:
        """Only this page may talk to the server, not another website that is open in the browser."""
        origin = self.headers.get('Origin')
        return self.headers.get('Host') in self.hosts and (origin is None or urlsplit(origin).netloc in self.hosts)

    def do_GET(self):
        if not self.local():
            return self.reply(403, {'error': 'local use only'})
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        app = self.app
        if url.path == '/':
            with open(PAGE, 'rb') as f:
                return self.reply(200, f.read(), 'text/html; charset=utf-8')
        if url.path == '/status':
            return self.reply(200, {**app.status(), 'examples': EXAMPLE_NAMES})
        if url.path == '/example' and query.get('name') in EXAMPLE_NAMES:
            with open(os.path.join(EXAMPLES, query['name'] + '.webp'), 'rb') as f:
                return self.reply(200, f.read(), 'image/webp')
        if app.result and url.path == '/view':
            try:
                azimuth, elevation, zoom = (float(query[k]) for k in ('az', 'el', 'zoom'))
                if not all(map(math.isfinite, (azimuth, elevation, zoom))):
                    raise ValueError
            except (KeyError, ValueError):
                return self.reply(400, {'error': 'az, el and zoom must be numbers'})
            elevation, zoom = max(-85.0, min(85.0, elevation)), max(0.5, min(3.0, zoom))
            return self.reply(200, app.on_gpu(lambda: app.view(azimuth, elevation, zoom)), 'image/jpeg')
        if app.result and url.path in ('/ply', '/input'):
            name = app.result['id'] + ('.ply' if url.path == '/ply' else '_input.png')
            with open(os.path.join(OUT, name), 'rb') as f:
                kind = 'application/octet-stream' if url.path == '/ply' else 'image/png'
                headers = {'Content-Disposition': f'attachment; filename="{name}"'} if url.path == '/ply' else None
                return self.reply(200, f.read(), kind, headers)
        self.reply(404, {'error': 'not found'})

    def do_POST(self):
        if not self.local():
            return self.reply(403, {'error': 'local use only'})
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        length = int(self.headers.get('Content-Length') or 0)
        if url.path != '/generate':
            return self.reply(404, {'error': 'not found'})
        if not 0 < length <= MAX_UPLOAD:
            self.close_connection = True
            return self.reply(413, {'error': '사진이 너무 큽니다(60 MB까지).'})
        body = self.rfile.read(length)
        try:
            image = Image.open(io.BytesIO(body))
            image.load()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            return self.reply(400, {'error': '열 수 없는 사진 형식입니다. JPG, PNG, WEBP로 넣어 주세요.'})
        mode = 'synthetic' if query.get('mode') == 'synthetic' else 'real'
        seed = int(query['seed']) if query.get('seed', '').isdecimal() else 42
        if not self.app.start_photo(image, mode, seed % 2 ** 31, query.get('clean') != '0'):
            return self.reply(409, {'error': '아직 준비 중이거나 다른 사진을 만드는 중입니다.'})
        self.reply(202, self.app.status())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', default=DEFAULT_CONFIG, help=f'default: {DEFAULT_CONFIG}')
    parser.add_argument('--port', type=int, default=8791)
    parser.add_argument('--open', action='store_true', help='open the page in the browser')
    args = parser.parse_args()
    require_gsplat()

    Handler.app = App(args.config)
    Handler.hosts = (f'127.0.0.1:{args.port}', f'localhost:{args.port}')
    ThreadingHTTPServer.allow_reuse_address = False  # on Windows "reuse" would let two servers share the port
    address = f'http://localhost:{args.port}'
    try:
        server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    except OSError:
        if args.open:
            webbrowser.open(address)
        raise SystemExit(f'port {args.port} is in use: the page is probably running already at {address} '
                         '(or choose another --port)')
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f'{address}  (loading the models takes 2 to 4 minutes; Ctrl+C or closing this window stops it)', flush=True)
    if args.open:
        webbrowser.open(address)
    try:
        Handler.app.run()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
