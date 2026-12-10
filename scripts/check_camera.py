"""Check the input-view camera convention against real Idol outputs (needs the baseline run, i.e. DINOv3).

usage: python scripts/check_camera.py [--config-name baseline] [--images 8]

Idol predicts the input camera as yaw/pitch/radius/fov (idol/camera.py). render.input_camera places the camera at
radius * direction(yaw, pitch) looking at the centre. If that is right, the silhouette rendered from it overlaps
the model's input image far better than the alternatives (camera on the opposite side, mirrored axes).

The last variant checks the size: on 2026-12-04 the direction was right but the object rendered about 0.67x too
small (best distance factor 0.68 +- 0.07 over 16 objects, not one constant), so the *_in metrics are not used for
conclusions yet (docs/compression.md, "측정 조건과 한계")."""
import argparse
import json
import os

import torch

import idol_compress  # noqa: F401
from idol_compress.harness import _load_input, output_dir
from idol_compress.metrics import iou
from idol_compress.render import direction, load_ply, look_at, render

VARIANTS = {
    'radius * d (used)': lambda d: d,
    'opposite side   ': lambda d: -d,
    'mirror x        ': lambda d: d * torch.tensor([-1.0, 1, 1]),
    'mirror y        ': lambda d: d * torch.tensor([1.0, -1, 1]),
    'distance x0.68  ': lambda d: d * 0.68,  # size check, not a direction
}
DIRECTIONS = [k for k in VARIANTS if not k.startswith('distance')]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config-name', default='baseline')
    parser.add_argument('--images', type=int, default=8)
    args = parser.parse_args()
    folder = output_dir(args.config_name)
    names = sorted(n[:-4] for n in os.listdir(folder) if n.endswith('.ply'))[:args.images]
    scores = {k: [] for k in VARIANTS}
    for name in names:
        splats = load_ply(os.path.join(folder, f'{name}.ply'))
        with open(os.path.join(folder, f'{name}_camera.json')) as f:
            cam = json.load(f)
        _, mask = _load_input(os.path.join(folder, f'{name}_input.png'), 256)
        for key, variant in VARIANTS.items():
            eye = cam['radius'] * variant(direction(cam['yaw'], cam['pitch']))
            _, alpha = render(splats, look_at(eye)[None], cam['fov'], 256)
            scores[key].append(iou(alpha > 0.5, mask))
    for key, values in scores.items():
        print(f'{key}  mean IoU {sum(values) / len(values):.3f}  ' + ' '.join(f'{v:.2f}' for v in values))
    mean = {k: sum(v) / len(v) for k, v in scores.items()}
    best = max(DIRECTIONS, key=mean.get)
    print('direction OK' if best.startswith('radius * d') else f'direction WRONG: best is "{best.strip()}"')
    if mean['distance x0.68  '] > mean['radius * d (used)'] + 0.05:
        print('size WRONG: the object renders smaller than in the input (a 0.68x distance fits better), '
              'so lpips_in / psnr_in / clip_in / iou_in mostly measure that; see docs/compression.md')


if __name__ == '__main__':
    main()
