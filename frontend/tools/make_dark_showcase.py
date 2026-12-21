"""Dark copies of the showcase renders: the light grey ground (#f5f5f7) becomes the dark tile (#1d1d1f).

The renders are one object over a flat ground with a soft contact shadow. The ground (with its shadow) is the
neutral, smooth part joined to the picture's edge; everything else is the object and is kept as it is. The shadow
keeps its darkness as a ratio of the ground, so it still reads on the dark tile.
Usage: python make_dark.py SRC_DIR OUT_DIR file1.jpg file2.jpg ...
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

LIGHT = np.array([245, 245, 247], float)
DARK = np.array([29, 29, 31], float)


def darken(img):
    a = np.asarray(img.convert('RGB')).astype(float)
    shade = a / LIGHT                                  # 1 = bare ground, < 1 = in the shadow
    grey = shade.max(2) - shade.min(2) < 0.035         # neutral, like the ground
    lum = a.mean(2)
    smooth = np.hypot(ndimage.sobel(lum, 0), ndimage.sobel(lum, 1)) < 40   # no edges (chrome, seams have them)
    cand = grey & smooth & (shade.mean(2) > 0.35)
    labels, n = ndimage.label(cand)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    keep = set(edge[edge > 0].tolist())
    # ground closed in by the object (between a tassel and a bottle): bare ground colour, and not a speck
    near = np.abs(a - LIGHT).max(2) <= 4
    for i, sl in enumerate(ndimage.find_objects(labels), 1):
        if i in keep or sl is None:
            continue
        part = labels[sl] == i
        if part.sum() >= 80 and near[sl][part].mean() > 0.9:
            keep.add(i)
    ground = np.isin(labels, list(keep))
    ground = ndimage.binary_opening(ground, iterations=1)
    # specks: tiny bits of "object" in the ground that are light (stray splats, ground caught in an edge)
    olab, _ = ndimage.label(~ground)
    for i, sl in enumerate(ndimage.find_objects(olab), 1):
        part = olab[sl] == i
        if part.sum() < 40 and a[sl][part].mean() > 200:
            ground[sl][part] = True
    obj = ~ground
    # the edge band: object pixels within 4 px of the ground are partly ground; unmix each against the nearest
    # solid object colour (a pixel = alpha * object + (1 - alpha) * ground)
    core = ndimage.binary_erosion(obj, iterations=4)
    band = obj & ~core
    _, idx = ndimage.distance_transform_edt(~core, return_indices=True)
    C = a[idx[0], idx[1]]                              # nearest solid object colour
    _, gidx = ndimage.distance_transform_edt(~ground, return_indices=True)
    sg = np.clip(shade.mean(2)[gidx[0], gidx[1]], 0, 1)[..., None]   # the ground's shade next to it
    B = LIGHT * sg
    d = C - B
    dd = (d * d).sum(2)
    alpha = np.where(dd > 900, ((a - B) * d).sum(2) / np.maximum(dd, 1), 1.0)   # light objects: keep as they are
    alpha = np.clip(alpha, 0, 1)
    alpha = np.where(np.abs(a - B).max(2) <= 14, 0.0, alpha)   # a band pixel that is just the ground's colour
    alpha = np.where(band, alpha, obj.astype(float))[..., None]
    s = np.clip(shade.mean(2, keepdims=True), 0, 1)
    ground_new = np.where(ground[..., None], DARK * s ** 1.6, DARK * sg ** 1.6)
    with np.errstate(divide='ignore', invalid='ignore'):
        fg = np.where(alpha > 0.05, B + (a - B) / alpha, C)
    fg = np.clip(fg, 0, 255)
    out = alpha * fg + (1 - alpha) * ground_new
    return Image.fromarray(out.round().astype(np.uint8))


if __name__ == '__main__':
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[3:]:
        darken(Image.open(src / name)).save(dst / name, quality=88, optimize=True, progressive=True)
        print(name)
