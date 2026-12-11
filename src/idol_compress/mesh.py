"""3D Gaussians -> a triangle mesh with a colour per vertex (지시 11).

A Gaussian result has no surface, only blobs. To get one: render depth and colour of the blobs from many directions
around the object, fuse those pictures in a voxel grid that stores, per voxel, the signed distance to the nearest seen
surface cut off at a few voxels (a TSDF: truncated signed distance function, negative inside), and take the surface
where that distance is zero with marching cubes. Each vertex then takes the colour seen at that place.

Voxels that some view sees as background are marked empty, so the fusion also carves the outline. Voxels no view ever
sees (deep inside) count as inside. Everything is in Idol's z-up object frame inside [-0.5, 0.5]^3."""
import math
import time
from dataclasses import dataclass, field

import numpy as np
import torch
import torch.nn.functional as F

from .render import Splats, direction, intrinsics, look_at

GLTF_FROM_IDOL = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)  # glTF is y-up: (x, z, -y)


def fusion_cameras(azimuths: int = 12, elevations=(-60, -30, 0, 30, 60), distance: float = 2.2) -> torch.Tensor:
    """World-to-camera matrices [V, 4, 4] on a sphere around the object, plus straight above and below."""
    eyes = [distance * direction(math.radians(360 * i / azimuths), math.radians(e))
            for e in elevations for i in range(azimuths)]
    eyes += [distance * direction(0.0, math.radians(89.0)), distance * direction(0.0, math.radians(-89.0))]
    return torch.stack([look_at(eye) for eye in eyes])


@torch.no_grad()
def render_depth(splats: Splats, w2c: torch.Tensor, fov_deg: float, size: int, batch: int = 16):
    """-> colour [V, H, W, 3] (not premultiplied), expected depth [V, H, W] (camera z), alpha [V, H, W]."""
    from gsplat import rasterization

    device = splats.means.device
    K = intrinsics(fov_deg, size).to(device)
    colors, depths, alphas = [], [], []
    for start in range(0, len(w2c), batch):
        views = w2c[start:start + batch].to(device)
        out, alpha, _ = rasterization(splats.means, splats.quats, splats.scales, splats.opacities, splats.colors,
                                      views, K[None].expand(len(views), 3, 3), size, size, render_mode='RGB+ED')
        alpha = alpha[..., 0]
        colors.append(out[..., :3] / alpha.clamp(min=1e-6)[..., None])
        depths.append(out[..., 3])
        alphas.append(alpha)
    return torch.cat(colors).clamp(0, 1), torch.cat(depths), torch.cat(alphas)


@dataclass
class Fusion:
    tsdf: torch.Tensor     # [N, N, N] in [-1, 1], negative inside
    weight: torch.Tensor   # [N, N, N] number of views that saw the voxel
    color: torch.Tensor    # [N, N, N, 3] sum of colours seen near the surface
    color_weight: torch.Tensor  # [N, N, N]
    bound: float
    seconds: dict = field(default_factory=dict)

    @property
    def resolution(self) -> int:
        return self.tsdf.shape[0]

    @property
    def voxel(self) -> float:
        return 2 * self.bound / (self.resolution - 1)


