"""Copy a few light Idol results into frontend/samples/ so the viewer demo can open them (scripts/serve_viewer.py).

usage: python scripts/viewer_samples.py [--single DIR ...] [--pair A_DIR B_DIR] [--objects name ...]
       python scripts/viewer_samples.py --mesh results/outputs/mesh128 --only-mesh

--single  folders of results to list one by one (default: results/outputs/viewer_lite, written by scripts/idol_lite.py
          with configs/distill2_k10_g131072.yaml, so with the camera format the server will return)
--pair    two result folders to show side by side for the same objects (default: fast mode vs int8 + 20 steps)
--objects objects for the pairs (default: five of the evaluation pictures)
--mesh    a folder of scripts/gs_to_mesh.py: its GLBs (plain and Draco) go to samples/mesh/ for viewer/glb.html

frontend/samples/ is ignored by git: results are large and stay on this computer. Standard library only."""
import argparse
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'frontend', 'samples')
OUTPUTS = os.path.join(ROOT, 'results', 'outputs')
PAIR = ('distill2_k10_g131072', 'int8_steps20')
LABELS = {'distill2_k10_g131072': '빠른 모드 (학생 K=10, 131,072개)', 'int8_steps20': 'int8 + 20스텝 (262,144개)',
          'int8_steps10': 'int8 + 10스텝 (262,144개)', 'viewer_lite': '빠른 모드 (학생 K=10, 131,072개)'}
OBJECTS = ('food-avocado', 'nb-castle-iso', 'obj-backpack', 'fur-chair-tulip-red', 'fig-axolotl')


def copy_result(folder: str, name: str) -> dict:
    """Copy <name>.ply and <name>_camera.json from results/outputs/<folder> -> {model, camera, label} as page URLs."""
    source = os.path.join(OUTPUTS, folder)
    target = os.path.join(OUT, folder)
    os.makedirs(target, exist_ok=True)
    entry = {'label': LABELS.get(folder, folder)}
    for key, suffix in (('model', '.ply'), ('camera', '_camera.json'), ('input', '_input.png')):
        path = os.path.join(source, name + suffix)
        if not os.path.exists(path):
            if key == 'model':
                raise FileNotFoundError(path)
            continue
        destination = os.path.join(target, name + suffix)
        if not os.path.exists(destination) or os.path.getmtime(destination) < os.path.getmtime(path):
            shutil.copy2(path, destination)
        entry[key] = f'../samples/{folder}/{name}{suffix}'
    return entry


MESH_LABELS = {'tsdf': 'TSDF 메시 (줄이기 전)', 'B_meshlab': 'B pymeshlab', 'B_meshlab_recolour': 'B + 색 다시 입힘',
               'C_open3d_recolour': 'C Open3D + 색',
               'A_sculta_recolour': 'A Sculta + 색 다시 입힘', 'A_sculta': 'A Sculta (색 없음)'}


def copy_meshes(folder: str, cameras: str) -> int:
    """GLBs written by scripts/gs_to_mesh.py (its decimate.json lists them) -> frontend/samples/mesh/, listed in
    frontend/samples/mesh/index.json for frontend/viewer/glb.html. -> number of files listed."""
    source = os.path.join(ROOT, folder)
    target = os.path.join(OUT, 'mesh')
    os.makedirs(target, exist_ok=True)
    with open(os.path.join(source, 'decimate.json'), encoding='utf-8') as f:
        rows = [r for r in json.load(f) if r.get('method') in MESH_LABELS and 'faces' in r]
    entries = []
    for row in rows:
        stem = row['object'] + ('_tsdf' if row['method'] == 'tsdf' else f"_{row['method']}_{row['target']}")
        camera = os.path.join(ROOT, cameras, row['object'] + '_camera.json')
        if os.path.exists(camera):
            shutil.copy2(camera, os.path.join(target, row['object'] + '_camera.json'))
        for suffix, key in (('.glb', 'glb_bytes'), ('_draco.glb', 'draco_glb_bytes')):
            path = os.path.join(source, stem + suffix)
            if not os.path.exists(path):
                continue
            shutil.copy2(path, os.path.join(target, stem + suffix))
            entries.append({'name': f"{row['object']} · {MESH_LABELS[row['method']]} · {row['faces']:,}면"
                                    + (' · Draco' if suffix != '.glb' else ''),
                            'model': f'../samples/mesh/{stem}{suffix}', 'faces': row['faces'],
                            'bytes': os.path.getsize(path),
                            'camera': f"../samples/mesh/{row['object']}_camera.json" if os.path.exists(camera)
                            else None})
    with open(os.path.join(target, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(entries, f, ensure_ascii=False, indent=1)
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--single', nargs='*', default=['viewer_lite'])
    parser.add_argument('--pair', nargs=2, default=list(PAIR))
    parser.add_argument('--objects', nargs='*', default=list(OBJECTS))
    parser.add_argument('--mesh', metavar='DIR', help='also (or with --only-mesh, only) copy the GLBs of '
                        'scripts/gs_to_mesh.py from this folder, e.g. results/outputs/mesh128, for viewer/glb.html')
    parser.add_argument('--mesh-cameras', default='results/outputs/distill2_k10_g131072',
                        help='where the _camera.json of the meshed results are (first view = the photo direction)')
    parser.add_argument('--only-mesh', action='store_true', help='skip the Gaussian samples')
    args = parser.parse_args()

    if args.mesh:
        print(f'{copy_meshes(args.mesh, args.mesh_cameras)} GLBs in {os.path.join(OUT, "mesh")}')
        if args.only_mesh:
            return
    samples = []
    for folder in args.single:
        names = sorted(f[:-4] for f in os.listdir(os.path.join(OUTPUTS, folder)) if f.endswith('.ply'))
        for name in names:
            samples.append({'name': f'{name} — {LABELS.get(folder, folder)}', 'a': copy_result(folder, name)})
    a, b = args.pair
    for name in args.objects:
        samples.append({'name': f'{name} — 나란히: {LABELS.get(a, a)} | {LABELS.get(b, b)}',
                        'a': copy_result(a, name), 'b': copy_result(b, name)})
    with open(os.path.join(OUT, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(samples, f, ensure_ascii=False, indent=1)
    total = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(OUT) for f in fs)
    print(f'{len(samples)} samples, {total / 2 ** 20:.0f} MiB in {OUT}')


if __name__ == '__main__':
    main()
