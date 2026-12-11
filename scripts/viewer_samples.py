"""Copy a few light Idol results into frontend/samples/ so the viewer demo can open them (scripts/serve_viewer.py).

usage: python scripts/viewer_samples.py [--single DIR ...] [--pair A_DIR B_DIR] [--objects name ...]

--single  folders of results to list one by one (default: results/outputs/viewer_lite, written by scripts/idol_lite.py
          with configs/distill2_k10_g131072.yaml, so with the camera format the server will return)
--pair    two result folders to show side by side for the same objects (default: fast mode vs int8 + 20 steps)
--objects objects for the pairs (default: five of the evaluation pictures)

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


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--single', nargs='*', default=['viewer_lite'])
    parser.add_argument('--pair', nargs=2, default=list(PAIR))
    parser.add_argument('--objects', nargs='*', default=list(OBJECTS))
    args = parser.parse_args()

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
