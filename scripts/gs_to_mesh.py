"""Trial: light Idol's 3D Gaussians -> a coloured triangle mesh -> a light GLB (지시 11).

tsdf      renders each result's Gaussians from 62 directions (colour + depth), fuses them into a TSDF voxel grid and
          takes the surface (src/idol_compress/mesh.py). Writes <name>_tsdf.ply (Idol's z-up frame, colour per vertex),
          <name>_tsdf.glb and <name>_tsdf.json; with --open3d also the same fusion done by Open3D.
decimate  cuts each TSDF mesh down to --faces triangles, three ways:
            C: Open3D's quadric decimation (MIT), then the colour of the nearest points on the TSDF mesh put back.
               The default way to a GLB since 12/12 (지시 12-1: pymeshlab is GPL-3.0 and left requirements.txt).
            B: pymeshlab quadric edge collapse (QEM) with colour kept per vertex (averaged as points merge), and
               the same mesh once more with the colour put back as for C. For comparison only: it runs when
               pymeshlab is installed on its own (`pip install pymeshlab==2025.7.post1`), and is skipped otherwise;
            A: Sculta's `decimate` (an outside GPL-3.0 program, run through its MCP server; give its command with
               --sculta, nothing of it is in this repository). Sculta loads at most 200,000 faces, so bigger meshes
               are cut to 200,000 first (by B when pymeshlab is installed, as in the 지시 11 tables, else by C).
               Sculta drops vertex colour, so A is also written a second time with the colour put back.
          GLBs (meshing.write_glb: unlit material, linear vertex colours) are written plain and, if gltf-transform
          is given (--gltf-transform), Draco-compressed. C is also written as an STL for 3D printing (shape only,
          millimetres, longest side --stl-size).
figure    Gaussians, TSDF mesh and decimated meshes from the same 4 directions.
table     the comparison table (Markdown) from <out>/decimate.json and the <name>_tsdf.json files.
score     how close the meshes stay, from unshaded renders in 8 directions: PSNR against the Gaussians, and colour
          PSNR and outline difference against the TSDF mesh; writes <out>/score.json.

Usage (from the repository root):
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py tsdf --open3d
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py decimate --faces 20000 5000 `
      --sculta "node|<sculta-3d>/bin/sculta-mcp.mjs" --gltf-transform "node|<gltf-transform-cli>/bin/cli.js"
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py figure
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py table
  .venv\\Scripts\\python.exe scripts\\gs_to_mesh.py score --size 512"""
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


def figure_views(camera_file: str, distance: float = 2.5, elevation: float = 20.0, turns: int = 4):
    """`turns` directions around the object (4: every 90°), starting from the side the photo was taken from."""
    with open(camera_file, encoding='utf-8') as f:
        yaw = json.load(f)['yaw']
    return torch.stack([look_at(distance * direction(yaw + 2 * math.pi * i / turns, math.radians(elevation)))
                        for i in range(turns)])


def load_mesh(path: str):
    import trimesh
    mesh = trimesh.load(path, process=False)
    return np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.visual.vertex_colors)


