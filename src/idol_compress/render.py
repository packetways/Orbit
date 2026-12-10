"""Evaluation renders of Idol .ply files with gsplat, in Idol's own object frame.

Idol's Gaussians live in a z-up frame inside [-0.5, 0.5]^3; Gaussian.save_ply turns them by +90 degrees about x,
(x, y, z) -> (x, -z, y), for PLY viewers. load_ply undoes that, so cameras here use the same frame as the camera
Idol predicts for the input image (yaw = atan2(dx, dy), pitch = asin(dz), see idol/camera.py)."""
import math
from dataclasses import dataclass

import numpy as np
import torch
from plyfile import PlyData

SH_C0 = 0.28209479177387814
_UNDO_PLY_ROTATION = torch.tensor([math.sqrt(0.5), -math.sqrt(0.5), 0.0, 0.0])  # inverse of the save_ply turn


@dataclass
class Splats:
    means: torch.Tensor      # [N, 3] z-up object frame
    quats: torch.Tensor      # [N, 4] (w, x, y, z), unit
    scales: torch.Tensor     # [N, 3]
    opacities: torch.Tensor  # [N]
    colors: torch.Tensor     # [N, 3] RGB from the degree-0 spherical harmonics

    def __len__(self):
        return self.means.shape[0]


def quat_multiply(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    aw, ax, ay, az = a.unbind(-1)
    bw, bx, by, bz = b.unbind(-1)
    return torch.stack([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                        aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw], -1)


def load_ply(path: str, device='cuda', as_stored: bool = False) -> Splats:
    """as_stored: keep the file's own coordinates instead of turning them back to Idol's z-up frame."""
    v = PlyData.read(path)['vertex']

    def cols(*names):
        return torch.from_numpy(np.stack([np.asarray(v[n], dtype=np.float32) for n in names], 1)).to(device)

    x, y, z = cols('x', 'y', 'z').unbind(1)
    quats = torch.nn.functional.normalize(cols('rot_0', 'rot_1', 'rot_2', 'rot_3'), dim=1)
    return Splats(
        means=torch.stack([x, y, z] if as_stored else [x, z, -y], 1),  # PLY (x, -z, y) back to (x, y, z)
        quats=quats if as_stored else quat_multiply(_UNDO_PLY_ROTATION.to(device).expand_as(quats), quats),
        scales=cols('scale_0', 'scale_1', 'scale_2').exp(),
        opacities=torch.sigmoid(cols('opacity')[:, 0]),
        colors=(0.5 + SH_C0 * cols('f_dc_0', 'f_dc_1', 'f_dc_2')).clamp(0, 1),
    )


def direction(azimuth: float, elevation: float) -> torch.Tensor:
    """Unit vector from the object centre, Idol's convention: azimuth (yaw) from +y towards +x, elevation (pitch)
    towards +z; radians."""
    return torch.tensor([math.sin(azimuth) * math.cos(elevation), math.cos(azimuth) * math.cos(elevation),
                         math.sin(elevation)])


def look_at(eye: torch.Tensor, target=None, up=(0.0, 0.0, 1.0)) -> torch.Tensor:
    """World-to-camera matrix, OpenCV camera axes (x right, y down, z forward), z-up world."""
    target = torch.zeros(3) if target is None else target
    forward = torch.nn.functional.normalize(target - eye, dim=0)
    right = torch.linalg.cross(forward, torch.tensor(up))
    if right.norm() < 1e-6:  # looking straight up or down
        right = torch.linalg.cross(forward, torch.tensor([0.0, 1.0, 0.0]))
    right = torch.nn.functional.normalize(right, dim=0)
    down = torch.linalg.cross(forward, right)
    rotation = torch.stack([right, down, forward])
    w2c = torch.eye(4)
    w2c[:3, :3] = rotation
    w2c[:3, 3] = -rotation @ eye
    return w2c


def orbit_cameras(azimuths_deg, elevation_deg: float, distance: float) -> torch.Tensor:
    return torch.stack([look_at(distance * direction(math.radians(a), math.radians(elevation_deg)))
                        for a in azimuths_deg])


def input_camera(camera: dict) -> tuple:
    """Idol's predicted input camera (yaw, pitch in radians; radius; vertical fov in degrees) -> (w2c [1, 4, 4], fov).
    The camera sits at radius * direction(yaw, pitch) looking at the object centre."""
    return look_at(camera['radius'] * direction(camera['yaw'], camera['pitch']))[None], camera['fov']


def intrinsics(fov_deg: float, resolution: int) -> torch.Tensor:
    focal = resolution / 2 / math.tan(math.radians(fov_deg) / 2)
    return torch.tensor([[focal, 0, resolution / 2], [0, focal, resolution / 2], [0, 0, 1]], dtype=torch.float32)


@torch.no_grad()
def render(splats: Splats, w2c: torch.Tensor, fov_deg: float, resolution: int, background=(0, 0, 0)):
    """-> rgb [C, H, W, 3] in [0, 1] composited on `background`, alpha [C, H, W]."""
    from gsplat import rasterization

    device = splats.means.device
    views = w2c.to(device)
    Ks = intrinsics(fov_deg, resolution)[None].expand(len(views), 3, 3).to(device)
    rgb, alpha, _ = rasterization(splats.means, splats.quats, splats.scales, splats.opacities, splats.colors,
                                  views, Ks, resolution, resolution)
    bg = torch.tensor(background, dtype=rgb.dtype, device=device).view(1, 1, 1, 3)
    return (rgb + (1 - alpha) * bg).clamp(0, 1), alpha[..., 0]
