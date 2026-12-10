"""Test co3d.py without CO3D data, on made-up frames whose right answer is known.

usage: python scripts/check_co3d_cameras.py [--frames 2] [--conversion-only]

1. Conversion: random cameras in CO3D's format. Points projected by PyTorch3D's written rules (x left, y up, normalised
   units) must land on the same pixels as with opencv_camera()'s matrices. Needs no GPU.
2. Placement: put a saved object into a made-up CO3D world (random size, turn and position), photograph it off-centre in
   a portrait frame, crop it and correct the camera as light Idol does, then ask place_object() where it is. The answer is
   compared with the truth, also from a second viewpoint 60 degrees further round, which light Idol never saw. The
   distance is given, because one photo cannot tell it."""
import argparse
import math
import os
import statistics

import numpy as np
import torch
import yaml
from PIL import Image

import idol_compress  # noqa: F401
from idol_compress.camera_fit import Camera, fit_camera
from idol_compress.co3d import FLIP, opencv_camera, place_object
from idol_compress.env import REPO_ROOT
from idol_compress.harness import output_dir
from idol_compress.lite import PLY_FROM_IDOL, camera_record, crop_box
from idol_compress.render import direction, load_ply, look_at

SIZE = 1024


def random_rotation(rng) -> np.ndarray:
    q, r = np.linalg.qr(rng.normal(size=(3, 3)))
    q = q * np.sign(np.diag(r))
    return q if np.linalg.det(q) > 0 else -q


def check_conversion(rng, n: int = 200) -> float:
    """-> the largest distance in pixels between the two projections"""
    worst = 0.0
    for i in range(n):
        height, width = int(rng.integers(400, 2000)), int(rng.integers(400, 2000))
        view = {'R': random_rotation(rng).tolist(), 'T': [rng.normal(), rng.normal(), rng.uniform(5, 15)],
                'focal_length': rng.uniform(1, 4, 2).tolist(), 'principal_point': rng.uniform(-0.2, 0.2, 2).tolist(),
                'intrinsics_format': ('ndc_isotropic', 'ndc_norm_image_bounds')[i % 2]}
        points = rng.uniform(-1, 1, (50, 3))
        # PyTorch3D: x_ndc = f X / Z + p, +x left and +y up; the image centre is 0
        cam = points @ np.array(view['R']) + np.array(view['T'])
        ndc = np.array(view['focal_length']) * cam[:, :2] / cam[:, 2:] + np.array(view['principal_point'])
        half = np.array([width, height]) / 2
        unit = np.full(2, half.min()) if view['intrinsics_format'] == 'ndc_isotropic' else half
        expected = half - ndc * unit
        w2c, K = opencv_camera(view, (height, width))
        got = (K @ (w2c[:3, :3] @ points.T + w2c[:3, 3:])).T
        worst = max(worst, np.abs(got[:, :2] / got[:, 2:] - expected).max())
    return worst


def as_co3d(w2c: np.ndarray, focal: float, size: tuple) -> dict:
    """An OpenCV camera with a centred principal point -> CO3Dv2's "viewpoint" entry"""
    return {'R': (FLIP @ w2c[:3, :3]).T.tolist(), 'T': (FLIP @ w2c[:3, 3]).tolist(),
            'focal_length': [focal / (min(size) / 2)] * 2, 'principal_point': [0.0, 0.0],
            'intrinsics_format': 'ndc_isotropic'}


@torch.no_grad()
def render_frame(splats, object_to_camera: np.ndarray, K: np.ndarray, size: tuple) -> tuple:
    """object_to_camera may contain a scale; dividing it out leaves the picture as it is."""
    from gsplat import rasterization
    scale = np.cbrt(np.linalg.det(object_to_camera[:3, :3]))
    rigid = object_to_camera.copy()
    rigid[:3] /= scale
    view, k = (torch.tensor(m, dtype=torch.float32, device='cuda')[None] for m in (rigid, K))
    rgb, alpha, _ = rasterization(splats.means, splats.quats, splats.scales, splats.opacities, splats.colors, view, k,
                                  size[1], size[0])
    return rgb[0].clamp(0, 1), alpha[0, ..., 0]


def iou(a: torch.Tensor, b: torch.Tensor) -> float:
    a, b = a > 0.5, b > 0.5
    return ((a & b).sum() / (a | b).sum().clamp_min(1)).item()


