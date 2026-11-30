#!/bin/bash
# On a Linux NVIDIA VM (measured: GCP g2-standard-8, 1x L4, image common-cu129-ubuntu-2204-nvidia-580), with this
# folder's files, the repository as code.tar.gz, the weights in models/<name>/<file> and the clips in clips/ under ~/g:
# two environments as on the Mac (docs/measurements/realtime-gpu-gcp-2026-11-30.md 1):
#   host:  the CLI and decode (opencv-python 4.14, numpy 2.4.6)
#   venv:  the model workers (rtmlib 0.0.16, opencv 5.1, numpy 2.2.6) with onnxruntime-gpu instead of onnxruntime
set -eux
G=$HOME/g; cd $G
mkdir -p code && tar -xzf code.tar.gz -C code
command -v uv || (curl -LsSf https://astral.sh/uv/0.9.5/install.sh | sh)
export PATH=$HOME/.local/bin:$PATH
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q libgl1 libglib2.0-0 > /dev/null   # non-headless OpenCV
uv python install 3.11
rm -rf venv host
uv venv -q --python 3.11 venv
uv pip install -q --python venv/bin/python "rtmlib==0.0.16" "numpy==2.2.6" "opencv-python==5.1.0.95" "opencv-contrib-python==5.1.0.95"
uv pip uninstall -q --python venv/bin/python onnxruntime || true
uv pip install -q --python venv/bin/python "onnxruntime-gpu[cuda,cudnn]==1.32.0"   # CUDA 13 + cuDNN 9 from PyPI
uv pip install -q --python venv/bin/python -e code --no-deps
uv venv -q --python 3.11 host
uv pip install -q --python host/bin/python "numpy==2.4.6" "opencv-python==4.14.0.94" "pillow==13.0.0" "websockets==15.0.1"
uv pip install -q --python host/bin/python -e code --no-deps
# the profile: every model on CUDA, workers in venv, the video input in host
sed "s#@G@#$G#g" testbed/profile-cuda.json.in > testbed/profile-cuda.json
python3 - <<'PY'
import json, os
G = os.path.expanduser('~/g'); p = f'{G}/testbed/profile-cuda.json'
d = json.load(open(p)); d['roles']['input.video']['python'] = f'{G}/host/bin/python'
json.dump(d, open(p, 'w'), indent=1, ensure_ascii=False)
PY
venv/bin/python -c "import onnxruntime as o; o.preload_dlls(); print(o.__version__, o.get_available_providers())"
