"""Make the one scene the mock backend gives for every video (server.py --video): frontend/samples/mock/video/.

usage (from the repository root):
  .venv\\Scripts\\python.exe frontend\\mock\\prepare_video.py --ply SPLAT.ply --recon FOLDER --licenses FOLDER --seconds 921
      [--gaussians 300000] [--harmonics 2] [--radius 15] [--tool "npx --yes @playcanvas/splat-transform"]

--ply    a 3DGS file trained from a video (LichtFeld Studio)
--recon  the folder its cameras came from (FeedForward): sparse/0/images.txt, images/, MODEL_USAGE_NOTICE.txt
--licenses  the folder with the model's terms (FAIR-Noncommercial-Research-License-v1.txt, DINOv3-License.txt)
--seconds   what the video took to become the file (cameras + training), shown on the result screen

The file is put in the frame docs/api.md 6 asks for, so the page needs nothing but the file: 0 is what the cameras
looked at, "up" is -y (as in a photo's .ply), the first camera stands at +z (the side a
photo's 3D is first seen from), the cameras are 1 away on average. Then
it is cut to a ball, nearly clear Gaussians are dropped, it is simplified and written as .sog (version 2: the viewer's
Spark 2.4.0 reads that). Needs Node.js and @playcanvas/splat-transform (MIT; 3.13.1 was used), which makes .sog on the
graphics card.

Nothing here goes to git (frontend/samples/ is ignored). The scene is under the reconstruction model's terms (LoopMap:
FAIR Noncommercial Research License), so its notice and terms are copied beside it and must go wherever it goes."""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image

FRONTEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(FRONTEND, 'samples', 'mock', 'video')
TERMS = ('FAIR-Noncommercial-Research-License-v1.txt', 'DINOv3-License.txt')


def read_cameras(path: str):
    """COLMAP images.txt -> positions (n, 3), camera-to-world turns (n, 3, 3; columns right, down, forward), names."""
    places, turns, names = [], [], []
    with open(path, encoding='utf-8') as f:
        for line in f:
            row = line.split()
            if line.startswith('#') or len(row) < 10 or not row[9].lower().endswith(('.png', '.jpg', '.jpeg')):
                continue  # comments, and the points seen by each picture
            w, x, y, z = map(float, row[1:5])
            turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                             [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                             [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]).T
            places.append(-turn @ np.array(list(map(float, row[5:8]))))
            turns.append(turn)
            names.append(row[9])
    return np.array(places), np.array(turns), names


def scene_frame(places, turns):
    """-> (what the cameras looked at, the turn into the agreed frame, the scale)."""
    up = np.linalg.svd(turns[:, :, 0])[2][-1]  # square to every camera's sideways axis: a level camera's "up"
    up *= np.sign(up @ -turns[:, :, 1].mean(0))
    left = np.eye(3) - turns[:, :, 2, None] * turns[:, None, :, 2]  # the point nearest to every line of sight
    middle = np.linalg.solve(left.sum(0), (left @ places[:, :, None]).sum(0)[:, 0])
    first = places[0] - middle
    first -= (first @ up) * up
    first /= np.linalg.norm(first)
    return middle, np.stack([np.cross(first, up), -up, first]), 1 / np.linalg.norm(places - middle, axis=1).mean()


def actions(middle, turn, scale) -> list:
    """The same move as splat-transform's options. It moves and turns a .ply in PlayCanvas's frame, which is the file's
    turned half a turn about z."""
    half = np.diag([-1.0, -1.0, 1.0])
    t, m = half @ -middle, half @ turn @ half
    x, y, z = np.degrees([np.arctan2(m[2, 1], m[2, 2]), -np.arcsin(m[2, 0]), np.arctan2(m[1, 0], m[0, 0])])
    return ['-t', ','.join(f'{v:.6f}' for v in t), '-r', f'{x:.5f},0,0', '-r', f'0,{y:.5f},0', '-r', f'0,0,{z:.5f}',
            '-s', f'{scale:.6f}']


def gaussians(path: str) -> int:
    with open(path, 'rb') as f:
        for line in f:
            if line.startswith(b'element vertex'):
                return int(line.split()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--ply', required=True)
    parser.add_argument('--recon', required=True)
    parser.add_argument('--licenses', required=True)
    parser.add_argument('--seconds', type=float, required=True)
    parser.add_argument('--gaussians', type=int, default=300000)
    parser.add_argument('--harmonics', type=int, choices=(0, 1, 2, 3), default=2, help='how finely colour changes with the direction')
    parser.add_argument('--radius', type=float, default=15, help='how much to keep, in camera distances')
    parser.add_argument('--tool', default='npx --yes @playcanvas/splat-transform')
    args = parser.parse_args()
    tool = shlex.split(args.tool)
    tool[0] = shutil.which(tool[0]) or tool[0]  # npx is npx.cmd on Windows
    for path in [args.ply, os.path.join(args.recon, 'MODEL_USAGE_NOTICE.txt')] + [os.path.join(args.licenses, t) for t in TERMS]:
        if not os.path.isfile(path):
            raise SystemExit(f'no {path}')

    places, turns, names = read_cameras(os.path.join(args.recon, 'sparse', '0', 'images.txt'))
    move = actions(*scene_frame(places, turns))
    os.makedirs(OUT, exist_ok=True)
    scene = os.path.join(OUT, 'scene.sog')
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        cut, light = os.path.join(work, 'cut.ply'), os.path.join(work, 'light.ply')
        run = lambda *a: subprocess.run([*tool, '-w', '-q', *a], check=True)
        run(args.ply, *move, '-S', f'0,0,0,{args.radius}', '-V', 'opacity,gt,0.02', cut)
        run(cut, light, '-d', str(min(args.gaussians, gaussians(cut))))  # simplifying must be the last thing done to a .ply
        run(light, '-H', str(args.harmonics), scene, '--sog-version', '2')
        count = gaussians(light)
    shutil.copy(os.path.join(args.recon, 'MODEL_USAGE_NOTICE.txt'), OUT)
    for name in TERMS:
        shutil.copy(os.path.join(args.licenses, name), OUT)
    with Image.open(os.path.join(args.recon, 'images', names[0])) as picture:
        side = min(picture.size)
        left, top = (picture.width - side) // 2, (picture.height - side) // 2
        picture.convert('RGB').crop((left, top, left + side, top + side)).resize((256, 256)).save(os.path.join(OUT, 'thumb.jpg'), quality=85)
    info = {'bytes': os.path.getsize(scene), 'gaussians': count, 'frames': len(names), 'seconds': args.seconds}
    with open(os.path.join(OUT, 'scene.json'), 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=1)
    print(f"{scene}: {info['bytes'] / 1e6:.1f} MB, {count:,} Gaussians from {len(names)} frames")


if __name__ == '__main__':
    main()
