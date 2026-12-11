"""Serve frontend/ for trying the 3D viewer in a PC or phone browser.

usage: python scripts/serve_viewer.py [--port 8795] [--lan]

Without --lan only this computer can open it (http://localhost:8795/viewer/demo.html). With --lan a phone on the same
Wi-Fi can open it at the printed address; Windows may ask once whether to let Python through the firewall. Only files
under frontend/ are served. Standard library only, so any Python works.

The MIME types are set here because Windows can map .js to text/plain in the registry, and browsers refuse to run a
module script served as text/plain."""
import argparse
import functools
import os
import socket
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'frontend')
TYPES = {'.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.html': 'text/html',
         '.css': 'text/css', '.wasm': 'application/wasm', '.png': 'image/png', '.jpg': 'image/jpeg',
         '.webp': 'image/webp', '.ply': 'application/octet-stream', '.spz': 'application/octet-stream',
         '.sog': 'application/octet-stream', '.splat': 'application/octet-stream', '.glb': 'model/gltf-binary'}


class Handler(SimpleHTTPRequestHandler):
    def guess_type(self, path):
        return TYPES.get(os.path.splitext(path)[1].lower(), 'application/octet-stream')

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')  # an edited file shows on the next reload
        super().end_headers()

    def log_message(self, *args):
        pass


def lan_address() -> str:
    """The address other devices on the network reach this computer at (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1', 9))  # documentation range: only picks the outgoing interface
            return s.getsockname()[0]
        except OSError:
            return '127.0.0.1'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=8795)
    parser.add_argument('--lan', action='store_true', help='let devices on the same Wi-Fi open it')
    args = parser.parse_args()
    host = '0.0.0.0' if args.lan else '127.0.0.1'
    server = ThreadingHTTPServer((host, args.port), functools.partial(Handler, directory=ROOT))
    print(f'http://localhost:{args.port}/viewer/demo.html  (meshes: /viewer/glb.html)', flush=True)
    if args.lan:
        print(f'phone (same Wi-Fi): http://{lan_address()}:{args.port}/viewer/demo.html  (meshes: /viewer/glb.html)',
              flush=True)
    print('Ctrl+C stops it', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
