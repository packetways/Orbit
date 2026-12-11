"""Trial: light Idol's 3D Gaussians -> a coloured triangle mesh -> a light GLB (지시 11).

tsdf      renders each result's Gaussians from 62 directions (colour + depth), fuses them into a TSDF voxel grid and
          takes the surface (src/idol_compress/mesh.py). Writes <name>_tsdf.ply (Idol's z-up frame, colour per vertex),
          <name>_tsdf.glb and <name>_tsdf.json; with --open3d also the same fusion done by Open3D.
decimate  cuts each TSDF mesh down to --faces triangles, two ways:
            B: pymeshlab quadric edge collapse (QEM) with colour kept per vertex, GLB written by trimesh;
            A: Sculta's `decimate` (an outside GPL-3.0 command; give its path with --sculta, nothing of it is in this
               repository). Sculta drops vertex colour, so A is also written a second time with the colour of the
               nearest point on the TSDF mesh put back.
          GLBs are written plain and, if gltf-transform is given (--gltf-transform), Draco-compressed.
figure    Gaussians, TSDF mesh and decimated meshes from the same 4 directions.

Usage (from the repository root):
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py tsdf --open3d
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py decimate --faces 20000 5000 --sculta <sculta.mjs>
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py figure"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
from idol_compress import mesh as meshing  # noqa: E402
from idol_compress.render import direction, load_ply, look_at, render  # noqa: E402

OBJECTS = ['toy-train', 'food-gingerbread-house', 'fur-bar-stool']
RESULTS = 'results/outputs/distill2_k10_g131072'
OUT = 'results/outputs/mesh'
FIGURES = 'results/grids/mesh'


def figure_views(camera_file: str, distance: float = 2.5, elevation: float = 20.0):
    """4 directions around the object, starting from the side the photo was taken from."""
    with open(camera_file, encoding='utf-8') as f:
        yaw = json.load(f)['yaw']
    return torch.stack([look_at(distance * direction(yaw + math.radians(a), math.radians(elevation)))
                        for a in (0, 90, 180, 270)])


def load_mesh(path: str):
    import trimesh
    mesh = trimesh.load(path, process=False)
    return np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.visual.vertex_colors)


def save_mesh(stem: str, vertices, faces, colors) -> dict:
    """<stem>.ply in Idol's frame (for this script) and <stem>.glb in glTF's y-up frame. -> sizes in bytes."""
    meshing.to_trimesh(vertices, faces, colors).export(stem + '.ply')
    meshing.to_trimesh(vertices, faces, colors, gltf_frame=True).export(stem + '.glb')
    return {'ply_bytes': os.path.getsize(stem + '.ply'), 'glb_bytes': os.path.getsize(stem + '.glb')}


def cmd_tsdf(args):
    os.makedirs(args.out, exist_ok=True)
    for name in args.objects:
        splats = load_ply(os.path.join(args.results, name + '.ply'))
        torch.cuda.synchronize()
        start = time.perf_counter()
        fusion = meshing.fuse(splats, resolution=args.resolution, image_size=args.image_size)
        result = meshing.extract(fusion)
        result.report['seconds']['total'] = round(time.perf_counter() - start, 3)
        del fusion
        result.report.update(save_mesh(os.path.join(args.out, name + '_tsdf'), result.vertices, result.faces,
                                       result.colors))
        result.report['resolution'] = args.resolution
        with open(os.path.join(args.out, name + '_tsdf.json'), 'w', encoding='utf-8') as f:
            json.dump(result.report, f, indent=1)
        print(name, 'torch', json.dumps(result.report), flush=True)
        if args.open3d:
            start = time.perf_counter()
            other = meshing.fuse_open3d(splats, resolution=args.resolution, image_size=args.image_size)
            other.report['seconds']['total'] = round(time.perf_counter() - start, 3)
            other.report.update(save_mesh(os.path.join(args.out, name + '_tsdf_open3d'), other.vertices, other.faces,
                                          other.colors))
            with open(os.path.join(args.out, name + '_tsdf_open3d.json'), 'w', encoding='utf-8') as f:
                json.dump(other.report, f, indent=1)
            print(name, 'open3d', json.dumps(other.report), flush=True)
        torch.cuda.empty_cache()


def gltf_transform_draco(path_in: str, path_out: str, tool: str) -> float:
    start = time.perf_counter()
    subprocess.run([*tool.split('|'), 'draco', path_in, path_out], check=True, capture_output=True)
    return time.perf_counter() - start


def decimate_meshlab(vertices, faces, colors, target: int):
    """B: quadric edge collapse with vertex colour kept (MeshLab's filter), boundary kept, no flips."""
    import pymeshlab
    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(vertex_matrix=vertices, face_matrix=faces,
                               v_color_matrix=np.asarray(colors, dtype=np.float64) / 255))
    ms.meshing_decimation_quadric_edge_collapse(targetfacenum=target, preservenormal=True, preserveboundary=True,
                                                optimalplacement=True, planarquadric=True, qualitythr=0.3)
    m = ms.current_mesh()
    rgba = (np.clip(m.vertex_color_matrix(), 0, 1) * 255).round().astype(np.uint8)
    return m.vertex_matrix(), m.face_matrix(), rgba


