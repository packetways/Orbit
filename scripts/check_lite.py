"""Overlay check of light Idol's output files: does <name>.ply, rendered with the camera in <name>_camera.json, land on
the object in <name>_input.png?

usage: python scripts/check_lite.py <output folder of idol_lite.py> [--overlay DIR] [--csv FILE]

Reads the files the way docs/idol-lite.md tells a user to: the .ply coordinates as stored, with ply.w2c and the
intrinsics from the JSON. Needs gsplat (scripts/build_gsplat.py). Per photo:

  IoU        silhouette overlap as it is (1 = position, size and direction all right)
  shift      distance between the silhouette centres, in % of the image width
  yaw, pitch how many degrees the camera must turn around the object (sideways, up) to match the photo's colours best,
             searched in steps of 4; the silhouette is moved and scaled onto the photo's first, so that a wrong size
             does not count as a wrong direction. Within 4 = right. Meaningless for objects that look alike all round
  size       rendered size / size in the photo from that best direction (square root of the silhouette areas)
  IoU fit    overlap after correcting direction, size and position: what is left is the object's shape. Low (< 0.85)
             means that the object differs from the photo and the columns before it are not reliable
  half width half of the view's width at the object, in object units: distance x image width / 2 / fx.
             Times size = the half width that would be right
  frames     largest pixel difference between this render and one in Idol's own frame (w2c, coordinates turned back):
             about 0 = the two camera matrices in the JSON describe the same camera"""
import argparse
import csv
import json
import math
import os
import statistics

import numpy as np
import torch
from PIL import Image

import idol_compress  # noqa: F401
from idol_compress.camera_fit import rasterize
from idol_compress.lite import CAMERA_FORMAT
from idol_compress.metrics import iou
from idol_compress.render import direction, load_ply, look_at

RES = 512


def extent(mask: torch.Tensor) -> tuple:
    """Silhouette -> centre (x, y) and size (square root of the area), in pixels."""
    ys, xs = torch.nonzero(mask, as_tuple=True)
    if len(xs) == 0:
        return None
    return xs.float().mean().item(), ys.float().mean().item(), math.sqrt(len(xs))


def fit(rgb: torch.Tensor, alpha: torch.Tensor, target: torch.Tensor) -> tuple:
    """Move and scale the render so that its silhouette has the target's centre and area."""
    a, b = extent(alpha > 0.5), extent(target)
    if a is None or b is None:
        return rgb, alpha
    scale = a[2] / b[2]
    grid = torch.arange(RES, device=alpha.device).float()
    x = (grid - b[0]) * scale + a[0]
    y = (grid - b[1]) * scale + a[1]
    yy, xx = torch.meshgrid(y, x, indexing='ij')
    where = torch.stack([(xx + 0.5) / RES * 2 - 1, (yy + 0.5) / RES * 2 - 1], -1)[None]
    stack = torch.cat([rgb, alpha[..., None]], -1).permute(2, 0, 1)[None]
    out = torch.nn.functional.grid_sample(stack, where, align_corners=False)[0].permute(1, 2, 0)
    return out[..., :3], out[..., 3]


def turned(c2w: np.ndarray, yaw_deg: float, pitch_deg: float) -> np.ndarray:
    """w2c in Idol's frame after moving the saved camera around the object."""
    x, y, z = c2w[:3, 3]
    radius = math.sqrt(x * x + y * y + z * z)
    pitch = min(max(math.asin(z / radius) + math.radians(pitch_deg), -1.5), 1.5)
    return look_at(radius * direction(math.atan2(x, y) + math.radians(yaw_deg), pitch)).numpy()


