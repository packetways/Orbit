"""Check the light Idol wrapper (src/idol_compress/lite.py) itself; the overlay check of its files is check_lite.py.

usage: python scripts/check_lite_wrapper.py

1. same result: IdolLite.generate writes byte for byte the .ply and the input image that the runner gives without it
2. mask and crop: an object pasted into a larger photo at a known place, with its mask in another file (the CO3D
   layout). crop.box must be the box of the original picture moved to that place
3. bad masks (wrong size, empty) are refused with a clear message
4. close() gives the GPU memory back
The correction of the camera is tested with known cameras in check_camera_fit.py; here only that it runs and fits.
"""
import os
import tempfile

import numpy as np
import torch
from PIL import Image

import idol_compress  # noqa: F401
from idol_compress.env import REPO_ROOT
from idol_compress.lite import IdolLite
from idol_compress.runner import GIB

EXAMPLES = os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples')


def same_bytes(a: str, b: str) -> bool:
    with open(a, 'rb') as fa, open(b, 'rb') as fb:
        return fa.read() == fb.read()


def main():
    results = []

    def report(name: str, ok: bool, detail: str = ''):
        results.append(ok)
        print(f'{"OK  " if ok else "FAIL"} {name}{": " + detail if detail else ""}', flush=True)

    idol = IdolLite()
    with tempfile.TemporaryDirectory() as tmp:
        for name, mode in (('nb-armchair', 'synthetic'), ('toy-train', 'real')):
            path = os.path.join(EXAMPLES, f'{name}.webp')
            idol.generate(path, tmp, mode=mode)  # the first call compiles
            ours = idol.generate(path, tmp, mode=mode)
            fit = ours.camera['fit']
            report(f'camera corrected, {name}', fit['reliable'], f'IoU {fit["iou_before"]:.2f} -> {fit["iou_after"]:.2f}, '
                   f'turned {fit["yaw_change_deg"]:+.0f} degrees')
            gen = idol.config.generation
            gen = type(gen)(**{**vars(gen), 'mode': mode, 'crop_margin': None, 'seed': 42})
            output, _ = idol.runner(path, gen)
            plain = os.path.join(tmp, 'plain.ply')
            output.gaussian.save_ply(plain)
            pixels = np.array_equal(np.asarray(Image.open(ours.input_path)), np.asarray(output.preprocessed_image))
            report(f'same result, {name} ({mode})', pixels and same_bytes(ours.ply_path, plain),
                   f'input pixels {"equal" if pixels else "DIFFERENT"}, {ours.seconds:.1f}s, '
                   f'peak {ours.peak_vram_gib:.2f} GiB')

        # a 768 x 768 picture pasted into a 2000 x 1500 photo of noise, upper left corner at (900, 300)
        source = Image.open(os.path.join(EXAMPLES, 'nb-armchair.webp')).convert('RGB')
        size = idol.pipe.config['image_size']
        cut = idol.pipe.background_remover.remove_background(source.resize((size, size), Image.LANCZOS))
        alpha = cut.getchannel(3).resize(source.size, Image.LANCZOS).point(lambda v: 255 if v >= 128 else 0)
        noise = np.random.default_rng(0).integers(0, 255, (1500, 2000, 3), dtype=np.uint8)
        photo, mask = Image.fromarray(noise), Image.new('L', (2000, 1500), 0)
        at = (900, 300)
        photo.paste(source, at, alpha)
        mask.paste(alpha, at)
        photo_path, mask_path = os.path.join(tmp, 'frame000001.png'), os.path.join(tmp, 'mask.png')
        photo.save(photo_path)
        mask.save(mask_path)
        alone = idol.generate(source, tmp, mask=alpha, name='alone')
        placed = idol.generate(photo_path, tmp, mask=mask_path)
        want = [v + at[i % 2] for i, v in enumerate(alone.camera['crop']['box'])]
        got = placed.camera['crop']['box']
        error = max(abs(a - b) for a, b in zip(want, got))
        a, b = (np.asarray(Image.open(r.input_path), dtype=np.float32) for r in (alone, placed))
        outside = (b.max(-1) > 2).mean() - (a.max(-1) > 2).mean()
        report('mask and crop', error <= 3 and abs(outside) < 0.01,
               f'box off by at most {error:.1f} photo pixels, mean pixel difference {np.abs(a - b).mean():.2f} / 255, '
               f'background leaked into {outside * 100:+.2f}% of the input')
        x0, y0, x1, y1 = got
        crop = photo.crop([round(v) for v in got]).resize((size, size), Image.LANCZOS)
        inside = np.asarray(Image.open(placed.input_path), dtype=np.float32)
        solid = inside.max(-1) > 40
        back = np.abs(np.asarray(crop, dtype=np.float32) - inside)[solid].mean()
        report('crop.box cuts the input image out of the photo', back < 8, f'mean difference on the object {back:.2f} / 255')

        for what, bad in (('mask of another size', Image.new('L', (10, 10), 255)), ('empty mask', Image.new('L', source.size, 0))):
            try:
                idol.generate(source, tmp, mask=bad, name='bad')
                report(what, False, 'accepted')
            except ValueError as e:
                report(what, True, f'refused, "{e}"')

    before = torch.cuda.memory_allocated() / GIB
    del output, ours, alone, placed
    idol.close()
    after = torch.cuda.memory_allocated() / GIB
    report('close() frees the GPU', after < 0.1, f'{before:.2f} -> {after:.2f} GiB in tensors, '
                                                 f'{torch.cuda.memory_reserved() / GIB:.2f} GiB reserved')
    print('RESULT:', 'all passed' if all(results) else f'{results.count(False)} FAILED')
    raise SystemExit(0 if all(results) else 1)


if __name__ == '__main__':
    main()
