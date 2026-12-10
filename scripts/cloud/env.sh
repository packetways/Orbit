# (1-5, cloud) Paths and settings shared by setup.sh and run.sh on the rented server. Sourced, not run.
# Everything that must survive a pod stop lives under /workspace (the pod's volume disk); the container disk is
# wiped when the pod stops, so only throw-away caches go there.

export WORK=${WORK:-/workspace}
export REPO=$WORK/idol-compress
export VENV=$WORK/venv
export PY=$VENV/bin/python
export LOGS=$WORK/logs

export HF_HOME=$WORK/hf                       # Hub downloads (Idol 2.9 GB, FLUX.2 VAE) survive a stop
export UV_PYTHON_INSTALL_DIR=$WORK/uv-python  # the venv's Python itself, so the venv survives a stop too
export UV_CACHE_DIR=/root/.cache/uv           # container disk: only a download cache
export UV_LINK_MODE=copy                      # cache and venv are on different disks
export USE_HUB_KERNELS=NO                     # no compiled kernels fetched from the Hub (as on the Windows PC)
export PYTHONUNBUFFERED=1                     # log lines appear as they are printed

# The exact teacher measured on the Windows PC (its Hub cache, 2026-12-08). setup.sh stops if the Hub moved on.
IDOL_REPO=speridlabs/idol
IDOL_REVISION=2731c2291fc65a797c5cb627a5e5526fc1490902
FLUX2_REPO=black-forest-labs/FLUX.2-klein-4B
FLUX2_REVISION=e7b7dc27f91deacad38e78976d1f2b499d76a294

TORCH_PIN="torch==2.11.0+cu128 torchvision==0.26.0+cu128"   # same build as the Windows PC (requirements.txt)