@torch.no_grad()
def fuse(splats: Splats, resolution: int = 256, bound: float = 0.55, image_size: int = 512, fov_deg: float = 45.0,
         trunc_voxels: float = 4.0, cameras: torch.Tensor = None, surface_alpha: float = 0.5,
         empty_alpha: float = 0.05, chunk: int = 1 << 22) -> Fusion:
    """Render the Gaussians from `cameras` (default fusion_cameras()) and fuse depth and colour into a TSDF grid of
    resolution^3 voxels over [-bound, bound]^3. A pixel counts as surface when its alpha > surface_alpha and as
    background when alpha < empty_alpha; pixels in between (soft edges) are skipped."""
    device = splats.means.device
    cameras = fusion_cameras() if cameras is None else cameras
    seconds = {}
    start = time.perf_counter()
    colors, depths, alphas = render_depth(splats, cameras, fov_deg, image_size)
    torch.cuda.synchronize(device)
    seconds['render'] = time.perf_counter() - start

    start = time.perf_counter()
    count = resolution ** 3
    voxel = 2 * bound / (resolution - 1)
    trunc = trunc_voxels * voxel
    axis = torch.linspace(-bound, bound, resolution, device=device)
    tsdf = torch.zeros(count, device=device)
    weight = torch.zeros(count, device=device)
    color = torch.zeros(count, 3, device=device)
    color_weight = torch.zeros(count, device=device)
    K = intrinsics(fov_deg, image_size).to(device)
    w2c = cameras.to(device)
    pixels = image_size * image_size
    for first in range(0, count, chunk):
        index = torch.arange(first, min(first + chunk, count), device=device)
        i, j, k = index // (resolution * resolution), (index // resolution) % resolution, index % resolution
        points = torch.stack([axis[i], axis[j], axis[k]], 1)  # grid[i, j, k] = (x_i, y_j, z_k)
        for view in range(len(w2c)):
            camera = points @ w2c[view, :3, :3].T + w2c[view, :3, 3]
            z = camera[:, 2]
            u = torch.floor(K[0, 0] * camera[:, 0] / z + K[0, 2]).long()
            v = torch.floor(K[1, 1] * camera[:, 1] / z + K[1, 2]).long()
            inside = (z > 0.05) & (u >= 0) & (u < image_size) & (v >= 0) & (v < image_size)
            pixel = (v.clamp(0, image_size - 1) * image_size + u.clamp(0, image_size - 1)) + view * pixels
            a = alphas.view(-1)[pixel]
            sdf = depths.view(-1)[pixel] - z  # > 0: in front of the seen surface
            surface = inside & (a > surface_alpha)
            empty = inside & (a < empty_alpha)
            update = (surface & (sdf > -trunc)) | empty
            observed = torch.where(empty, torch.ones_like(sdf), (sdf / trunc).clamp(-1, 1))
            slot = update.nonzero(as_tuple=True)[0] + first
            w = weight[slot]
            tsdf[slot] = (tsdf[slot] * w + observed[update]) / (w + 1)
            weight[slot] = w + 1
            near = surface & (sdf.abs() < trunc)
            slot = near.nonzero(as_tuple=True)[0] + first
            color[slot] += colors.view(-1, 3)[pixel[near]]
            color_weight[slot] += 1
    torch.cuda.synchronize(device)
    seconds['fuse'] = time.perf_counter() - start
    shape = (resolution,) * 3
    return Fusion(tsdf.view(shape), weight.view(shape), color.view(*shape, 3), color_weight.view(shape), bound,
                  seconds)


@dataclass
class MeshResult:
    vertices: np.ndarray   # [V, 3] float64, Idol frame
    faces: np.ndarray      # [F, 3] int64, counter-clockwise seen from outside
    colors: np.ndarray     # [V, 4] uint8 RGBA
    report: dict


def vertex_colors(fusion: Fusion, vertices: np.ndarray) -> tuple:
    """Trilinear colour at each vertex, from the colour sums and their weights. -> (RGBA uint8, vertices with no
    colour seen nearby)."""
    device = fusion.tsdf.device
    volume = torch.cat([fusion.color, fusion.color_weight[..., None]], -1).permute(3, 0, 1, 2)[None]  # [1,4,X,Y,Z]
    p = torch.from_numpy(vertices).float().to(device) / fusion.bound  # [-1, 1]
    grid = p[:, [2, 1, 0]].view(1, -1, 1, 1, 3)  # grid_sample: last axis is (W=z, H=y, D=x)
    sampled = F.grid_sample(volume, grid, mode='bilinear', align_corners=True)[0, :, :, 0, 0].T  # [V, 4]
    rgb = sampled[:, :3] / sampled[:, 3:].clamp(min=1e-6)
    missing = sampled[:, 3] < 1e-3
    rgb[missing] = 0.5
    rgba = torch.cat([rgb.clamp(0, 1) * 255, torch.full_like(rgb[:, :1], 255)], 1).round().byte()
    return rgba.cpu().numpy(), int(missing.sum())


def extract(fusion: Fusion, min_piece: float = 0.005) -> MeshResult:
    """Marching cubes at tsdf = 0, colours, then pieces with fewer than min_piece of the faces dropped."""
    import mcubes
    import trimesh

    start = time.perf_counter()
    volume = fusion.tsdf.clone()
    volume[fusion.weight == 0] = -1.0  # never seen: inside
    volume = F.pad(volume[None, None], (1, 1, 1, 1, 1, 1), value=1.0)[0, 0]  # closed surfaces at the grid edge
    vertices, faces = mcubes.marching_cubes(volume.cpu().numpy(), 0.0)
    vertices = (vertices - 1) * fusion.voxel - fusion.bound
    seconds_mc = time.perf_counter() - start

    start = time.perf_counter()
    mesh = trimesh.Trimesh(vertices, faces.astype(np.int64), process=True)
    if mesh.volume < 0:
        mesh.invert()
    pieces = mesh.split(only_watertight=False)
    total = len(mesh.faces)
    kept = [p for p in pieces if len(p.faces) >= min_piece * total]
    dropped = [p for p in pieces if len(p.faces) < min_piece * total]
    mesh = trimesh.util.concatenate(kept) if len(kept) > 1 else kept[0]
    colors, missing = vertex_colors(fusion, np.asarray(mesh.vertices))
    report = {
        'faces': int(len(mesh.faces)), 'vertices': int(len(mesh.vertices)),
        'faces_before_cleanup': int(total), 'pieces': len(pieces), 'pieces_dropped': len(dropped),
        'faces_dropped': int(sum(len(p.faces) for p in dropped)), 'pieces_kept': len(kept),
        'watertight': bool(mesh.is_watertight),
        'boundary_edges': int(len(trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1))),
        'vertices_without_colour': missing,
        'seconds': {**{k: round(v, 3) for k, v in fusion.seconds.items()}, 'marching_cubes': round(seconds_mc, 3),
                    'cleanup_and_colour': round(time.perf_counter() - start, 3)},
    }
    return MeshResult(np.asarray(mesh.vertices), np.asarray(mesh.faces), colors, report)


