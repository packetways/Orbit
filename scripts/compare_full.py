"""Compare configs on the full evaluation set: is a student better than the training-free run of the same speed?

usage:
  python scripts/compare_full.py              # verdicts from runs.csv, then turns and cameras (renders, about 20 min)
  python scripts/compare_full.py --csv-only   # verdicts only, no GPU
  python scripts/compare_full.py --self-test  # can the turn search find a known turn? (reference outputs only)
  python scripts/compare_full.py --only distill2_k10_int8 distill2_k5_int8   # turns and cameras of these configs only

Needs evaluate.py runs on the full set. Writes results/csv/full_views.csv (one row per config and image).

The rules were fixed on 2026-12-11, before the results existed. A is better than B when all three hold:
  1. mean and median LPIPS against the reference are both lower
  2. A has the lower LPIPS on more than half of the images (a tie is not a win)
  3. mean CLIP against the reference (clip_ref) is not lower

A student with int8 on top (fixed on 2026-12-11, before those runs) can be combined with int8 when, against the same
student without int8, its mean LPIPS is at most 0.005 higher and its median time is lower. If either fails, it is not.

20 steps and int8 + 20 steps (added on 2026-12-11) are measured only: no rule judges them.

Turned objects. A result can be right and stand turned about the vertical axis. Every result is turned in steps of
5 degrees; the best turn is the one with the lowest LPIPS against the reference. It counts as turned when that turn is
more than 45 degrees and lowers LPIPS by at least 20%: objects that look alike all round match at any angle, so a
small gain says nothing. The LPIPS after turning is for interpretation only, not for the verdict.

Camera direction. camera_fit finds the camera that matches the input image; the error is how far Idol's prediction is
from it (yaw, pitch). Images where even the fitted camera does not match (IoU < 0.85) are left out."""
import argparse
import json
import os
import statistics as st
import warnings

warnings.filterwarnings('ignore')
import torch

import idol_compress  # noqa: F401  (cache paths before torch.compile)
from idol_compress import harness as H
from idol_compress.camera_fit import Camera, fit_camera
from idol_compress.env import REPO_ROOT
from idol_compress.metrics import Metrics
from idol_compress.render import load_ply, orbit_cameras, render

PAIRS = (('distill2_k10', 'steps5'), ('distill2_k5', 'steps3'))
COMBOS = (('distill2_k10_int8', 'distill2_k10'), ('distill2_k5_int8', 'distill2_k5'))
COMBO_LPIPS = 0.005  # how much worse the mean LPIPS may get with int8
CONFIGS = ('distill2_k10', 'steps5', 'distill2_k5', 'steps3', 'int8_steps10', 'distill2_k10_int8', 'distill2_k5_int8',
           'steps20', 'int8_steps20')
STEP = 5            # degrees between the turns that are tried
COARSE = 15         # first every 15 degrees, then every 5 around the best
TURNED_DEG = 45     # more than this ...
TURNED_GAIN = 0.8   # ... and LPIPS at most this fraction of the unturned LPIPS
OUT = os.path.join(H.CSV_DIR, 'full_views.csv')


def full_rows(config: str, names: list) -> dict:
    run = H.latest_run(config, 'full')
    rows = {r['image']: r for r in H.read_csv(os.path.join(H.CSV_DIR, 'runs.csv')) if r['run_id'] == run}
    missing = [n for n in names if n not in rows]
    if run is None or missing:
        raise SystemExit(f'{config}: no complete full run (missing {len(missing) if run else "all"} images)')
    return rows


