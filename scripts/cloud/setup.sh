#!/usr/bin/env bash
# (1-5, cloud) Install everything on a fresh RunPod pod (Ubuntu + RTX 5090) after the upload is unpacked in
# /workspace (docs/setup-cloud.md):
#
#   bash /workspace/idol-compress/scripts/cloud/setup.sh
#
# Steps: GPU and driver check -> Python 3.12 venv with the same torch build as the Windows PC -> project packages
# -> uploaded DINOv3 checked against its hash -> Idol and FLUX.2 VAE from the Hub, pinned to the revisions the
# Windows PC used -> a short import check. Safe to run again: finished steps are skipped. After a pod stop the
# container disk is wiped (uv, apt packages): run it again, the venv and the models on /workspace are kept.
set -euo pipefail
source "$(dirname "$(readlink -f "$0")")/env.sh"
cd "$REPO"
mkdir -p "$LOGS"
say() { echo; echo "== $*"; }

say "GPU"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
cuda=$(nvidia-smi | grep -o 'CUDA Version: [0-9.]*' | awk '{print $3}')
echo "driver supports CUDA $cuda"
if [ "$(printf '%s\n12.8\n' "$cuda" | sort -V | head -1)" != "12.8" ]; then
  echo "this driver is older than CUDA 12.8: the torch build for RTX 50xx cannot run. Deploy on another host" \
       "(deploy page: filter CUDA version 12.8 or newer)." >&2
  exit 1
fi

say "tools"
if ! command -v gcc >/dev/null; then  # Triton compiles a small launcher with it the first time torch.compile runs
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq build-essential
fi
if ! command -v uv >/dev/null; then
  python3 -m pip install -q uv 2>/dev/null || python3 -m pip install -q --break-system-packages uv
fi
gcc --version | head -1
uv --version

say "Python 3.12 venv in $VENV"
[ -x "$PY" ] || uv venv -q --python 3.12 "$VENV"
"$PY" --version
if ! "$PY" -c "import torch, sys; sys.exit(torch.__version__ != '2.11.0+cu128')" 2>/dev/null; then
  uv pip install -q --python "$PY" $TORCH_PIN --index-url https://download.pytorch.org/whl/cu128
fi
uv pip install -q --python "$PY" -r requirements.txt   # skips triton-windows on Linux; torch is already there

say "DINOv3 (uploaded from the Windows PC)"
"$PY" - <<'EOF'
import hashlib, json, os, sys
manifest = json.load(open('cloud_manifest.json', encoding='utf-8'))
for rel, expected in manifest['sha256'].items():
    h = hashlib.sha256()
    with open(rel, 'rb') as f:
        for block in iter(lambda: f.read(1 << 24), b''):
            h.update(block)
    ok = h.hexdigest() == expected
    print(f"  {rel}: {'ok' if ok else 'HASH MISMATCH (upload broken: upload again)'}")
    if not ok:
        sys.exit(1)
images = [n for n in os.listdir('.cache/distill/images') if n.endswith('.png')]
print(f"  training images: {len(images)} (packed {manifest['images']})")
if len(images) != manifest['images']:
    sys.exit('image count differs from the upload')
EOF

say "Hub models (pinned revisions)"
"$PY" - "$IDOL_REPO" "$IDOL_REVISION" "$FLUX2_REPO" "$FLUX2_REVISION" <<'EOF'
import os, sys
from huggingface_hub import snapshot_download
from idol.pipeline import WEIGHT_FILES
idol_repo, idol_rev, flux_repo, flux_rev = sys.argv[1:]
# revision 'main' (not the hash): the SDK and scripts/distill.py load by repo id, which resolves 'main' in the cache
for repo, rev, patterns in ((idol_repo, idol_rev, WEIGHT_FILES), (flux_repo, flux_rev, ['vae/*'])):
    path = snapshot_download(repo, allow_patterns=patterns)
    got = os.path.basename(path)
    print(f'  {repo}: {got[:12]}', 'ok' if got == rev else f'DIFFERS from the Windows PC ({rev[:12]})')
    if got != rev:
        sys.exit('the Hub has a newer version than the one measured on the Windows PC: stop and decide first')
EOF

say "import check (offline, as the runs will be)"
HF_HUB_OFFLINE=1 "$PY" - <<'EOF'
import torch
import idol, idol_compress
from idol_compress.distill import student
name, cap = torch.cuda.get_device_name(), torch.cuda.get_device_capability()
free, total = torch.cuda.mem_get_info()
print(f'  torch {torch.__version__}, {name}, sm_{cap[0]}{cap[1]}, {total / 2**30:.0f} GiB')
model, _ = student.load_denoiser('speridlabs/idol')
print(f'  DiT loads from the cache: {sum(p.numel() for p in model.parameters()) / 1e6:.1f}M parameters')
EOF

say "disk"
df -h "$WORK" | tail -1
echo
echo "setup done. Next: bash $REPO/scripts/cloud/run.sh check"
