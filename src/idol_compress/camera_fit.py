"""Correct the camera Idol predicts for the input photo, so that the generated object renders onto the photo.

Why: the predicted camera cannot be used as it is (docs/idol-lite.md, section 5). Its view is too wide, because the
model's half width hardly follows how tightly the photo was cropped (the original Idol does this too), and at 10 steps
its direction is about 20 degrees off.

How: the prediction is only the starting point. fit_camera moves the camera around the object, renders, and keeps what
matches the photo's colours best:
  1. coarse: all yaws in steps of 15 degrees and three pitches, size and position matched by the silhouettes
  2. fine: from the best three, yaw, pitch, distance, size and position one after the other with shrinking steps
The object itself is never changed. The camera keeps looking at the object's centre without roll, as Idol's does; the
position in the picture is corrected with the principal point (cx, cy), which is what cropping a photo moves."""
import math
from dataclasses import dataclass

import numpy as np
import torch

from .render import Splats, direction, look_at

COARSE, FINE = 256, 512         # resolutions of the two searches
RELIABLE_IOU = 0.85             # below this the object's shape differs from the photo (or it is all thin parts)
RADIUS_RANGE = (1.2, 1000.0)    # 1000 = Idol's orthographic camera
NEAR_DEG = 45                   # light Idol's prediction was at most 34 degrees off sideways (docs/idol-lite.md)
FAR_GAIN = 0.8                  # a camera further away must lower the error by at least 20%
FINALISTS = 3


@dataclass(frozen=True)
class Camera:
    """A camera that looks at the object's centre. Lengths in object units, cx and cy as a fraction of the image."""
    yaw: float                  # radians, Idol's convention (render.direction)
    pitch: float
    radius: float
    half_width: float           # half of the view's width at the object's centre
    cx: float = 0.5
    cy: float = 0.5

    def w2c(self) -> np.ndarray:
        """World to camera, OpenCV axes, Idol's z-up object frame."""
        return look_at(self.radius * direction(self.yaw, self.pitch)).double().numpy()

    def K(self, size: int) -> np.ndarray:
        focal = size / 2 * self.radius / self.half_width
        return np.array([[focal, 0, self.cx * size], [0, focal, self.cy * size], [0, 0, 1]])

    @staticmethod
    def from_idol(idol: dict) -> 'Camera':
        """idol: the SDK's camera dict (yaw, pitch, radius, fov in degrees)."""
        return Camera(idol['yaw'], idol['pitch'], idol['radius'], idol['radius'] * math.tan(math.radians(idol['fov']) / 2))


@torch.no_grad()
def rasterize(splats: Splats, w2c: np.ndarray, K: np.ndarray, size: int) -> tuple:
    """-> rgb on black [size, size, 3], alpha [size, size]"""
    from gsplat import rasterization
    view, k = (torch.tensor(m, dtype=torch.float32, device=splats.means.device)[None] for m in (w2c, K))
    rgb, alpha, _ = rasterization(splats.means, splats.quats, splats.scales, splats.opacities, splats.colors,
                                  view, k, size, size)
    return rgb[0].clamp(0, 1), alpha[0, ..., 0]


def extent(mask: torch.Tensor) -> tuple:
    """Silhouette -> centre (x, y) and size (square root of the area) as fractions of the image; None if empty."""
    ys, xs = torch.nonzero(mask, as_tuple=True)
    if len(xs) == 0:
        return None
    n = mask.shape[0]
    return (xs.float().mean().item() + 0.5) / n, (ys.float().mean().item() + 0.5) / n, math.sqrt(len(xs)) / n


def overlap(a: torch.Tensor, b: torch.Tensor) -> float:
    return ((a & b).sum() / (a | b).sum().clamp_min(1)).item()