def fuse_open3d(splats: Splats, resolution: int = 256, bound: float = 0.55, image_size: int = 512, fov_deg: float = 45.0,
                trunc_voxels: float = 4.0, cameras: torch.Tensor = None, surface_alpha: float = 0.5,
                min_piece: float = 0.005) -> MeshResult:
    """The same renders fused by Open3D's TSDF volume (UniformTSDFVolume over the same grid as fuse(), colour per
    voxel). Unlike fuse(), pixels with no surface are skipped rather than used to carve, so this only sees surfaces,
    not empty space. (Open3D 0.20's ScalableTSDFVolume returned no triangles at all here, on Windows.)"""
    import open3d as o3d
    import trimesh

    cameras = fusion_cameras() if cameras is None else cameras
    seconds = {}
    start = time.perf_counter()
    colors, depths, alphas = render_depth(splats, cameras, fov_deg, image_size)
    depths = torch.where(alphas > surface_alpha, depths, torch.zeros_like(depths))
    colors = (colors * 255).round().byte().cpu().numpy()
    depths = depths.float().cpu().numpy()
    seconds['render'] = time.perf_counter() - start

    start = time.perf_counter()
    K = intrinsics(fov_deg, image_size).numpy().astype(np.float64)
    camera = o3d.camera.PinholeCameraIntrinsic(image_size, image_size, K[0, 0], K[1, 1], K[0, 2], K[1, 2])
    voxel = 2 * bound / resolution
    volume = o3d.pipelines.integration.UniformTSDFVolume(
        length=2 * bound, resolution=resolution, sdf_trunc=trunc_voxels * voxel,
        color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8, origin=np.full(3, -bound))
    for view in range(len(cameras)):
        rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(
            o3d.geometry.Image(np.ascontiguousarray(colors[view])), o3d.geometry.Image(depths[view]),
            depth_scale=1.0, depth_trunc=10.0, convert_rgb_to_intensity=False)
        volume.integrate(rgbd, camera, cameras[view].numpy().astype(np.float64))
    seconds['fuse'] = time.perf_counter() - start

    start = time.perf_counter()
    found = volume.extract_triangle_mesh()
    seconds['marching_cubes'] = time.perf_counter() - start

    start = time.perf_counter()
    rgb = (np.asarray(found.vertex_colors) * 255).round().astype(np.uint8)
    mesh = trimesh.Trimesh(np.asarray(found.vertices), np.asarray(found.triangles),
                           vertex_colors=np.concatenate([rgb, np.full((len(rgb), 1), 255, np.uint8)], 1),
                           process=True)
    pieces = mesh.split(only_watertight=False)
    total = len(mesh.faces)
    kept = [p for p in pieces if len(p.faces) >= min_piece * total]
    dropped = [p for p in pieces if len(p.faces) < min_piece * total]
    mesh = trimesh.util.concatenate(kept) if len(kept) > 1 else kept[0]
    report = {
        'faces': int(len(mesh.faces)), 'vertices': int(len(mesh.vertices)),
        'faces_before_cleanup': int(total), 'pieces': len(pieces), 'pieces_dropped': len(dropped),
        'faces_dropped': int(sum(len(p.faces) for p in dropped)), 'pieces_kept': len(kept),
        'watertight': bool(mesh.is_watertight),
        'boundary_edges': int(len(trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1))),
        'seconds': {**{k: round(v, 3) for k, v in seconds.items()},
                    'cleanup_and_colour': round(time.perf_counter() - start, 3)},
    }
    return MeshResult(np.asarray(mesh.vertices), np.asarray(mesh.faces),
                      np.asarray(mesh.visual.vertex_colors), report)


