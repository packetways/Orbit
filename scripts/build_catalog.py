"""Make the "similar objects" catalog from Google Scanned Objects (지시 19-1): pictures, names, sources, licenses.

usage: python scripts/build_catalog.py [--out catalog/gso] [--cache .cache/gso] [--shoe-every 5]

Google Scanned Objects (GSO, Google Research, https://fuel.gazebosim.org/1.0/GoogleResearch/models) is 1,033 household objects
scanned in 3D, each with five pictures of the scanned object on white (640 x 460). Every one is licensed Creative
Commons Attribution 4.0 International: copying and redistribution are allowed, commercial use too, with credit. This
script reads the license of every object from its own metadata.pbtxt and stops if one is not CC BY 4.0.

What it keeps: every object except shoes, and one shoe in --shoe-every (shoes are a quarter of GSO, 254 of 1,033, and
would fill the top five with shoes). For each object it writes, in --out/gso-<name>/:
  thumb.jpg     the first picture, longest side 256 px (the server serves it as the item's picture)
  source.json   name, category, brand, source page, license, and the picture it came from
It does not write info.json or model_embedding.json. The server lists an object as soon as info.json is there and
then reads model_embedding.json, so a folder without a vector must not have info.json. scripts/embed_catalog.py, on
the PC with Idol, adds both with the same vector the service uses (IdolLite.embed).

Also writes --out/sources.csv (one row per object: the 출처 표) and catalog/fixtures/catalog_gso.json (a Django
fixture: model, pk, fields), the vectors left empty until embed_catalog.py fills them.

Standard library and Pillow only. Downloads go through --cache, so a second run reads nothing from the network."""
import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

FUEL = 'https://fuel.gazebosim.org/1.0/GoogleResearch/models'
PAGE = FUEL + '/'  # the object's record at Gazebo Fuel: name, owner, license
LICENSE = 'Creative Commons Attribution 4.0 International'
LICENSE_URL = 'https://creativecommons.org/licenses/by/4.0/'
CREDIT = 'Google Scanned Objects, Google Research (Downs et al., ICRA 2022), CC BY 4.0'
THUMB = 256


def fetch(url: str, path: str) -> bytes:
    if os.path.exists(path) and os.path.getsize(path) > 0:
        with open(path, 'rb') as f:
            return f.read()
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                data = r.read()
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)
    return data


def models(cache: str) -> list:
    found, page = [], 1
    while True:
        data = json.loads(fetch(f'{FUEL}?per_page=100&page={page}', os.path.join(cache, f'list-{page}.json')))
        if not isinstance(data, list) or not data:
            break
        found += data
        if len(data) < 100:
            break
        page += 1
    return found


def field(text: str, pattern: str) -> str:
    m = re.search(pattern, text)
    return m.group(1) if m else ''


def folder_name(name: str) -> str:
    """The server takes [a-z0-9_-] in a media address and shows the folder name after its first '-', '-' as spaces."""
    return 'gso-' + re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', name.lower())).strip('-')


def describe(name: str, cache: str) -> dict:
    files = f'{FUEL}/{name}/tip/files'
    meta = fetch(f'{files}/metadata.pbtxt', os.path.join(cache, 'meta', name + '.pbtxt')).decode('utf-8')
    picture = f'{files}/thumbnails/0.jpg'
    fetch(picture, os.path.join(cache, 'img', name + '.jpg'))
    return dict(name=name, category=field(meta, r'categories\s*\{\s*first:\s*"([^"]*)"'),
                brand=field(meta, r'key: "brand"\s*value: "([^"]*)"'), license=field(meta, r'license: "([^"]*)"'),
                picture=picture, page=PAGE + name)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default='catalog/gso')
    ap.add_argument('--fixture', default='catalog/fixtures/catalog_gso.json')
    ap.add_argument('--cache', default='.cache/gso')
    ap.add_argument('--shoe-every', type=int, default=5)
    args = ap.parse_args()

    listed = models(args.cache)
    print(f'GSO: {len(listed)} objects listed', flush=True)
    with ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(lambda m: describe(m['name'], args.cache), sorted(listed, key=lambda m: m['name'])))
    other = [r['name'] for r in rows if r['license'] != LICENSE]
    if other:
        sys.exit(f'stopped: {len(other)} objects are not {LICENSE}: {other[:5]}')

    shoes = [r for r in rows if r['category'] == 'Shoe']
    kept = [r for r in rows if r['category'] != 'Shoe'] + shoes[::args.shoe_every]
    kept.sort(key=lambda r: r['name'])
    names = [folder_name(r['name']) for r in kept]
    if len(set(names)) != len(names):
        sys.exit('stopped: two objects have the same folder name')

    os.makedirs(args.out, exist_ok=True)
    fixture = []
    for row, folder in zip(kept, names):
        out = os.path.join(args.out, folder)
        os.makedirs(out, exist_ok=True)
        with Image.open(os.path.join(args.cache, 'img', row['name'] + '.jpg')) as im:
            im = im.convert('RGB')
            im.thumbnail((THUMB, THUMB), Image.LANCZOS)
            im.save(os.path.join(out, 'thumb.jpg'), quality=85, optimize=True)
        source = dict(id=folder, title=row['name'].replace('_', ' '), gso_name=row['name'], category=row['category'],
                      brand=row['brand'], source='Google Scanned Objects', page=row['page'], picture=row['picture'],
                      license=LICENSE, license_url=LICENSE_URL, credit=CREDIT, has_3d=False)
        with open(os.path.join(out, 'source.json'), 'w', encoding='utf-8') as f:
            json.dump(source, f, ensure_ascii=False, indent=1)
        fixture.append(dict(model='catalog.catalogitem', pk=folder, fields=dict(
            title=source['title'], category=row['category'], brand=row['brand'], source=source['source'],
            source_url=row['page'], license=LICENSE, license_url=LICENSE_URL,
            thumbnail=f'catalog/{folder}/thumb.jpg', has_3d=False, embedding_model=None, embedding_b64=None)))

    with open(os.path.join(args.out, 'sources.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['folder', 'gso_name', 'category', 'brand', 'license', 'source_page'])
        for row, folder in zip(kept, names):
            w.writerow([folder, row['name'], row['category'] or '(none)', row['brand'], 'CC BY 4.0', row['page']])
    os.makedirs(os.path.dirname(args.fixture), exist_ok=True)
    with open(args.fixture, 'w', encoding='utf-8') as f:
        json.dump(fixture, f, ensure_ascii=False, indent=1)
    by = {}
    for r in kept:
        by[r['category'] or '(none)'] = by.get(r['category'] or '(none)', 0) + 1
    print(f'kept {len(kept)} ({len(shoes[::args.shoe_every])} of {len(shoes)} shoes) -> {args.out}, {args.fixture}')
    print(', '.join(f'{k} {v}' for k, v in sorted(by.items(), key=lambda kv: -kv[1])))


if __name__ == '__main__':
    main()
