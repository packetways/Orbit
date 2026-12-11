"""How small can the .ply get? The K=10 student with 262,144 / 131,072 / 65,536 / 32,768 Gaussians (지시 7, 1번).

usage (after evaluate.py has run each config on the full set):
  python scripts/evaluate.py --config configs/distill2_k10_g131072.yaml        # and g65536, g32768
  python scripts/gaussian_sizes.py

Only the number of Gaussians differs: the octree decoder places fewer anchor points, the DiT result is the same.
Per configuration, from the newest complete 40-image run of evaluate.py in results/csv/runs.csv:
  - .ply size, and its size after gzip (what a web server's ordinary compression would send),
  - LPIPS against the original's 50-step result (lpips_ref of evaluate.py, 8 directions),
  - LPIPS against the same student with 262,144 Gaussians (what fewer Gaussians alone change), rendered here the same
    way, and CLIP / IoU against the original.
No rule picks a count: the table is for the team to choose the default from.
Writes results/csv/gaussian_sizes.csv (one row per image and count), results/grids/gaussian_sizes.png (six objects)
and results/grids/gaussian_sizes_detail.png (the object that 32,768 Gaussians change most, large)."""
import csv
import gzip
import os
import statistics as st

import torch
from PIL import Image, ImageDraw, ImageFont

from idol_compress import harness as H
from idol_compress.env import REPO_ROOT
from idol_compress.grid import to_uint8
from idol_compress.metrics import Metrics
from idol_compress.render import load_ply, orbit_cameras, render

CONFIGS = [('distill2_k10', 262144), ('distill2_k10_g131072', 131072), ('distill2_k10_g65536', 65536),
           ('distill2_k10_g32768', 32768)]
FULL = CONFIGS[0][0]
FIGURE_IMAGES = ['fig-knight', 'food-donut', 'fur-egg-chair', 'obj-power-drill', 'nb-armchair', 'logo-gold-trophy']
AZIMUTH, ELEVATION, DISTANCE, FOV, CELL, HEADER = 60, 15, 2.2, 36, 240, 46
MIB = 2 ** 20


def newest_full_run(rows: list, config: str, count: int) -> dict:
    """{image: row} of the newest run of config that covers every image of the full set."""
    runs = {}
    for r in rows:
        if r['config'] == config and r['seed'] == '42' and int(r['num_gaussians']) == count:
            runs.setdefault(r['run_id'], {})[r['image']] = r
    complete = [run for run in sorted(runs) if len(runs[run]) >= 40]
    if not complete:
        raise SystemExit(f'{config}: no complete 40-image run in runs.csv; run evaluate.py first')
    return runs[complete[-1]]


def main():
    harness = H.load_harness(os.path.join(REPO_ROOT, 'configs', 'harness.yaml'))
    _, images = H.load_eval_set(harness, 'full')
    names = [n for n, _ in images]
    with open(os.path.join(H.CSV_DIR, 'runs.csv'), encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    runs = {config: newest_full_run(rows, config, count) for config, count in CONFIGS}

    r = harness['render']
    cameras = orbit_cameras(r['azimuths'], r['elevation'], r['distance'])
    metrics = Metrics(harness['metrics']['lpips_net'], harness['metrics']['clip_model'])
    views = lambda config, name: render(load_ply(os.path.join(H.output_dir(config), f'{name}.ply')), cameras, r['fov'],
                                        r['resolution'], tuple(r['background']))[0]
    out = []
    for name in names:
        full = views(FULL, name)
        for config, count in CONFIGS:
            path = os.path.join(H.output_dir(config), f'{name}.ply')
            with open(path, 'rb') as f:
                gzip_bytes = len(gzip.compress(f.read(), compresslevel=6))
            run = runs[config][name]
            out.append({'config': config, 'run_id': run['run_id'], 'num_gaussians': count, 'image': name,
                        'ply_bytes': os.path.getsize(path), 'gzip_bytes': gzip_bytes,
                        'lpips_ref': float(run['lpips_ref']), 'clip_ref': float(run['clip_ref']),
                        'iou_ref': float(run['iou_ref']),
                        'lpips_vs_262144': 0.0 if config == FULL else round(metrics.lpips(views(config, name), full), 5)})
        print(name, flush=True)
    path = os.path.join(H.CSV_DIR, 'gaussian_sizes.csv')
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)

    print(f'\nK=10 student, {len(names)} images, seed 42')
    print(f'{"Gaussians":>9s} {".ply MiB":>8s} {"gzip MiB":>8s} {"LPIPS vs original mean / median":>32s} '
          f'{"vs 262,144 mean / max":>22s} {"CLIP":>6s} {"IoU":>6s}')
    sizes = {}
    for config, count in CONFIGS:
        mine = [x for x in out if x['config'] == config]
        col = lambda k: [x[k] for x in mine]
        sizes[config] = st.mean(col('ply_bytes')) / MIB
        print(f'{count:9,d} {sizes[config]:8.2f} {st.mean(col("gzip_bytes")) / MIB:8.2f} '
              f'{st.mean(col("lpips_ref")):20.4f} / {st.median(col("lpips_ref")):.4f} '
              f'{st.mean(col("lpips_vs_262144")):13.4f} / {max(col("lpips_vs_262144")):.4f} '
              f'{st.mean(col("clip_ref")):6.4f} {st.mean(col("iou_ref")):6.3f}')
    print('wrote', path)
    figure(sizes)
    smallest = [x for x in out if x['num_gaussians'] == CONFIGS[-1][1]]
    detail(max(smallest, key=lambda x: x['lpips_vs_262144'])['image'], sizes)