@torch.no_grad()
def render_mesh(vertices: np.ndarray, faces: np.ndarray, colors: np.ndarray, w2c: torch.Tensor, fov_deg: float,
                size: int, background=(1.0, 1.0, 1.0), shade: float = 0.35, device='cuda') -> torch.Tensor:
    """A small z-buffer rasteriser for figures, with the cameras of render.py. -> RGB [C, H, W, 3] in [0, 1].
    Colour is interpolated from the vertices and darkened by up to `shade` where a face turns away from the
    camera, so both colour and shape show."""
    v = torch.as_tensor(np.asarray(vertices), dtype=torch.float32, device=device)
    f = torch.as_tensor(np.asarray(faces), dtype=torch.long, device=device)
    c = torch.as_tensor(np.asarray(colors)[:, :3], dtype=torch.float32, device=device) / 255
    K = intrinsics(fov_deg, size).to(device)
    images = []
    for view in w2c.to(device):
        cam = v @ view[:3, :3].T + view[:3, 3]
        screen = torch.stack([K[0, 0] * cam[:, 0] / cam[:, 2] + K[0, 2], K[1, 1] * cam[:, 1] / cam[:, 2] + K[1, 2]], 1)
        tri, tri_cam = screen[f], cam[f]  # [F, 3, 2], [F, 3, 3]
        normal = F.normalize(torch.linalg.cross(tri_cam[:, 1] - tri_cam[:, 0], tri_cam[:, 2] - tri_cam[:, 0]), dim=1)
        facing = (normal * F.normalize(tri_cam.mean(1), dim=1)).sum(1).abs()  # two-sided
        lo = tri.min(1).values.floor().clamp(0, size - 1).long()
        hi = tri.max(1).values.ceil().clamp(0, size - 1).long()
        extent = (hi - lo).max(1).values + 1
        depth = torch.full((size * size,), float('inf'), device=device)
        keep = []
        for width in [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024]:
            group = ((extent <= width) & (extent > width // 2) if width > 1 else extent <= 1).nonzero()[:, 0]
            if not len(group):
                continue
            for part in group.split(max(1, (1 << 23) // (width * width))):
                offset = torch.stack(torch.meshgrid(torch.arange(width, device=device),
                                                    torch.arange(width, device=device), indexing='xy'), -1).view(-1, 2)
                pixel = lo[part][:, None] + offset[None]  # [n, w*w, 2] as (x, y)
                p = pixel.float() + 0.5
                a, b, cc = tri[part, 0][:, None], tri[part, 1][:, None], tri[part, 2][:, None]
                area = ((b - a)[..., 0] * (cc - a)[..., 1] - (b - a)[..., 1] * (cc - a)[..., 0])
                w0 = ((b - p)[..., 0] * (cc - p)[..., 1] - (b - p)[..., 1] * (cc - p)[..., 0]) / area
                w1 = ((cc - p)[..., 0] * (a - p)[..., 1] - (cc - p)[..., 1] * (a - p)[..., 0]) / area
                w2 = 1 - w0 - w1
                inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (pixel < size).all(-1) & (area.abs() > 1e-12)
                z = (w0 * tri_cam[part, 0, 2][:, None] + w1 * tri_cam[part, 1, 2][:, None]
                     + w2 * tri_cam[part, 2, 2][:, None])
                index = (pixel[..., 1] * size + pixel[..., 0])[inside]
                face = part[:, None].expand_as(inside)[inside]
                weights = torch.stack([w0, w1, w2], -1)[inside]
                z = z[inside]
                depth.scatter_reduce_(0, index, z, 'amin')
                keep.append((index, face, weights, z))
        rgb = torch.tensor(background, device=device).expand(size * size, 3).clone()
        for index, face, weights, z in keep:  # the fragment at the nearest depth wins
            win = z <= depth[index]
            index, face, weights = index[win], face[win], weights[win]
            colour = (weights[:, :, None] * c[f[face]]).sum(1)
            rgb[index] = colour * (1 - shade + shade * facing[face][:, None])
        images.append(rgb.view(size, size, 3))
    return torch.stack(images).clamp(0, 1)


def to_trimesh(vertices: np.ndarray, faces: np.ndarray, colors: np.ndarray = None, gltf_frame: bool = False):
    """A trimesh mesh; gltf_frame turns Idol's z-up frame into glTF's y-up frame."""
    import trimesh

    if gltf_frame:
        vertices = vertices @ GLTF_FROM_IDOL.T
    return trimesh.Trimesh(vertices, faces, vertex_colors=colors, process=False)
