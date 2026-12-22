"""Give every catalog object the service's feature vector, then make it visible to the server (지시 19-1).

usage (on the PC with Idol and the DINOv3 weights, from the repository root):
  .venv\\Scripts\\python.exe scripts\\embed_catalog.py [--catalog catalog/gso] [--cache .cache/gso]
      [--config configs/distill2_k10_g131072.yaml] [--check third_party/idol-sdk/demo/examples]

The server ranks "similar objects" by the dot product of a job's model_embedding.json with each catalog object's
(Orbit-backend server.py, similar()). Those vectors only mean something if both come from the same steps: the object
found and cropped, the background removed, 1024 x 1024, DINOv3 ViT-H+/16, the class token scaled to length 1. A job
gets its vector from IdolLite.generate(); this script calls IdolLite.embed(), which runs the same steps without
generating a 3D object (src/idol_compress/lite.py), with mode 'real' as the server's jobs do.

For each folder made by scripts/build_catalog.py it encodes the object's full-size picture (640 x 460, from --cache or
downloaded again from source.json's "picture"), then writes
  model_embedding.json  the vector (src/idol_compress/embedding.py format, the same file a job writes)
  info.json             written last: the server lists a folder once this file is there
and fills embedding_b64 in catalog/fixtures/catalog_gso.json. Folders that already have model_embedding.json are
skipped, so a stopped run continues where it stopped. Loads the models (about 2 min), then about 2 s per picture.

--check: afterwards, for every --check-every-th picture in that folder (12 of the 94 demo pictures), the five closest catalog objects, written to
docs/catalog_check.md as a table (a picture to judge by eye, not a score)."""
import argparse
import base64
import json
import os
import sys
import time
import urllib.parse
import urllib.request

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from idol_compress import embedding  # noqa: E402

PHOTOS = ('.jpg', '.jpeg', '.png', '.webp')


def picture(source: dict, cache: str) -> str:
    path = os.path.join(cache, 'img', source['gso_name'] + '.jpg')
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        url = urllib.parse.quote(source['picture'], safe=':/%')  # two names have 'é' (Pokémon); HTTP wants ASCII
        with urllib.request.urlopen(url, timeout=60) as r, open(path, 'wb') as f:
            f.write(r.read())
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--catalog', default='catalog/gso')
    ap.add_argument('--fixture', default='catalog/fixtures/catalog_gso.json')
    ap.add_argument('--cache', default='.cache/gso')
    ap.add_argument('--config', default='configs/distill2_k10_g131072.yaml')
    ap.add_argument('--check', default='third_party/idol-sdk/demo/examples')
    ap.add_argument('--check-every', type=int, default=8, help='every n-th picture of --check (94 demo pictures -> 12)')
    ap.add_argument('--report', default='docs/catalog_check.md')
    args = ap.parse_args()

    from idol_compress.lite import IdolLite
    folders = sorted(d for d in os.listdir(args.catalog) if os.path.isfile(os.path.join(args.catalog, d, 'source.json')))
    print(f'{len(folders)} objects in {args.catalog}', flush=True)
    with IdolLite(args.config) as idol:
        for i, folder in enumerate(folders, 1):
            out = os.path.join(args.catalog, folder)
            target = os.path.join(out, 'model_embedding.json')
            with open(os.path.join(out, 'source.json'), encoding='utf-8') as f:
                source = json.load(f)
            if not os.path.exists(target):
                start = time.perf_counter()
                found, _ = idol.embed(picture(source, args.cache), mode='real')
                embedding.save(target, found['cls'], 'cls', 'real')
                print(f'[{i}/{len(folders)}] {folder}  {time.perf_counter() - start:.2f}s', flush=True)
            info = dict(title=source['title'], source=source['source'], license=source['license'],
                        credit=source['credit'], has_3d=False)
            with open(os.path.join(out, 'info.json'), 'w', encoding='utf-8') as f:
                json.dump(info, f, ensure_ascii=False)

        # the fixture: same objects, now with their vectors
        with open(args.fixture, encoding='utf-8') as f:
            fixture = json.load(f)
        for row in fixture:
            path = os.path.join(args.catalog, row['pk'], 'model_embedding.json')
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    record = json.load(f)
                row['fields'].update(embedding_model=record['model'], embedding_b64=record['vector_b64'])
        with open(args.fixture, 'w', encoding='utf-8') as f:
            json.dump(fixture, f, ensure_ascii=False, indent=1)

        if args.check and os.path.isdir(args.check):
            names = [r['pk'] for r in fixture if r['fields']['embedding_b64']]
            titles = {r['pk']: (r['fields']['title'], r['fields']['category'] or '-') for r in fixture}
            database = np.stack([np.frombuffer(base64.b64decode(r['fields']['embedding_b64']), dtype='<f4')
                                 for r in fixture if r['fields']['embedding_b64']])
            lines = ['# 닮은 물체 상위 5개 확인 (scripts/embed_catalog.py --check)', '',
                     f'카탈로그 {len(names)}개(Google Scanned Objects, CC BY 4.0)에서, 아래 사진마다 서비스와 같은 벡터로 '
                     '가장 가까운 5개입니다. 숫자는 코사인 유사도(1이 같은 방향)입니다. 서비스는 0.2 아래면 "비슷한 물체 없음"으로 '
                     '보여 줍니다. 같은 종류가 위에 오는지는 사람이 보고 판단합니다.', '',
                     '| 사진 | 1 | 2 | 3 | 4 | 5 |', '|---|---|---|---|---|---|']
            pictures = sorted(os.path.join(args.check, p) for p in os.listdir(args.check) if p.lower().endswith(PHOTOS))
            for path in pictures[::args.check_every]:
                found, _ = idol.embed(path, mode='real')
                hits = embedding.top_k(found['cls'], database, k=5)
                cells = [f'{titles[names[j]][0]} ({titles[names[j]][1]}) {s:.2f}' for j, s in hits]
                lines.append(f'| {os.path.basename(path)} | ' + ' | '.join(cells) + ' |')
            os.makedirs(os.path.dirname(args.report), exist_ok=True)
            with open(args.report, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines) + '\n')
            print('check ->', args.report)


if __name__ == '__main__':
    main()
