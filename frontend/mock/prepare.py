"""Make the example catalog the mock backend (server.py) answers with: frontend/samples/mock/catalog.json + thumbnails.

usage (from the repository root):
  .venv\\Scripts\\python.exe frontend\\mock\\prepare.py [--root ORBIT_FOLDER] [--results results/outputs/distill2_k10_g131072]
      [--mesh results/outputs/mesh_demo] [--db results/outputs/embeddings/demo94.npz]

For every result in --results (<name>.ply + <name>_camera.json + <name>_input.png) it lists the files, makes a
256 px thumbnail, finds the files to download in --mesh (made by scripts/gs_to_mesh.py tsdf + decimate: the light
GLB <name>_C_open3d_recolour_20000_draco.glb and the STL for 3D printing <name>_C_open3d_recolour_20000.stl) and the
10 most similar other results:
- with --db (scripts/similar.py build): cosine similarity of the DINOv3 class tokens, as the real recommendation does;
- without it: a stand-in score (same kind of object, e.g. both food-*, scores higher), marked "stand_in" in the file.
Files are not copied: the server reads them where they are, and only the files listed here.

Nothing here goes to git (frontend/samples/ is ignored): the results are not in the repository, and the similarity
list comes from DINOv3 vectors, which stay on the computer that made them."""
import argparse
import json
import os

import numpy as np
from PIL import Image

# This folder (app/, mock/, viewer/) is frontend/ in the Orbit repository, or the top of packetways/Orbit-frontend.
FRONTEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Where the example results are (results/outputs/...): the Orbit folder, which is the folder above frontend/ there.
# For the frontend on its own, give the Orbit folder with --root.
ROOT = os.path.dirname(FRONTEND)
OUT = os.path.join(FRONTEND, 'samples', 'mock')


def rel(path: str) -> str:
    return os.path.relpath(path, ROOT).replace(os.sep, '/')


def ply_gaussians(path: str) -> int:
    with open(path, 'rb') as f:
        for line in f:
            if line.startswith(b'element vertex'):
                return int(line.split()[-1])
            if line.strip() == b'end_header':
                break
    return 0


def stl_size_mm(path: str) -> list:
    """Width, depth, height of a binary STL (its numbers are millimetres)."""
    records = np.fromfile(path, dtype=[('normal', '<f4', 3), ('vertices', '<f4', (3, 3)), ('attribute', '<u2')],
                          offset=84)
    corners = records['vertices'].reshape(-1, 3)
    return np.round((corners.max(0) - corners.min(0)).astype(np.float64), 1).tolist()


def similar_lists(names: list, db: str, k: int = 10) -> tuple:
    if db and os.path.exists(db):
        data = np.load(db, allow_pickle=True)
        index = {str(n): i for i, n in enumerate(data['names'])}
        missing = [n for n in names if n not in index]
        if missing:
            raise SystemExit(f'not in {db}: {missing[:5]}')
        vectors = data['cls'][[index[n] for n in names]].astype(np.float64)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        scores, source = vectors @ vectors.T, 'dinov3_cls_cosine'
    else:
        kind = [n.split('-')[0] for n in names]
        scores = np.array([[0.5 if a == b else 0.1 for b in kind] for a in kind], dtype=np.float64)
        scores += np.random.default_rng(0).uniform(0, 0.05, scores.shape)  # a fixed order within a kind
        source = 'stand_in'
    lists = {}
    for i, name in enumerate(names):
        order = [j for j in np.argsort(-scores[i]) if j != i][:k]
        lists[name] = [[names[j], round(float(scores[i, j]), 4)] for j in order]
    return lists, source


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=ROOT, help='the Orbit folder; the paths below are inside it (default: above frontend/)')
    parser.add_argument('--results', default='results/outputs/distill2_k10_g131072')
    parser.add_argument('--config', default='distill2_k10_g131072', help='the config name the results came from')
    parser.add_argument('--mesh', default='results/outputs/mesh_demo')
    parser.add_argument('--db', default='results/outputs/embeddings/demo94.npz')
    args = parser.parse_args()
    ROOT = os.path.abspath(args.root)
    results = os.path.join(ROOT, args.results)
    if os.path.basename(os.path.normpath(results)) == 'app':
        raise SystemExit('results/outputs/app holds the user\'s own photos: not used for the mock')
    names = sorted(f[:-4] for f in os.listdir(results)
                   if f.endswith('.ply') and os.path.exists(os.path.join(results, f[:-4] + '_camera.json')))
    os.makedirs(os.path.join(OUT, 'thumbs'), exist_ok=True)
    similar, source = similar_lists(names, os.path.join(ROOT, args.db) if args.db else '')
    items = []
    for name in names:
        ply = os.path.join(results, name + '.ply')
        thumb = os.path.join(OUT, 'thumbs', name + '.jpg')
        Image.open(os.path.join(results, name + '_input.png')).convert('RGB').resize((256, 256), Image.LANCZOS) \
            .save(thumb, quality=85)
        item = {'id': 'demo:' + name, 'name': name, 'ply': rel(ply), 'ply_bytes': os.path.getsize(ply),
                'gaussians': ply_gaussians(ply), 'camera': rel(os.path.join(results, name + '_camera.json')),
                'input': rel(os.path.join(results, name + '_input.png')), 'thumbnail': rel(thumb),
                'mesh': {'faces': 20000, 'glb': None, 'stl': None},
                'similar': [['demo:' + other, score] for other, score in similar[name]]}
        stem = os.path.join(ROOT, args.mesh, name + '_C_open3d_recolour_20000')
        for glb in (stem + '_draco.glb', stem + '.glb'):
            if os.path.exists(glb):
                item['mesh']['glb'] = {'path': rel(glb), 'bytes': os.path.getsize(glb), 'draco': 'draco' in glb}
                break
        if os.path.exists(stem + '.stl'):
            item['mesh']['stl'] = {'path': rel(stem + '.stl'), 'bytes': os.path.getsize(stem + '.stl'),
                                   'size_mm': stl_size_mm(stem + '.stl')}
        if not item['mesh']['glb'] and not item['mesh']['stl']:
            item['mesh'] = None
        items.append(item)
    with open(os.path.join(OUT, 'catalog.json'), 'w', encoding='utf-8') as f:
        json.dump({'config': args.config, 'similarity': source, 'items': items}, f, ensure_ascii=False, indent=1)
    with_mesh = [i['mesh'] for i in items if i['mesh']]
    print(f'{len(items)} examples ({sum(bool(m["glb"]) for m in with_mesh)} with a GLB, '
          f'{sum(bool(m["stl"]) for m in with_mesh)} with an STL), similarity: {source}'
          f' -> {rel(os.path.join(OUT, "catalog.json"))}')


if __name__ == '__main__':
    main()