def check_placement(rng, frames: int) -> list:
    with open(os.path.join(REPO_ROOT, 'configs', 'eval_set.yaml'), encoding='utf-8') as f:
        names = [os.path.splitext(n)[0] for n in yaml.safe_load(f)['quick']]
    size = (1600, 900)  # height, width: CO3D videos are mostly portrait
    rows = []
    print(f'{"object":18s} {"off axis":>8s} {"turn":>7s} {"size":>7s} {"centre":>7s} {"IoU frame":>10s} {"IoU other view":>15s}')
    for name in names:
        splats = load_ply(os.path.join(output_dir('baseline'), f'{name}.ply'))
        stored = load_ply(os.path.join(output_dir('baseline'), f'{name}.ply'), as_stored=True)
        for _ in range(frames):
            truth = np.eye(4)  # object -> CO3D world
            truth[:3, :3], truth[:3, 3] = rng.uniform(0.3, 5) * random_rotation(rng), rng.uniform(-5, 5, 3)
            scale = np.cbrt(np.linalg.det(truth[:3, :3]))
            yaw, pitch, radius = rng.uniform(-math.pi, math.pi), math.radians(rng.uniform(5, 40)), rng.uniform(2.2, 4)
            focal = rng.uniform(1.6, 2.4) * size[1] / 2
            reach = 0.35 * radius * size[1] / 2 / focal  # how far past the object the camera looks

            def frame(angle):
                """-> CO3D's record of a camera this far round the object"""
                target = torch.tensor(rng.uniform(-reach, reach, 3), dtype=torch.float32)
                camera = look_at(radius * direction(angle, pitch), target).double().numpy()
                world = camera @ np.linalg.inv(truth)      # contains 1 / scale
                world[:3] *= scale                          # CO3D units: a proper rotation again
                return as_co3d(world, focal, size)

            (w2c, K), (w2c2, K2) = (opencv_camera(frame(a), size) for a in (yaw, yaw + math.radians(60)))
            photo, alpha = render_frame(splats, w2c @ truth, K, size)
            _, alpha2 = render_frame(splats, w2c2 @ truth, K2, size)

            # light Idol's side: crop, correct the camera, write the record
            mask = Image.fromarray(((alpha > 0.5).cpu().numpy() * 255).astype(np.uint8))
            box = crop_box(mask, 1.7)
            seen = Image.fromarray((photo.cpu().numpy() * 255).round().astype(np.uint8)).crop(box).resize((SIZE, SIZE), Image.LANCZOS)
            seen_mask = np.asarray(mask.crop(box).resize((SIZE, SIZE), Image.LANCZOS)) >= 128
            start = Camera(yaw + math.radians(rng.uniform(-30, 30)), pitch + math.radians(rng.uniform(-10, 10)), 6.0, 1.0)
            fitted, report = fit_camera(splats, torch.from_numpy(np.asarray(seen, dtype=np.float32) / 255).cuda(),
                                        torch.from_numpy(seen_mask).cuda(), start)
            predicted = {'yaw': start.yaw, 'pitch': start.pitch, 'radius': start.radius,
                         'fov': math.degrees(2 * math.atan(start.half_width / start.radius))}
            record = camera_record(predicted, SIZE, (size[1], size[0]), box, fitted, report)

            centre = (w2c @ truth)[:3, 3]
            placed = place_object(record, w2c, K, np.linalg.norm(centre))
            error = np.linalg.inv(truth) @ placed @ PLY_FROM_IDOL  # the identity if everything is right
            ratio = np.cbrt(np.linalg.det(error[:3, :3]))
            row = {'off': math.degrees(math.acos(centre[2] / np.linalg.norm(centre))),
                   'turn': math.degrees(math.acos(min(1, max(-1, (np.trace(error[:3, :3]) / ratio - 1) / 2)))),
                   'size': ratio - 1, 'centre': np.linalg.norm(error[:3, 3]),
                   'iou': iou(render_frame(stored, w2c @ placed, K, size)[1], alpha),
                   'iou2': iou(render_frame(stored, w2c2 @ placed, K2, size)[1], alpha2)}
            rows.append(row)
            print(f'{name:18s} {row["off"]:7.1f}° {row["turn"]:6.2f}° {row["size"] * 100:+6.1f}% {row["centre"] * 100:6.1f}% '
                  f'{row["iou"]:10.3f} {row["iou2"]:15.3f}', flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--frames', type=int, default=2, help='made-up photos per object')
    parser.add_argument('--conversion-only', action='store_true')
    args = parser.parse_args()
    rng = np.random.default_rng(0)
    worst = check_conversion(rng)
    print(f'conversion: largest difference {worst:.1e} pixels over 200 cameras')
    good = worst < 1e-6
    if not args.conversion_only:
        rows = check_placement(rng, args.frames)
        median = {k: statistics.median(abs(r[k]) for r in rows) for k in rows[0]}
        print(f'median: turn {median["turn"]:.2f} degrees, size {median["size"] * 100:.1f}%, centre {median["centre"] * 100:.1f}% '
              f'of the object, IoU {median["iou"]:.3f}, from the other view {median["iou2"]:.3f}; '
              f'largest turn {max(r["turn"] for r in rows):.1f} degrees')
        good = good and median['turn'] < 3 and median['iou2'] > 0.9
    print('OK' if good else 'FAILED')
    raise SystemExit(0 if good else 1)


if __name__ == '__main__':
    main()