def decimate_sculta(glb_in: str, glb_out: str, target: int, sculta: str):
    """A: Sculta's decimate on the GLB (y-up), run as its own program. -> (vertices in Idol's frame, faces, log)."""
    import trimesh
    folder = os.path.dirname(os.path.abspath(glb_out))
    script = os.path.join(folder, os.path.basename(glb_out) + '.sculta')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(f'part = load("{os.path.basename(glb_in)}") | decimate(faces={target})\n')
    if os.path.dirname(os.path.abspath(glb_in)) != folder:
        shutil.copyfile(glb_in, os.path.join(folder, os.path.basename(glb_in)))
    run = subprocess.run([*sculta.split('|'), 'eval', '--no-strict', '--out', os.path.basename(glb_out),
                          os.path.basename(script)], cwd=folder, capture_output=True, text=True, encoding='utf-8')
    if run.returncode != 0:
        raise RuntimeError(f'sculta failed ({run.returncode}): {run.stderr.strip() or run.stdout.strip()}')
    mesh = trimesh.load(glb_out, force='mesh', process=False)
    vertices = np.asarray(mesh.vertices) @ meshing.GLTF_FROM_IDOL  # back to Idol's z-up frame
    return vertices, np.asarray(mesh.faces), (run.stdout + run.stderr).strip()


def colour_from(reference, vertices) -> np.ndarray:
    """Colour of the nearest point on the reference mesh (barycentric on its nearest face)."""
    import trimesh
    ref_v, ref_f, ref_c = reference
    mesh = trimesh.Trimesh(ref_v, ref_f, process=False)
    closest, _, face = trimesh.proximity.closest_point(mesh, vertices)
    bary = trimesh.triangles.points_to_barycentric(mesh.triangles[face], closest)
    rgb = (bary[:, :, None] * ref_c[ref_f[face]][:, :, :3].astype(np.float64)).sum(1)
    return np.concatenate([np.clip(rgb, 0, 255).round().astype(np.uint8), np.full((len(rgb), 1), 255, np.uint8)], 1)