def save_mesh(stem: str, vertices, faces, colors, glb_colours: bool = True, stl_mm: float = 0) -> dict:
    """<stem>.ply in Idol's frame (for this script) and <stem>.glb in glTF's y-up frame, with an unlit material and
    linear vertex colours (meshing.write_glb; glb_colours=False: no colours, a matte grey); with stl_mm also
    <stem>.stl for 3D printing, its longest side stl_mm millimetres (meshing.write_stl). -> sizes in bytes."""
    meshing.to_trimesh(vertices, faces, colors).export(stem + '.ply')
    meshing.write_glb(stem + '.glb', vertices, faces, colors if glb_colours else None,
                      generator='idol-compress scripts/gs_to_mesh.py')
    sizes = {'ply_bytes': os.path.getsize(stem + '.ply'), 'glb_bytes': os.path.getsize(stem + '.glb')}
    if stl_mm:
        stl = meshing.write_stl(stem + '.stl', vertices, faces, stl_mm)
        sizes.update(stl_bytes=stl['bytes'], stl_size_mm=stl['size_mm'])
    return sizes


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
    """B: quadric edge collapse with vertex colour kept (MeshLab's filter), boundary and topology kept, no flips.

    Keeping topology stops the collapse from pinching thin parts into edges shared by 3+ faces (non-manifold) and from
    closing tunnels; the price is that a mesh with many small tunnels cannot get below a certain face count."""
    import pymeshlab
    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(vertex_matrix=vertices, face_matrix=faces,
                               v_color_matrix=np.asarray(colors, dtype=np.float64) / 255))
    ms.meshing_decimation_quadric_edge_collapse(targetfacenum=target, preservenormal=True, preserveboundary=True,
                                                preservetopology=True, optimalplacement=True, planarquadric=True,
                                                qualitythr=0.3)
    m = ms.current_mesh()
    rgba = (np.clip(m.vertex_color_matrix(), 0, 1) * 255).round().astype(np.uint8)
    return m.vertex_matrix(), m.face_matrix(), rgba


def have_pymeshlab() -> bool:
    import importlib.util
    return importlib.util.find_spec('pymeshlab') is not None


def decimate_open3d(vertices, faces, target: int):
    """C: Open3D's quadric edge collapse (MIT). Geometry only: the caller puts the colour back from the TSDF mesh.
    It refuses collapses that would break the mesh, so it keeps the TSDF mesh closed, in one piece and with the same
    tunnels, like B with topology kept."""
    import open3d as o3d
    mesh = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(np.asarray(vertices, dtype=np.float64)),
                                     o3d.utility.Vector3iVector(np.asarray(faces, dtype=np.int32)))
    mesh = mesh.simplify_quadric_decimation(target_number_of_triangles=target)
    mesh.remove_unreferenced_vertices()
    return np.asarray(mesh.vertices, dtype=np.float32), np.asarray(mesh.triangles, dtype=np.int64)


SCULTA_MAX_FACES = 200_000  # Sculta refuses to load a mesh with more faces than this


def decimate_sculta(glb_in: str, glb_out: str, target: int, sculta: str):
    """A: Sculta's decimate on the GLB (y-up), run as its own program. -> (vertices in Idol's frame, faces, log).

    Sculta's npm build refuses to read files from disk in its plain `eval` command ("filesystem import disabled in
    sandboxed mode"); its MCP server, shipped in the same package (bin/sculta-mcp.mjs), reads the files a script names.
    So the script goes to that server as two JSON lines on stdin (initialize, then the eval tool) and the answer comes
    back on stdout. Nothing of Sculta is imported here: it stays a separate program."""
    import trimesh
    folder = os.path.dirname(os.path.abspath(glb_out))
    if os.path.dirname(os.path.abspath(glb_in)) != folder:
        shutil.copyfile(glb_in, os.path.join(folder, os.path.basename(glb_in)))
    code = f'part = load("{os.path.basename(glb_in)}") | decimate(faces={target})'
    requests = [
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
         'params': {'protocolVersion': '2024-11-05', 'capabilities': {},
                    'clientInfo': {'name': 'gs_to_mesh', 'version': '1'}}},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
         'params': {'name': 'eval', 'arguments': {'code': code, 'strict': False,
                                                  'out': [os.path.basename(glb_out)]}}},
    ]
    if os.path.exists(glb_out):
        os.remove(glb_out)
    run = subprocess.run(sculta.split('|'), input=''.join(json.dumps(r) + '\n' for r in requests), cwd=folder,
                         capture_output=True, text=True, encoding='utf-8', timeout=1800)
    answer = next((json.loads(line) for line in run.stdout.splitlines() if line.strip().startswith('{')
                   and json.loads(line).get('id') == 2), None)
    text = '' if answer is None else '\n'.join(c.get('text', '') for c in answer.get('result', {}).get('content', []))
    if answer is None or answer.get('result', {}).get('isError') or not os.path.exists(glb_out):
        raise RuntimeError(f'sculta failed: {(text or run.stderr or run.stdout).strip()[:500]}')
    mesh = trimesh.load(glb_out, force='mesh', process=False)
    mesh.merge_vertices()  # Sculta writes a vertex per face corner; weld them back by position
    vertices = np.asarray(mesh.vertices) @ meshing.GLTF_FROM_IDOL  # back to Idol's z-up frame
    return vertices, np.asarray(mesh.faces), f'{code}\n{text}'.strip()


