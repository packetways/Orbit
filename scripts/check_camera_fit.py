"""Test camera_fit.fit_camera where the right camera is known.

usage: python scripts/check_camera_fit.py [--object baseline] [--photo baseline] [--cameras 3]

For each of the 8 "quick" objects: render the object of one config from random cameras (these pictures are the
"photos", so their cameras are known), start the fit from a prediction as wrong as light Idol's (direction up to 30
degrees off, half width 1.0 whatever the crop, distance wrong) and compare the result with the truth.

--object and --photo name configs with saved outputs. The same config tests the search alone. Different ones (the photo
shows the 50-step object, the fit has the 10-step object) also test that small differences in shape do no harm, which is
the real situation: the generated object never equals the photographed one."""
import argparse
import math
import os
import statistics
import time

import numpy as np
import torch
import yaml

import idol_compress  # noqa: F401
from idol_compress.camera_fit import Camera, fit_camera, rasterize
from idol_compress.env import REPO_ROOT
from idol_compress.harness import output_dir
from idol_compress.render import direction, load_ply


def angle_between(a: Camera, b: Camera) -> float:
    dot = float(direction(a.yaw, a.pitch) @ direction(b.yaw, b.pitch))
    return math.degrees(math.acos(min(1.0, max(-1.0, dot))))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--object', default='baseline', help='config whose .ply gets the camera')
    parser.add_argument('--photo', default='baseline', help='config whose .ply is photographed')
    parser.add_argument('--cameras', type=int, default=3)
    args = parser.parse_args()
    with open(os.path.join(REPO_ROOT, 'configs', 'eval_set.yaml'), encoding='utf-8') as f:
        names = [os.path.splitext(n)[0] for n in yaml.safe_load(f)['quick']]
    rng = np.random.default_rng(0)
    rows = []
    print(f'{"object":18s} {"start":>6s} {"direction":>10s} {"half width":>11s} {"centre":>7s} {"IoU":>14s} {"s":>5s}')
    for name in names:
        photographed = load_ply(os.path.join(output_dir(args.photo), f'{name}.ply'))
        splats = load_ply(os.path.join(output_dir(args.object), f'{name}.ply'))
        for _ in range(args.cameras):
            truth = Camera(yaw=rng.uniform(-math.pi, math.pi), pitch=math.radians(rng.uniform(-5, 40)),
                           radius=rng.uniform(1.8, 8), half_width=rng.uniform(0.65, 0.95),
                           cx=0.5 + rng.uniform(-0.04, 0.04), cy=0.5 + rng.uniform(-0.04, 0.04))
            photo, alpha = rasterize(photographed, truth.w2c(), truth.K(1024), 1024)
            start = Camera(yaw=truth.yaw + math.radians(rng.uniform(-30, 30)),
                           pitch=truth.pitch + math.radians(rng.uniform(-10, 10)),
                           radius=float(rng.choice([2.5, 6.0, 1000.0])), half_width=1.0)
            torch.cuda.synchronize()
            t = time.perf_counter()
            fitted, report = fit_camera(splats, photo, alpha > 0.5, start)
            seconds = time.perf_counter() - t
            row = {'direction': angle_between(fitted, truth), 'size': fitted.half_width / truth.half_width - 1,
                   'centre': math.hypot(fitted.cx - truth.cx, fitted.cy - truth.cy), 'seconds': seconds, **report}
            rows.append(row)
            print(f'{name:18s} {angle_between(start, truth):6.1f} {row["direction"]:10.2f} {row["size"] * 100:+10.1f}% '
                  f'{row["centre"] * 100:6.2f}% {report["iou_before"]:6.3f} {report["iou_after"]:6.3f}  {seconds:5.2f}', flush=True)
    angles = [r['direction'] for r in rows]
    print(f'direction error: median {statistics.median(angles):.2f} degrees, largest {max(angles):.1f}, '
          f'within 5 degrees in {sum(a <= 5 for a in angles)} of {len(rows)}')
    print(f'size error: median {statistics.median(abs(r["size"]) for r in rows) * 100:.1f}%, '
          f'largest {max(abs(r["size"]) for r in rows) * 100:.1f}%; seconds: median {statistics.median(r["seconds"] for r in rows):.2f}')
    raise SystemExit(0 if sum(a <= 5 for a in angles) >= 0.9 * len(rows) else 1)


if __name__ == '__main__':
    main()
