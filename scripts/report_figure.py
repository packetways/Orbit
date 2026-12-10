"""The comparison picture of the README: the 8 quick evaluation images, one column per configuration.

usage: python scripts/report_figure.py        (needs the .ply files evaluate.py leaves in results/outputs)

Every object is rendered from the same fixed camera, so a student that puts an object down turned shows up as turned.
Times come from results/csv/summary.csv."""
import csv
import os

import yaml
from PIL import Image, ImageDraw, ImageFont

from idol_compress.env import REPO_ROOT
from idol_compress.grid import to_uint8
from idol_compress.render import load_ply, orbit_cameras, render

COLUMNS = [('baseline', 'original, 50 steps'), ('int8_steps10', 'int8 + 10 steps'), ('distill2_k10', '10-step student'),
           ('distill2_k5', '5-step student'), ('steps3', '3 steps, no training')]
AZIMUTH, ELEVATION, DISTANCE, FOV = 60, 15, 2.2, 36
CELL, HEADER = 200, 46


def main():
    results = os.path.join(REPO_ROOT, 'results')
    with open(os.path.join(REPO_ROOT, 'configs', 'eval_set.yaml'), encoding='utf-8') as f:
        names = [os.path.splitext(n)[0] for n in yaml.safe_load(f)['quick']]
    with open(os.path.join(results, 'csv', 'summary.csv'), encoding='utf-8') as f:
        seconds = {r['config']: float(r['total_s_median']) for r in csv.DictReader(f) if r['subset'] == 'quick'}

    figure = Image.new('RGB', (CELL * (len(COLUMNS) + 1), HEADER + CELL * len(names)), 'white')
    draw = ImageDraw.Draw(figure)
    titles = [('input photo', '')] + [(title, f'{seconds[config]:.1f} s') for config, title in COLUMNS]
    for c, (title, time) in enumerate(titles):
        draw.text((CELL * (c + 0.5), 14), title, fill='black', font=ImageFont.load_default(16), anchor='mm')
        draw.text((CELL * (c + 0.5), 33), time, fill=(90, 90, 90), font=ImageFont.load_default(15), anchor='mm')

    camera = orbit_cameras([AZIMUTH], ELEVATION, DISTANCE)
    for r, name in enumerate(names):
        photo = Image.open(os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples', f'{name}.webp'))
        photo = photo.convert('RGBA')
        photo.thumbnail((CELL, CELL), Image.LANCZOS)
        y = HEADER + CELL * r
        draw.rectangle([0, y, CELL, y + CELL], fill='black')
        figure.paste(photo, ((CELL - photo.width) // 2, y + (CELL - photo.height) // 2), photo)
        for c, (config, _) in enumerate(COLUMNS, start=1):
            splats = load_ply(os.path.join(results, 'outputs', config, f'{name}.ply'))
            rgb, _ = render(splats, camera, FOV, 2 * CELL, background=(0, 0, 0))
            figure.paste(Image.fromarray(to_uint8(rgb[0])).resize((CELL, CELL), Image.LANCZOS), (CELL * c, y))
        draw.line([(0, y), (figure.width, y)], fill=(60, 60, 60))
    path = os.path.join(results, 'grids', 'report.png')
    figure.save(path, optimize=True)
    print(path, figure.size, f'{os.path.getsize(path) / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