def verdicts(names: list):
    table = {c: full_rows(c, names) for c in CONFIGS}
    values = lambda c, key: [float(table[c][n][key]) for n in names]
    print(f'{len(names)} images\n{"config":14s} {"median s":>8s} {"LPIPS mean":>10s} {"median":>7s} {"CLIP ref":>8s} '
          f'{"IoU":>6s} {"CLIP photo":>10s}')
    for c in CONFIGS:
        lp = values(c, 'lpips_ref')
        print(f'{c:14s} {st.median(values(c, "total_s")):8.2f} {st.mean(lp):10.4f} {st.median(lp):7.4f} '
              f'{st.mean(values(c, "clip_ref")):8.4f} {st.mean(values(c, "iou_ref")):6.3f} '
              f'{st.mean(values(c, "clip_views_in")):10.4f}')
    for a, b in PAIRS:
        la, lb = values(a, 'lpips_ref'), values(b, 'lpips_ref')
        wins, ties = sum(x < y for x, y in zip(la, lb)), sum(x == y for x, y in zip(la, lb))
        ca, cb = st.mean(values(a, 'clip_ref')), st.mean(values(b, 'clip_ref'))
        checks = {
            f'LPIPS mean {st.mean(la):.4f} < {st.mean(lb):.4f}': st.mean(la) < st.mean(lb),
            f'LPIPS median {st.median(la):.4f} < {st.median(lb):.4f}': st.median(la) < st.median(lb),
            f'wins {wins} of {len(names)} (ties {ties})': wins > len(names) / 2,
            f'CLIP {ca:.4f} >= {cb:.4f}': ca >= cb,
        }
        print(f'\n{a} against {b}: {"BETTER" if all(checks.values()) else "not better"} by the rules')
        for text, ok in checks.items():
            print(f'  {"yes" if ok else "NO ":3s} {text}')
    for a, b in COMBOS:
        la, lb = st.mean(values(a, 'lpips_ref')), st.mean(values(b, 'lpips_ref'))
        ta, tb = st.median(values(a, 'total_s')), st.median(values(b, 'total_s'))
        checks = {f'LPIPS mean {la:.4f} - {lb:.4f} = {la - lb:+.4f} <= {COMBO_LPIPS}': la - lb <= COMBO_LPIPS,
                  f'median time {ta:.2f} s < {tb:.2f} s': ta < tb}
        print(f'\n{a} against {b}: {"can be combined" if all(checks.values()) else "do not combine"} by the rule')
        for text, ok in checks.items():
            print(f'  {"yes" if ok else "NO ":3s} {text}')


