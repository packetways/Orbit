"""Product shots of our own 3D results for the web app's first screen (frontend/app/components/Showcase.js).

usage (from the repository root):
  .venv\\Scripts\\python.exe scripts\\showcase_shots.py
      [--results results/outputs/distill2_k10_g131072] [--hero iris-scooter] [--cards fig-alien food-strawberry ...]
  .venv\\Scripts\\python.exe scripts\\showcase_shots.py --sheet sheet.jpg   (every result, small, to choose from)

Writes frontend/app/media/showcase/:
- turn-00.jpg … turn-17.jpg  the hero object, a full turn 20 degrees apart, 840 x 655 (frame 0 = front three-quarter).
                             18 frames, not 36, to spare a phone's data (12/14); --frames changes it (and FRAMES in Showcase.js)
- card-<name>.jpg            each card's object, 720 x 720, from 35 degrees beside the input photo's own view
- photo-<name>.jpg           the photo it was made from (idol-sdk's demo image), 240 x 240

Each shot is the object as Idol made it (gsplat, the same renderer as the evaluation), on the page's light grey
#f5f5f7, through a longer lens than the input camera (26 degrees) and from a little above (8-10 degrees). The soft
shadow under it is two flat, dark, half-clear Gaussians laid on the floor under the object (a wide one and a small
one where it touches), drawn with it, so the shadow is seen in the same perspective as the object."""
import argparse
import json
import math
import os

import torch
from PIL import Image, ImageDraw, ImageOps

from idol_compress.env import REPO_ROOT
from idol_compress.render import Splats, direction, load_ply, look_at, render

BG = (245 / 255, 245 / 255, 247 / 255)  # #f5f5f7, the page's light grey: the pictures sit on it without an edge
OUT = os.path.join(REPO_ROOT, 'frontend', 'app', 'media', 'showcase')
EXAMPLES = os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples')
CARDS = ('fig-alien', 'food-strawberry', 'fur-egg-chair', 'nb-boombox', 'obj-perfume')


def scene(results: str, name: str) -> tuple:
    """The object with its floor shadow, its input camera, the centre and size of its solid part."""
    s = load_ply(os.path.join(results, f'{name}.ply'))
    with open(os.path.join(results, f'{name}_camera.json'), encoding='utf-8') as f:
        cam = json.load(f)
    solid = s.means[s.opacities > 0.3]
    lo, hi = torch.quantile(solid, 0.005, 0), torch.quantile(solid, 0.995, 0)  # stray specks do not count
    centre, size = (lo + hi) / 2, hi - lo
    r = 0.5 * max(size[0].item(), size[1].item())
    dev = s.means.device
    floor = [[centre[0].item(), centre[1].item(), lo[2].item() - 0.004]] * 2
    shadow = Splats(torch.tensor(floor, device=dev),
                    torch.tensor([[1.0, 0, 0, 0]] * 2, device=dev),
                    torch.tensor([[r * .62, r * .62, 1e-4], [r * .34, r * .34, 1e-4]], device=dev),
                    torch.tensor([.30, .22], device=dev),
                    torch.zeros(2, 3, device=dev))
    both = Splats(*(torch.cat([getattr(s, k), getattr(shadow, k)]) for k in ('means', 'quats', 'scales', 'opacities', 'colors')))
    return both, cam, centre.cpu(), size.cpu()


def shot(sp, cam, centre, size, az_deg, elev_deg=10.0, fov=26.0, res=840, fill=.74, aspect=1.0) -> Image.Image:
    """az_deg: degrees beside the input photo's view. fill: how much of the picture the object's diagonal takes."""
    dist = 0.5 * size.norm().item() / math.tan(math.radians(fov / 2)) / fill
    eye = centre + dist * direction(cam['yaw'] + math.radians(az_deg), math.radians(elev_deg))
    rgb, _ = render(sp, look_at(eye, centre)[None], fov, res * 2, BG)  # twice as big, then down: smoother edges
    im = Image.fromarray((rgb[0].cpu().numpy() * 255 + .5).astype('uint8')).resize((res, res), Image.LANCZOS)
    if aspect < 1:  # keep the middle band (the object and its shadow sit a little low)
        h = round(res * aspect)
        top = round((res - h) / 2 + res * .03)
        im = im.crop((0, top, res, top + h))
    return im


def save(im: Image.Image, path: str, quality: int):
    im.save(path, quality=quality, optimize=True, progressive=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--results', default=os.path.join(REPO_ROOT, 'results', 'outputs', 'distill2_k10_g131072'))
    p.add_argument('--hero', default='iris-scooter')
    p.add_argument('--hero-start', type=float, default=255, help='degrees beside the input view for frame 0')
    p.add_argument('--frames', type=int, default=18)
    p.add_argument('--cards', nargs='*', default=list(CARDS))
    p.add_argument('--sheet', help='instead: every result in --results, small, in one picture')
    args = p.parse_args()

    if args.sheet:
        names = sorted(f[:-4] for f in os.listdir(args.results) if f.endswith('.ply'))
        cols, t = 8, 220
        sheet = Image.new('RGB', (cols * t, math.ceil(len(names) / cols) * (t + 18)), 'white')
        d = ImageDraw.Draw(sheet)
        for i, n in enumerate(names):
            x, y = (i % cols) * t, (i // cols) * (t + 18)
            sheet.paste(shot(*scene(args.results, n), 35, res=t), (x, y))
            d.text((x + 4, y + t + 2), n, fill='black')
        save(sheet, args.sheet, 85)
        return print(f'{len(names)} results -> {args.sheet}')

    os.makedirs(OUT, exist_ok=True)
    hero = scene(args.results, args.hero)
    for k in range(args.frames):
        im = shot(*hero, args.hero_start + 360 * k / args.frames, elev_deg=8, fill=.9, aspect=.78)
        save(im, os.path.join(OUT, f'turn-{k:02d}.jpg'), 78)
    for name in args.cards:
        save(shot(*scene(args.results, name), 35, res=720, fill=.7), os.path.join(OUT, f'card-{name}.jpg'), 82)
        photo = Image.open(os.path.join(EXAMPLES, f'{name}.webp')).convert('RGB')
        save(ImageOps.fit(photo, (240, 240), Image.LANCZOS), os.path.join(OUT, f'photo-{name}.jpg'), 82)
    print(f'{args.frames} turn frames + {len(args.cards)} cards -> {os.path.relpath(OUT, REPO_ROOT)}')


if __name__ == '__main__':
    main()