def colour_from(reference, vertices, k: int = 4) -> np.ndarray:
    """Colour from the reference mesh: its k nearest vertices, weighted by 1/distance. The TSDF mesh has a vertex about
    every voxel (4.3 mm), so its nearest vertices stand in well for the nearest surface point."""
    from scipy.spatial import cKDTree
    ref_v, _, ref_c = reference
    distance, index = cKDTree(ref_v).query(vertices, k=k)
    weight = 1 / np.maximum(distance, 1e-6)
    rgb = (weight[:, :, None] * ref_c[index][:, :, :3].astype(np.float64)).sum(1) / weight.sum(1, keepdims=True)
    return np.concatenate([np.clip(rgb, 0, 255).round().astype(np.uint8), np.full((len(rgb), 1), 255, np.uint8)], 1)


def mesh_stats(vertices, faces) -> dict:
    """Edges with one face (holes), with 3+ faces (non-manifold), and the genus (tunnels) from V - E + F = 2 - 2g, which
    holds for a closed mesh in one piece."""
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    _, count = np.unique(edges, axis=0, return_counts=True)
    stats = {'boundary_edges': int((count == 1).sum()), 'nonmanifold_edges': int((count > 2).sum())}
    if stats['boundary_edges'] == 0 and stats['nonmanifold_edges'] == 0:
        used = len(np.unique(faces))
        stats['genus'] = int((2 - (used - len(count) + len(faces))) // 2)
    return stats


def cmd_decimate(args):
    def draco(row, stem):
        if args.gltf_transform:
            try:
                row['draco_seconds'] = round(gltf_transform_draco(stem + '.glb', stem + '_draco.glb',
                                                                  args.gltf_transform), 3)
                row['draco_glb_bytes'] = os.path.getsize(stem + '_draco.glb')
            except Exception as error:  # noqa: BLE001
                row['draco_error'] = str(error)[:200]

    rows, meshlab = [], have_pymeshlab()
    if not meshlab:
        print('pymeshlab is not installed: B is skipped (it is a GPL-3.0 comparison, not in requirements.txt)',
              flush=True)
    for name in args.objects:
        source = load_mesh(os.path.join(args.out, name + '_tsdf.ply'))
        row = {'object': name, 'method': 'tsdf', 'faces': int(len(source[1])), 'vertices': int(len(source[0])),
               **mesh_stats(*source[:2]), 'glb_bytes': os.path.getsize(os.path.join(args.out, name + '_tsdf.glb'))}
        draco(row, os.path.join(args.out, name + '_tsdf'))  # the whole mesh, Draco only, for comparison
        rows.append(row)
        print(json.dumps(row), flush=True)
        sculta_in, pre_seconds, pre_note = os.path.join(args.out, name + '_tsdf.glb'), 0.0, ''
        if args.sculta and len(source[1]) > SCULTA_MAX_FACES:
            # over Sculta's import limit: cut to the limit with B (or C) first, then let Sculta do the rest
            start = time.perf_counter()
            pre = decimate_meshlab(*source, SCULTA_MAX_FACES) if meshlab else decimate_open3d(*source[:2],
                                                                                            SCULTA_MAX_FACES)
            pre_seconds = time.perf_counter() - start
            sculta_in = os.path.join(args.out, f'{name}_pre_{SCULTA_MAX_FACES}.glb')
            meshing.to_trimesh(*pre[:2], gltf_frame=True).export(sculta_in)
            pre_note = (f"{'pymeshlab' if meshlab else 'open3d'} {len(source[1]):,} -> {len(pre[1]):,} faces first "
                        f'({pre_seconds:.1f} s, {json.dumps(mesh_stats(*pre[:2]))})')
        for target in args.faces:
            entries = []
            start = time.perf_counter()
            v, f = decimate_open3d(*source[:2], target)
            entries.append(('C_open3d_recolour', v, f, colour_from(source, v), time.perf_counter() - start, '', {}))
            if meshlab:
                start = time.perf_counter()
                v, f, c = decimate_meshlab(*source, target)
                seconds = time.perf_counter() - start
                entries.append(('B_meshlab', v, f, c, seconds, '', {}))
                # the same mesh with its colours taken again from the TSDF mesh, as A gets them (B averages colours
                # while it merges points, so they smear as the mesh gets coarser)
                start = time.perf_counter()
                entries.append(('B_meshlab_recolour', v, f, colour_from(source, v),
                                seconds + time.perf_counter() - start, '', {}))
            if args.sculta:
                raw = os.path.join(args.out, f'{name}_A_sculta_raw_{target}.glb')
                try:
                    start = time.perf_counter()
                    v, f, log = decimate_sculta(sculta_in, raw, target, args.sculta)
                    seconds = pre_seconds + time.perf_counter() - start
                    extra = {'sculta_glb_bytes': os.path.getsize(raw), 'pre_reduced': pre_note}
                    grey = np.tile(np.array([[200, 200, 200, 255]], np.uint8), (len(v), 1))
                    entries.append(('A_sculta', v, f, grey, seconds, log, extra))
                    start = time.perf_counter()
                    entries.append(('A_sculta_recolour', v, f, colour_from(source, v),
                                    seconds + time.perf_counter() - start, log, extra))
                except Exception as error:  # noqa: BLE001 - recorded in the table
                    rows.append({'object': name, 'method': 'A_sculta', 'target': target, 'error': str(error),
                                 'pre_reduced': pre_note})
                    print(name, target, 'A_sculta failed:', error, flush=True)
            for method, v, f, c, seconds, log, extra in entries:
                stem = os.path.join(args.out, f'{name}_{method}_{target}')
                row = {'object': name, 'method': method, 'target': target, 'faces': int(len(f)),
                       'vertices': int(len(v)), 'seconds': round(seconds, 3), **mesh_stats(v, f),
                       **save_mesh(stem, v, f, c, glb_colours=method != 'A_sculta',
                                   stl_mm=args.stl_size if method == 'C_open3d_recolour' else 0), **extra}
                draco(row, stem)
                if log:
                    row['log'] = log[-300:]
                rows.append(row)
                print(json.dumps(row), flush=True)
    with open(os.path.join(args.out, 'decimate.json'), 'w', encoding='utf-8') as f:
        json.dump(rows, f, indent=1)


LABELS = {'tsdf': 'TSDF 메시 (줄이기 전)', 'tsdf_open3d': 'TSDF Open3D', 'B_meshlab': 'B pymeshlab',
          'B_meshlab_recolour': 'B pymeshlab + 색 다시 입힘', 'A_sculta': 'A Sculta (색 없음)',
          'A_sculta_recolour': 'A Sculta + 색 다시 입힘', 'C_open3d_recolour': 'C Open3D + 색 다시 입힘'}


def size_text(n: int) -> str:
    return f'{n / 1e6:.2f} MB' if n >= 1e6 else f'{n / 1e3:.0f} KB'


def cmd_figure(args):
    from PIL import Image, ImageDraw, ImageFont
    os.makedirs(args.figures, exist_ok=True)
    size = args.size
    try:
        font = ImageFont.truetype('malgun.ttf', 17)
    except OSError:
        font = ImageFont.load_default()
    for name in args.objects:
        views = figure_views(os.path.join(args.results, name + '_camera.json'))
        rows = [('가우시안 (Idol 결과)', render(load_ply(os.path.join(args.results, name + '.ply')), views, 30, size,
                                          background=(1, 1, 1))[0])]
        stems = [('tsdf', name + '_tsdf')] + ([('tsdf_open3d', name + '_tsdf_open3d')] if args.open3d else [])
        for key, stem in stems + [(m, f'{name}_{m}_{t}') for t in args.faces for m in args.methods]:
            path = os.path.join(args.out, stem + '.ply')
            if not os.path.exists(path):
                continue
            v, f, c = load_mesh(path)
            label = f'{LABELS.get(key, key)}\n{len(f):,}면'
            glb = os.path.join(args.out, stem + '.glb')
            if os.path.exists(glb):
                label += f'\nGLB {size_text(os.path.getsize(glb))}'
                if os.path.exists(os.path.join(args.out, stem + '_draco.glb')):
                    label += f' · Draco {size_text(os.path.getsize(os.path.join(args.out, stem + "_draco.glb")))}'
            rows.append((label, meshing.render_mesh(v, f, c, views, 30, size)))
        label_w = 250
        sheet = Image.new('RGB', (label_w + 4 * size, len(rows) * size), 'white')
        draw = ImageDraw.Draw(sheet)
        for r, (label, images) in enumerate(rows):
            strip = (torch.cat(list(images), 1).cpu().numpy() * 255).astype(np.uint8)
            sheet.paste(Image.fromarray(strip), (label_w, r * size))
            lines = label.count('\n') + 1
            draw.multiline_text((10, r * size + size // 2 - 12 * lines), label, fill='black', font=font, spacing=6)
        path = os.path.join(args.figures, f'{name}{args.suffix}.jpg')
        sheet.save(path, quality=86)
        print(path, flush=True)


def psnr(image: torch.Tensor, reference: torch.Tensor, mask: torch.Tensor) -> float:
    """PSNR in dB over the pixels in `mask` (images in [0, 1])."""
    mse = ((image - reference) ** 2).mean(-1)[mask].mean().item()
    return 10 * math.log10(1 / max(mse, 1e-12))


def cmd_score(args):
    """How close each mesh stays, as numbers: render it from 8 directions (every 45°, 20° up) without shading and
    compare with
    - the Gaussians: PSNR over the pixels where either picture shows the object (colour and outline together);
    - the TSDF mesh before decimation, which is what decimation itself loses, split in two: colour = PSNR over the
      pixels both show; outline = % of the object's pixels that only one of them shows (thin parts weigh a lot in
      a PSNR, a dark leg moved by a pixel on white)."""
    size, rows = args.size, []
    for name in args.objects:
        views = figure_views(os.path.join(args.results, name + '_camera.json'), turns=8)
        gauss, alpha = render(load_ply(os.path.join(args.results, name + '.ply')), views, 30, size,
                              background=(1, 1, 1))
        tsdf = meshing.render_mesh(*load_mesh(os.path.join(args.out, name + '_tsdf.ply')), views, 30, size, shade=0)
        mask_tsdf = (tsdf < 0.999).any(-1)
        stems = [('tsdf', None, name + '_tsdf')] + [(m, t, f'{name}_{m}_{t}') for t in args.faces for m in args.methods]
        for method, target, stem in stems:
            path = os.path.join(args.out, stem + '.ply')
            if not os.path.exists(path):
                continue
            image = meshing.render_mesh(*load_mesh(path), views, 30, size, shade=0)
            seen = (image < 0.999).any(-1)
            row = {'object': name, 'method': method, 'target': target,
                   'psnr_vs_gaussians': round(psnr(image, gauss, seen | (alpha > 0.5)), 2)}
            if method != 'tsdf':
                row['colour_psnr_vs_tsdf'] = round(psnr(image, tsdf, seen & mask_tsdf), 2)
                row['outline_diff_percent'] = round(100 * (seen ^ mask_tsdf).sum().item()
                                                    / (seen | mask_tsdf).sum().item(), 2)
            rows.append(row)
            print(json.dumps(row), flush=True)
    with open(os.path.join(args.out, 'score.json'), 'w', encoding='utf-8') as f:
        json.dump(rows, f, indent=1)


COLOUR = {'tsdf': '있음', 'B_meshlab': '있음', 'B_meshlab_recolour': '다시 입힘', 'A_sculta': '없음 (Sculta가 버림)',
          'A_sculta_recolour': '다시 입힘', 'C_open3d_recolour': '다시 입힘'}


def cmd_table(args):
    """Markdown: one row per object and method. Time: TSDF on the GPU (render + fuse + surface), decimation on the CPU
    (A: the whole Sculta run, node start included; A + colour: and the recolouring)."""
    with open(os.path.join(args.out, 'decimate.json'), encoding='utf-8') as f:
        rows = json.load(f)
    print('| 물체 | 방법 | 면 | GLB | Draco GLB | 색 | 시간 | 메시 상태 |')
    print('|---|---|---:|---:|---:|---|---:|---|')
    for row in rows:
        if 'error' in row:
            print(f"| {row['object']} | {row['method']} {row.get('target', '')} | | | | | | 실패: {row['error'][:80]} |")
            continue
        if row['method'] == 'tsdf':
            with open(os.path.join(args.out, row['object'] + '_tsdf.json'), encoding='utf-8') as f:
                seconds = f"{json.load(f)['seconds']['total']:.1f} s (GPU)"
        else:
            seconds = f"{row['seconds']:.1f} s"
        state = []
        if row.get('boundary_edges') or row.get('nonmanifold_edges'):
            state.append(f"열린 모서리 {row['boundary_edges']} · 깨진 모서리 {row['nonmanifold_edges']}")
        else:
            state.append(f"닫힘, 터널 {row['genus']}")
        if 'SELF_INTERSECTION' in row.get('log', ''):
            state.append('Sculta: 면끼리 뚫음')
        draco = size_text(row['draco_glb_bytes']) if 'draco_glb_bytes' in row else ''
        print(f"| {row['object']} | {LABELS.get(row['method'], row['method'])} | {row['faces']:,} | "
              f"{size_text(row['glb_bytes'])} | {draco} | {COLOUR.get(row['method'], '')} | {seconds} | "
              f"{'; '.join(state)} |")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['tsdf', 'decimate', 'figure', 'table', 'score'])
    parser.add_argument('--objects', nargs='+', default=OBJECTS)
    parser.add_argument('--results', default=RESULTS, help='folder of light Idol results (.ply + _camera.json)')
    parser.add_argument('--out', default=OUT)
    parser.add_argument('--figures', default=FIGURES)
    parser.add_argument('--resolution', type=int, default=256, help='TSDF voxels per side')
    parser.add_argument('--image-size', type=int, default=512, help='render size for the fusion')
    parser.add_argument('--open3d', action='store_true', help='also fuse with Open3D, for comparison')
    parser.add_argument('--faces', type=int, nargs='+', default=[20000, 5000])
    parser.add_argument('--sculta',
                        help="Sculta's MCP server command, parts split by '|', e.g. node|<path>/bin/sculta-mcp.mjs")
    parser.add_argument('--gltf-transform', help="gltf-transform's command, parts split by '|', for Draco")
    parser.add_argument('--stl-size', type=float, default=100.0, help='STL longest side in mm (0: no STL)')
    parser.add_argument('--methods', nargs='+',
                        default=['C_open3d_recolour', 'B_meshlab', 'B_meshlab_recolour', 'A_sculta',
                                 'A_sculta_recolour'])
    parser.add_argument('--size', type=int, default=320, help='figure cell size')
    parser.add_argument('--suffix', default='', help='added to the figure file name')
    args = parser.parse_args()
    commands = {'tsdf': cmd_tsdf, 'decimate': cmd_decimate, 'figure': cmd_figure, 'table': cmd_table,
                'score': cmd_score}
    commands[args.command](args)


if __name__ == '__main__':
    main()