class TurnSearch:
    def __init__(self, harness: dict):
        self.r = harness['render']
        self.metrics = Metrics(harness['metrics']['lpips_net'], harness['metrics']['clip_model'])
        self.every = range(0, 360, STEP)

    def views(self, splats, azimuths) -> torch.Tensor:
        cams = orbit_cameras(azimuths, self.r['elevation'], self.r['distance'])
        return torch.cat([render(splats, cams[i:i + 8], self.r['fov'], self.r['resolution'], (0, 0, 0))[0]
                          for i in range(0, len(cams), 8)])

    def __call__(self, splats, ref_views: torch.Tensor, offset: int = 0) -> tuple:
        """-> (best turn in degrees, LPIPS as it is, LPIPS after the turn). The turn is how far the object stands turned
        compared with the reference, in the direction of growing azimuth. offset: turn the object first (self-test)."""
        ring = self.views(splats, [a - offset for a in self.every])  # ring[k]: seen from azimuth k * STEP

        def score(turn):  # an object turned by `turn` looks from azimuth a + turn like the reference from a
            return self.metrics.lpips(ring[[(a + turn) % 360 // STEP for a in self.r['azimuths']]], ref_views)

        scores = {t: score(t) for t in range(0, 360, COARSE)}
        best = min(scores, key=scores.get)
        for t in range(best - COARSE + STEP, best + COARSE, STEP):
            scores.setdefault(t % 360, score(t % 360))
        best = min(scores, key=scores.get)
        return (best + 180) % 360 - 180, scores[0], scores[best]


def is_turned(turn: int, plain: float, turned: float) -> bool:
    return abs(turn) > TURNED_DEG and turned <= TURNED_GAIN * plain


def load(config: str, name: str):
    return load_ply(os.path.join(H.output_dir(config), f'{name}.ply'))


def self_test(names: list, search: TurnSearch, reference: str):
    """Turn the reference itself by known angles and find them again. The LPIPS in brackets is what that turn costs:
    where it is tiny (chess king, pretzel by 180) the object looks alike from both sides, and a real result that stands
    turned like that would neither be counted nor change its LPIPS much."""
    found, wrong = 0, []
    for name in names:
        splats = load(reference, name)
        ref = search.views(splats, search.r['azimuths'])
        answers = []
        for angle in (90, 180, -70):
            turn, plain, turned = search(splats, ref, offset=angle)
            answers.append((angle, turn, round(plain, 3), abs((turn - angle + 180) % 360 - 180) <= STEP))
        ok = all(a[3] for a in answers)
        found += ok
        if not ok:
            wrong.append(name)
        print(f'  {name:26s} ' + '  '.join(f'{a:+d} -> {t:+d} (LPIPS {p})' for a, t, p, _ in answers), flush=True)
    print(f'found all three turns on {found} of {len(names)} objects; not on: {", ".join(wrong) or "none"}')


def camera_error(config: str, name: str, splats) -> dict:
    folder = H.output_dir(config)
    with open(os.path.join(folder, f'{name}_camera.json')) as f:
        start = Camera.from_idol(json.load(f))
    photo, mask = H._load_input(os.path.join(folder, f'{name}_input.png'), 512)
    _, report = fit_camera(splats, photo[0], mask[0], start)
    return {'camera_yaw_error': report['yaw_change_deg'], 'camera_pitch_error': report['pitch_change_deg'],
            'camera_iou_before': report['iou_before'], 'camera_iou_fitted': report['iou_after'],
            'camera_reliable': int(report['reliable'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--csv-only', action='store_true')
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--only', nargs='+', help='measure turns and cameras of these configs and keep the other rows')
    args = parser.parse_args()
    harness = H.load_harness(os.path.join(REPO_ROOT, 'configs', 'harness.yaml'))
    reference = harness['reference']
    names = [name for name, _ in H.load_eval_set(harness, 'full')[1]]
    if args.self_test:
        return self_test(names, TurnSearch(harness), reference)
    verdicts(names)
    if args.csv_only:
        return

    search, rows = TurnSearch(harness), []
    refs = {n: search.views(load(reference, n), search.r['azimuths']).cpu() for n in names}
    print(f'\n{"config":14s} {"turned":>6s} {"LPIPS mean after turning":>24s} {"yaw error median / max":>22s} '
          f'{"pitch":>11s} {"images":>6s}')
    for config in args.only or (reference, *CONFIGS):
        mine = []
        for name in names:
            splats, row = load(config, name), {'config': config, 'image': name}
            if config != reference:
                turn, plain, turned = search(splats, refs[name].cuda())
                row.update(lpips=round(plain, 4), turn_deg=turn, lpips_after_turn=round(turned, 4),
                           turned=int(is_turned(turn, plain, turned)))
            row.update(camera_error(config, name, splats))
            mine.append(row)
        rows += mine
        ok = [r for r in mine if r['camera_reliable']]
        yaw, pitch = ([abs(r[k]) for r in ok] for k in ('camera_yaw_error', 'camera_pitch_error'))
        turned = [r['image'] for r in mine if r.get('turned')]
        after = f'{st.mean(r["lpips_after_turn"] for r in mine):.4f}' if config != reference else '-'
        print(f'{config:14s} {len(turned):6d} {after:>24s} {st.median(yaw):14.1f} / {max(yaw):5.1f} '
              f'{st.median(pitch):4.1f} / {max(pitch):4.1f} {len(ok):6d}  {" ".join(turned)}', flush=True)
    kept = [r for r in H.read_csv(OUT) if r['config'] not in args.only] if args.only else []
    if os.path.exists(OUT):
        os.remove(OUT)
    H.append_csv(OUT, kept + rows)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