def cmd_decimate(args):
    rows = []
    for name in args.objects:
        source = load_mesh(os.path.join(args.out, name + '_tsdf.ply'))
        for target in args.faces:
            entries = []
            start = time.perf_counter()
            v, f, c = decimate_meshlab(*source, target)
            entries.append(('B_meshlab', v, f, c, time.perf_counter() - start, ''))
            if args.sculta:
                try:
                    start = time.perf_counter()
                    v, f, log = decimate_sculta(os.path.join(args.out, name + '_tsdf.glb'),
                                                os.path.join(args.out, f'{name}_A_sculta_raw_{target}.glb'),
                                                target, args.sculta)
                    seconds = time.perf_counter() - start
                    grey = np.tile(np.array([[200, 200, 200, 255]], np.uint8), (len(v), 1))
                    entries.append(('A_sculta', v, f, grey, seconds, log))
                    start = time.perf_counter()
                    entries.append(('A_sculta_recolour', v, f, colour_from(source, v),
                                    seconds + time.perf_counter() - start, log))
                except Exception as error:  # noqa: BLE001 - recorded in the table
                    rows.append({'object': name, 'method': 'A_sculta', 'target': target, 'error': str(error)})
                    print(name, target, 'A_sculta failed:', error, flush=True)
            for method, v, f, c, seconds, log in entries:
                stem = os.path.join(args.out, f'{name}_{method}_{target}')
                row = {'object': name, 'method': method, 'target': target, 'faces': int(len(f)),
                       'vertices': int(len(v)), 'seconds': round(seconds, 3), **save_mesh(stem, v, f, c)}
                if args.gltf_transform:
                    try:
                        row['draco_seconds'] = round(gltf_transform_draco(stem + '.glb', stem + '_draco.glb',
                                                                          args.gltf_transform), 3)
                        row['draco_glb_bytes'] = os.path.getsize(stem + '_draco.glb')
                    except Exception as error:  # noqa: BLE001
                        row['draco_error'] = str(error)[:200]
                if log:
                    row['log'] = log[-300:]
                rows.append(row)
                print(json.dumps(row), flush=True)
    with open(os.path.join(args.out, 'decimate.json'), 'w', encoding='utf-8') as f:
        json.dump(rows, f, indent=1)


def cmd_figure(args):
    from PIL import Image, ImageDraw, ImageFont
    os.makedirs(args.figures, exist_ok=True)
    size = args.size
    try:
        font = ImageFont.truetype('malgun.ttf', 18)
    except OSError:
        font = ImageFont.load_default()
    for name in args.objects:
        views = figure_views(os.path.join(args.results, name + '_camera.json'))
        rows = [('Gaussians', render(load_ply(os.path.join(args.results, name + '.ply')), views, 30, size,
                                     background=(1, 1, 1))[0])]
        stems = [('TSDF', name + '_tsdf')] + ([('TSDF Open3D', name + '_tsdf_open3d')] if args.open3d else [])
        for label, stem in stems + [(f'{m} {t}', f'{name}_{m}_{t}') for t in args.faces for m in args.methods]:
            path = os.path.join(args.out, stem + '.ply')
            if not os.path.exists(path):
                continue
            v, f, c = load_mesh(path)
            rows.append((f'{label} ({len(f):,} faces)', meshing.render_mesh(v, f, c, views, 30, size)))
        label_w = 230
        sheet = Image.new('RGB', (label_w + 4 * size, len(rows) * size), 'white')
        draw = ImageDraw.Draw(sheet)
        for r, (label, images) in enumerate(rows):
            strip = (torch.cat(list(images), 1).cpu().numpy() * 255).astype(np.uint8)
            sheet.paste(Image.fromarray(strip), (label_w, r * size))
            draw.text((10, r * size + size // 2 - 10), label, fill='black', font=font)
        path = os.path.join(args.figures, f'{name}{args.suffix}.jpg')
        sheet.save(path, quality=86)
        print(path, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['tsdf', 'decimate', 'figure'])
    parser.add_argument('--objects', nargs='+', default=OBJECTS)
    parser.add_argument('--results', default=RESULTS, help='folder of light Idol results (.ply + _camera.json)')
    parser.add_argument('--out', default=OUT)
    parser.add_argument('--figures', default=FIGURES)
    parser.add_argument('--resolution', type=int, default=256, help='TSDF voxels per side')
    parser.add_argument('--image-size', type=int, default=512, help='render size for the fusion')
    parser.add_argument('--open3d', action='store_true', help='also fuse with Open3D, for comparison')
    parser.add_argument('--faces', type=int, nargs='+', default=[20000, 5000])
    parser.add_argument('--sculta', help="Sculta's command, parts split by '|', e.g. node|<path>/bin/sculta.mjs")
    parser.add_argument('--gltf-transform', help="gltf-transform's command, parts split by '|', for Draco")
    parser.add_argument('--methods', nargs='+', default=['B_meshlab', 'A_sculta', 'A_sculta_recolour'])
    parser.add_argument('--size', type=int, default=320, help='figure cell size')
    parser.add_argument('--suffix', default='', help='added to the figure file name')
    args = parser.parse_args()
    {'tsdf': cmd_tsdf, 'decimate': cmd_decimate, 'figure': cmd_figure}[args.command](args)


if __name__ == '__main__':
    main()