def figure(sizes: dict):
    columns = [('baseline', 'original, 50 steps', '262,144')] + [(c, '10-step student', f'{n:,d}') for c, n in CONFIGS]
    picture = Image.new('RGB', (CELL * (len(columns) + 1), HEADER + CELL * len(FIGURE_IMAGES)), 'white')
    draw = ImageDraw.Draw(picture)
    draw.text((CELL * 0.5, 23), 'input photo', fill='black', font=ImageFont.load_default(16), anchor='mm')
    for c, (config, title, count) in enumerate(columns, start=1):
        size = f', {sizes[config]:.1f} MiB' if config in sizes else ''
        draw.text((CELL * (c + 0.5), 14), title, fill='black', font=ImageFont.load_default(16), anchor='mm')
        draw.text((CELL * (c + 0.5), 33), f'{count} Gaussians{size}', fill=(90, 90, 90),
                  font=ImageFont.load_default(14), anchor='mm')
    camera = orbit_cameras([AZIMUTH], ELEVATION, DISTANCE)
    for row, name in enumerate(FIGURE_IMAGES):
        photo = Image.open(os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples', f'{name}.webp'))
        photo = photo.convert('RGBA')
        photo.thumbnail((CELL, CELL), Image.LANCZOS)
        y = HEADER + CELL * row
        draw.rectangle([0, y, CELL, y + CELL], fill='black')
        picture.paste(photo, ((CELL - photo.width) // 2, y + (CELL - photo.height) // 2), photo)
        for c, (config, _, _) in enumerate(columns, start=1):
            splats = load_ply(os.path.join(H.output_dir(config), f'{name}.ply'))
            rgb, _ = render(splats, camera, FOV, 2 * CELL, background=(0, 0, 0))
            picture.paste(Image.fromarray(to_uint8(rgb[0])).resize((CELL, CELL), Image.LANCZOS), (CELL * c, y))
        draw.line([(0, y), (picture.width, y)], fill=(60, 60, 60))
    path = os.path.join(REPO_ROOT, 'results', 'grids', 'gaussian_sizes.png')
    picture.save(path, optimize=True)
    print(path, picture.size, f'{os.path.getsize(path) / 1e6:.1f} MB')


def detail(name: str, sizes: dict, cell: int = 480):
    """One object from two directions, large, at every count: where fewer Gaussians show."""
    picture = Image.new('RGB', (cell * len(CONFIGS), HEADER + cell * 2), 'white')
    draw = ImageDraw.Draw(picture)
    cameras = orbit_cameras([AZIMUTH, AZIMUTH + 180], ELEVATION, DISTANCE * 0.8)
    for c, (config, count) in enumerate(CONFIGS):
        draw.text((cell * (c + 0.5), 23), f'{name}: {count:,d} Gaussians, {sizes[config]:.1f} MiB', fill='black',
                  font=ImageFont.load_default(16), anchor='mm')
        rgb, _ = render(load_ply(os.path.join(H.output_dir(config), f'{name}.ply')), cameras, FOV, cell, (0, 0, 0))
        for row in range(2):
            picture.paste(Image.fromarray(to_uint8(rgb[row])), (cell * c, HEADER + cell * row))
    path = os.path.join(REPO_ROOT, 'results', 'grids', 'gaussian_sizes_detail.png')
    picture.save(path, optimize=True)
    print(path, picture.size, f'{os.path.getsize(path) / 1e6:.1f} MB')


if __name__ == '__main__':
    with torch.no_grad():
        main()