class _Matcher:
    """Scores cameras against one photo at one resolution."""

    def __init__(self, splats: Splats, photo: torch.Tensor, mask: torch.Tensor, size: int):
        def shrink(x):  # [H, W, C] -> [size, size, C]
            return torch.nn.functional.interpolate(x.permute(2, 0, 1)[None], (size, size), mode='area')[0].permute(1, 2, 0)
        self.splats, self.size = splats, size
        self.photo, self.mask = shrink(photo), shrink(mask.float()[..., None])[..., 0] > 0.5
        self.want = extent(self.mask)

    def render(self, camera: Camera) -> tuple:
        return rasterize(self.splats, camera.w2c(), camera.K(self.size), self.size)

    def error(self, camera: Camera) -> float:
        rgb, alpha = self.render(camera)
        return ((rgb - self.photo).abs().mean() + (alpha - self.mask.float()).abs().mean()).item()

    def iou(self, camera: Camera) -> float:
        return overlap(self.render(camera)[1] > 0.5, self.mask)

    def placed(self, camera: Camera) -> Camera:
        """The same view direction and distance, zoomed and shifted so that the silhouettes' areas and centres agree."""
        for _ in range(2):
            silhouette = self.render(camera)[1] > 0.5
            seen = extent(silhouette)
            if seen is None:
                return camera
            zoom = self.want[2] / seen[2]
            camera = Camera(camera.yaw, camera.pitch, camera.radius, camera.half_width / zoom,
                            (camera.cx - seen[0]) * zoom + self.want[0], (camera.cy - seen[1]) * zoom + self.want[1])
            edge = silhouette[0].any() | silhouette[-1].any() | silhouette[:, 0].any() | silhouette[:, -1].any()
            if not edge:  # cut off by the image border = measured too small: once more
                break
        return camera


def _moved(camera: Camera, key: str, step: float) -> Camera:
    values = dict(vars(camera))
    if key in ('radius', 'half_width'):
        values[key] *= 2 ** step
    else:
        values[key] += step
    values['radius'] = min(max(values['radius'], RADIUS_RANGE[0]), RADIUS_RANGE[1])
    values['pitch'] = min(max(values['pitch'], -1.5), 1.5)
    return Camera(**values)


def _descend(matcher: _Matcher, best: Camera, levels) -> tuple:
    """Change one value at a time while that lowers the error; each level halves the steps. -> camera, error"""
    error = matcher.error(best)
    steps = {'yaw': math.radians(8), 'pitch': math.radians(8), 'radius': 0.5, 'half_width': 0.04, 'cx': 0.01, 'cy': 0.01}
    for level in levels:
        for _ in range(4):
            improved = False
            for key, step in steps.items():
                for sign in (1, -1):
                    camera = _moved(best, key, sign * step / 2 ** level)
                    options = [camera]
                    if key in ('yaw', 'pitch', 'radius'):  # these also change the silhouette: match it again as well
                        options.append(matcher.placed(camera))
                    errors = [matcher.error(c) for c in options]
                    if min(errors) < error:
                        error = min(errors)
                        best, improved = options[errors.index(error)], True
                        break
            if not improved:
                break
    return best, error


def fit_camera(splats: Splats, photo: torch.Tensor, mask: torch.Tensor, start: Camera) -> tuple:
    """splats: the object in Idol's frame (render.load_ply). photo [H, H, 3] in 0..1 on black, mask [H, H] bool: the
    image the model saw and its object. -> the corrected Camera, a report for the JSON file."""
    coarse, fine = (_Matcher(splats, photo, mask, size) for size in (COARSE, FINE))
    if fine.want is None or coarse.want is None:
        raise ValueError('the mask has no object')
    iou_before = fine.iou(start)

    # 1. coarse. Objects that look alike all round match from many sides, so leave the prediction's neighbourhood only
    # for a clearly better match
    near, far = [], []
    for yaw in range(-180, 180, 15):
        for pitch in (-15, 0, 15):
            camera = coarse.placed(_moved(_moved(start, 'yaw', math.radians(yaw)), 'pitch', math.radians(pitch)))
            (near if abs(yaw) <= NEAR_DEG else far).append((coarse.error(camera), camera))
    near, far = (sorted(group, key=lambda t: t[0]) for group in (near, far))
    chosen = far if far[0][0] < near[0][0] * FAR_GAIN else near

    # 2. fine, from the best few: first with large steps on the small picture, then the winner alone with small ones
    finalists = []
    for _, camera in chosen[:FINALISTS]:
        options = [camera]
        options += [coarse.placed(_moved(camera, 'radius', math.log2(r / camera.radius))) for r in (2.0, 3.5, 7.0)]
        finalists.append(_descend(coarse, min(options, key=coarse.error), levels=range(0, 2)))
    best, _ = _descend(fine, min(finalists, key=lambda f: f[1])[0], levels=range(1, 6))

    iou_after = fine.iou(best)
    if iou_after < iou_before:  # never hand out something worse than the prediction
        best, iou_after = start, iou_before
    turn = math.degrees(best.yaw - start.yaw)
    return best, {
        'iou_before': round(iou_before, 4), 'iou_after': round(iou_after, 4), 'reliable': iou_after >= RELIABLE_IOU,
        'yaw_change_deg': round((turn + 180) % 360 - 180, 2),
        'pitch_change_deg': round(math.degrees(best.pitch - start.pitch), 2),
        'half_width_before': round(start.half_width, 4), 'half_width_after': round(best.half_width, 4),
    }