def check(folder: str, name: str, overlay: str = None) -> dict:
    with open(os.path.join(folder, f'{name}_camera.json'), encoding='utf-8') as f:
        cam = json.load(f)
    if cam.get('format') != CAMERA_FORMAT:
        raise SystemExit(f'{name}_camera.json is not "{CAMERA_FORMAT}"; make the files with scripts/idol_lite.py')
    k = cam['intrinsics']
    s = RES / k['width']
    K = np.array([[k['fx'] * s, 0, k['cx'] * s], [0, k['fy'] * s, k['cy'] * s], [0, 0, 1]])
    photo = Image.open(os.path.join(folder, f'{name}_input.png')).convert('RGB').resize((RES, RES), Image.BOX)
    photo = torch.from_numpy(np.asarray(photo, dtype=np.float32) / 255.0).cuda()
    target = photo.amax(-1) > 0.01  # the input is composited on black: non-black = object (approximate)

    c2w = np.array(cam['c2w'])
    path = os.path.join(folder, f'{name}.ply')
    stored, idol = load_ply(path, as_stored=True), load_ply(path)
    rgb, alpha = rasterize(stored, np.array(cam['ply']['w2c']), K, RES)
    rgb_idol, _ = rasterize(idol, np.array(cam['w2c']), K, RES)
    seen, want = extent(alpha > 0.5), extent(target)
    if seen is None:
        raise SystemExit(f'{name}: nothing visible from the saved camera')

    def colour_error(turn: tuple) -> float:
        return (fit(*rasterize(idol, turned(c2w, *turn), K, RES), target)[0] - photo).abs().mean().item()

    yaw, pitch = min(((y, p) for y in range(-180, 180, 15) for p in (-15, 0, 15)), key=colour_error)
    yaw, pitch = min(((yaw + y, pitch + p) for y in range(-12, 13, 4) for p in range(-12, 13, 4)), key=colour_error)
    best_rgb, best_alpha = rasterize(idol, turned(c2w, yaw, pitch), K, RES)
    fitted_rgb, fitted_alpha = fit(best_rgb, best_alpha, target)
    if overlay:
        os.makedirs(overlay, exist_ok=True)

        def outline(r, a):  # photo in grey, rendered silhouette in red, photo's silhouette in green
            grey = photo.mean(-1, keepdim=True).expand(-1, -1, 3) * 0.6
            tint = torch.stack([(a > 0.5).float(), target.float(), torch.zeros_like(a)], -1) * 0.4
            return (grey + tint).clamp(0, 1)

        sheet = torch.cat([photo, rgb, outline(rgb, alpha), outline(fitted_rgb, fitted_alpha)], 1)
        Image.fromarray((sheet.cpu().numpy() * 255).astype(np.uint8)).save(os.path.join(overlay, f'{name}_overlay.png'))
    return {
        'name': name,
        'iou': iou((alpha > 0.5)[None], target[None]),
        'shift_pct': math.hypot(seen[0] - want[0], seen[1] - want[1]) / RES * 100,
        'yaw_deg': (yaw + 180) % 360 - 180,
        'pitch_deg': pitch,
        'size': extent(best_alpha > 0.5)[2] / want[2],
        'iou_fit': iou((fitted_alpha > 0.5)[None], target[None]),
        'half_width': float(np.linalg.norm(c2w[:3, 3])) * RES / 2 / K[0, 0],
        'frames_diff': (rgb - rgb_idol).abs().max().item(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder')
    parser.add_argument('--overlay', default=None, help='write <name>_overlay.png here: photo | render | both '
                                                        'silhouettes (green photo, red render) | corrected')
    parser.add_argument('--csv', default=None)
    args = parser.parse_args()
    names = sorted(n[:-len('_camera.json')] for n in os.listdir(args.folder) if n.endswith('_camera.json'))
    if not names:
        raise SystemExit(f'error: no *_camera.json in {args.folder}')
    print(f'{"name":24s} {"IoU":>6s} {"shift":>6s} {"yaw":>5s} {"pitch":>5s} {"size":>6s} {"IoU fit":>8s} '
          f'{"half width":>11s} {"frames":>8s}')
    rows = []
    for name in names:
        r = check(args.folder, name, args.overlay)
        rows.append(r)
        print(f'{name[:24]:24s} {r["iou"]:6.3f} {r["shift_pct"]:5.1f}% {r["yaw_deg"]:+5d} {r["pitch_deg"]:+5d} '
              f'{r["size"]:6.3f} {r["iou_fit"]:8.3f} {r["half_width"]:11.3f} {r["frames_diff"]:8.1e}', flush=True)
    good = [r for r in rows if r['iou_fit'] >= 0.85]
    print(f'{len(good)} of {len(rows)} photos with IoU fit >= 0.85' + (':' if good else ''))
    if good:
        def mean(key):
            return statistics.mean(r[key] for r in good)

        def middle(key):
            return statistics.median(abs(r[key]) for r in good)

        print(f'  mean IoU {mean("iou"):.3f} as it is, {mean("iou_fit"):.3f} corrected; mean shift {mean("shift_pct"):.1f}%')
        print(f'  direction: median error {middle("yaw_deg"):.0f} degrees sideways, {middle("pitch_deg"):.0f} up or down; '
              f'largest {max(abs(r["yaw_deg"]) for r in good)} sideways')
        print(f'  size: mean {mean("size"):.3f}, within 10% in {sum(abs(r["size"] - 1) <= 0.1 for r in good)}')
    if args.csv:
        with open(args.csv, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    if max(r['frames_diff'] for r in rows) > 0.05:
        raise SystemExit('FRAMES DIFFER: w2c and ply.w2c do not describe the same camera')


if __name__ == '__main__':
    main()
