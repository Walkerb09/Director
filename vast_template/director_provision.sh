#!/bin/bash
# Director Studio: Vast provisioning script (Vast runs it on the instance's first boot via PROVISIONING_SCRIPT).
# It holds nothing private: it fetches YOUR install bundle from YOUR private Hugging Face repo with YOUR token
# (both set in Vast, never in this file), checks its SHA-256, and starts the normal installer in the background.
# Needs (Vast account or template environment variables):
#   HF_TOKEN            your Hugging Face token (Vast: Account > Environment Variables)
#   DIRECTOR_HF_REPO    your private repo, e.g.  yourname/director-private
#   DIRECTOR_BACKUP_REPO     optional, e.g. yourname/director-backups: ☁ Cloud backup on, and this fresh instance restores your
#                            projects from it once ComfyUI runs (V0.9.66; HF_TOKEN then needs write access)
#   DIRECTOR_PROFILE         optional: lite24 = the 24 GB DEMO set (V0.9.70; pruned w6a8 H3, nvfp4 text encoder, Qwen 8B)
#   DIRECTOR_INSTALL_FLAGS   optional, default "--qwen36" (Qwen3.6 27B, which also thinks). Add --qwen38 for Qwen3.8 27B (V0.9.102), --pose for 🎭 Movement; --qwen32b --think for the older 32Bs
#   REFUSELESS_API_KEY       optional (V0.9.99): lets a project's 🎬 film writer run online on DeepSeek V4.1 (uncensored); account env var only
# It returns to Vast AT ONCE and does its work in the background (V0.9.68): Vast holds its own apps (ComfyUI, and on
# some images Jupyter / the Instance Portal) until provisioning ends, so a script that waits here locks you out.
# Log: /workspace/director_provision.log, then the installer's own /workspace/director_install.log
set -uo pipefail
# --- Ubuntu package servers: never let an outage there hold up the install (V0.9.98 / V0.24.5) ------------------
# archive.ubuntu.com / security.ubuntu.com sometimes fail (e.g. Cloudflare 521). Then: switch apt to the kernel.org
# mirror of the same packages; if that's down too, make apt give up fast so nothing waits on it.
apt_heal() {
  command -v apt-get >/dev/null || return 0
  local SUDO=""; [ "$(id -u)" = 0 ] || SUDO="sudo"
  printf 'Acquire::http::Timeout "20";\nAcquire::https::Timeout "20";\nAcquire::Retries "1";\n' \
    | $SUDO tee /etc/apt/apt.conf.d/99-studio-timeouts >/dev/null 2>&1 || true
  local CODENAME; CODENAME=$(. /etc/os-release 2>/dev/null; echo "${VERSION_CODENAME:-noble}")
  ok2() { curl -fsS -o /dev/null --max-time 15 "$1/dists/$CODENAME/InRelease" 2>/dev/null; }
  if ok2 http://archive.ubuntu.com/ubuntu; then echo "Ubuntu package server: OK"; return 0; fi
  local M=http://mirrors.edge.kernel.org/ubuntu
  if ok2 "$M"; then
    echo "Ubuntu package server is down; using the kernel.org mirror of the same packages ($M)"
    for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
      [ -f "$f" ] && grep -qE "(archive|security)\.ubuntu\.com" "$f" || continue
      $SUDO cp -n "$f" "$f.studio-orig" 2>/dev/null
      $SUDO sed -i -E "s#https?://(archive|security)\.ubuntu\.com/ubuntu/?#$M/#g" "$f"
    done
  else
    echo "Ubuntu package servers and the kernel.org mirror are both unreachable: skipping system packages (apt gives up fast)"
    printf 'Acquire::http::Timeout "5";\nAcquire::https::Timeout "5";\nAcquire::Retries "0";\n' \
      | $SUDO tee /etc/apt/apt.conf.d/99-studio-timeouts >/dev/null 2>&1 || true
  fi
}

director_provision_main() {
mkdir -p /workspace
LOG=/workspace/director_provision.log
exec >>"$LOG" 2>&1
echo "== Director provisioning started $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
fail() { echo "DIRECTOR_PROVISION_STOPPED: $*"; exit 1; }
[ -n "${DIRECTOR_HF_REPO:-}" ] || fail "DIRECTOR_HF_REPO is not set (add it to the template's environment variables)"
[ -n "${HF_TOKEN:-}" ] || fail "HF_TOKEN is not set (add it in Vast: Account > Environment Variables)"
FLAGS="${DIRECTOR_INSTALL_FLAGS:---qwen36}"
apt_heal || true
  if [ "${DIRECTOR_PROFILE:-}" = "lite24" ]; then    # V0.9.70 the 24 GB demo template: the demo set, Qwen 8B only
    FLAGS="$(echo " $FLAGS " | sed -E 's/ --(qwen36|qwen38|qwen32b|think|lite24) / /g') --lite24"
    FLAGS="$(echo $FLAGS)"
  fi
PY=/venv/main/bin/python
# The ComfyUI template may still be setting up /workspace/ComfyUI on first boot: wait for it (up to 30 minutes).
for _ in $(seq 1 180); do [ -f /workspace/ComfyUI/main.py ] && [ -x "$PY" ] && break; sleep 10; done
[ -f /workspace/ComfyUI/main.py ] || fail "no /workspace/ComfyUI/main.py after 30 minutes (use Vast's ComfyUI template as the base)"
[ -x "$PY" ] || fail "no ComfyUI Python at $PY"
"$PY" -c "import huggingface_hub" 2>/dev/null || "$PY" -m pip install -q huggingface_hub || fail "could not install huggingface_hub"
DL=/workspace/DirectorProvision; mkdir -p "$DL"
ZIP=$(HF_HOME=/workspace/.cache/huggingface DL="$DL" "$PY" - <<'PY'
import hashlib, json, os, sys
from huggingface_hub import hf_hub_download
repo, dl = os.environ['DIRECTOR_HF_REPO'], os.environ['DL']
try:
    meta = json.load(open(hf_hub_download(repo, 'latest.json', local_dir=dl)))
    name, want = meta['file'], meta['sha256'].lower()
    if '/' in name or not name.startswith('Director_FreshVast_FullInstall_') or not name.endswith('.zip'):
        raise ValueError('latest.json names an unexpected file: ' + repr(name))
    path = hf_hub_download(repo, name, local_dir=dl)
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''): h.update(block)
    if h.hexdigest() != want: raise ValueError('SHA-256 mismatch for ' + name)
except Exception as e:
    print('DOWNLOAD_FAILED', type(e).__name__, str(e)[:300], file=sys.stderr); sys.exit(1)
print(path)
PY
) || fail "could not fetch the bundle from $DIRECTOR_HF_REPO (is the token allowed to read it?)"
echo "Bundle verified: $(basename "$ZIP")"
T=/workspace/DirectorFullInstall
"$PY" -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$ZIP" "$T" || fail "could not unpack the bundle"
if [ -n "${DIRECTOR_BACKUP_REPO:-}" ] && [ ! -f /workspace/DirectorStudio/_cloud.json ]; then
  # ☁ written here too, in case ComfyUI isn't started with the template's variables
  mkdir -p /workspace/DirectorStudio
  REPO="$DIRECTOR_BACKUP_REPO" "$PY" -c 'import json,os,re; r=os.environ["REPO"].strip(); assert re.fullmatch(r"[A-Za-z0-9][\w.\-]{0,95}/[A-Za-z0-9][\w.\-]{0,95}", r); json.dump({"enabled": True, "repo": r, "auto_restore": True}, open("/workspace/DirectorStudio/_cloud.json", "w"))' \
    && echo "Cloud backup set to $DIRECTOR_BACKUP_REPO (projects come back once ComfyUI runs)" || echo "DIRECTOR_BACKUP_REPO looks wrong: cloud backup not set"
fi
echo "Starting the installer: install.sh $FLAGS"
# shellcheck disable=SC2086
bash "$T/install.sh" $FLAGS </dev/null || fail "install.sh did not start"
echo "== Provisioning handed over to the installer. Watch: tail -f /workspace/director_install.log"
echo "   When it says FULL INSTALL COMPLETED: restart ComfyUI, then open your ComfyUI link with /director at the end."
}
# 🩺 V0.9.73 GPU check BEFORE anything downloads (about 20 s, in the foreground so Vast's own log shows it too).
# A held-back GPU (clock far below its max under load), a card that claims full power while staying cool, or no working
# CUDA = a bad host: provisioning stops before the big downloads. Force it on anyway: DIRECTOR_SKIP_GPU_CHECK=1.
# V0.9.101b: the clock is read only WHILE the test load really runs. Before, a slow first start of PyTorch on a fresh
# machine (over ~10 s, common on first boot) or PyTorch not installed yet meant an IDLE GPU was read, and a healthy
# machine was called "held back" (about 8-15% of its clock). Now: no load running = not judged, never "bad host".
director_gpu_precheck() {
  if [ "${DIRECTOR_SKIP_GPU_CHECK:-}" = "1" ]; then echo "🩺 GPU check skipped (DIRECTOR_SKIP_GPU_CHECK=1)"; return 0; fi
  local PYC=/venv/main/bin/python
  for _ in $(seq 1 30); do [ -x "$PYC" ] && break; sleep 2; done
  [ -x "$PYC" ] || PYC=python3
  timeout 240 "$PYC" - <<'PY'
import re, statistics, subprocess, sys, threading, time
HELD_BACK, COOL_C = 0.50, 55
FIELDS = ['clocks.sm', 'clocks.max.sm', 'power.draw', 'power.limit', 'temperature.gpu', 'utilization.gpu', 'name']
def num(x):
    m = re.search(r'[-+]?\d+(\.\d+)?', str(x)); return float(m.group()) if m else None
def snap():
    fields = list(FIELDS)
    for _ in range(len(FIELDS)):
        try: r = subprocess.run(['nvidia-smi', '--query-gpu=' + ','.join(fields), '--format=csv,noheader,nounits', '-i', '0'], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired): return None
        if r.returncode == 0 and r.stdout.strip():
            d = dict(zip(fields, [v.strip() for v in r.stdout.strip().splitlines()[0].split(',')]))
            return {k: (d[k] if k == 'name' else num(d[k])) for k in d}
        m = re.search(r'"([a-z_.]+)" is not a valid field', r.stdout + r.stderr)
        drop = m.group(1) if m and m.group(1) in fields else next((f for f in ('power.limit', 'clocks.max.sm', 'utilization.gpu', 'temperature.gpu', 'power.draw') if f in fields), None)
        if not drop: return None
        fields.remove(drop)
    return None
res = {}
started = threading.Event()                       # set once the test load REALLY runs on the GPU
def load(seconds, stop):
    try: import torch
    except Exception as e: res['note'] = 'PyTorch not ready yet (' + type(e).__name__ + ')'; return
    try:
        if not torch.cuda.is_available(): res['bad'] = 'CUDA is not usable on this machine (PyTorch sees no GPU: driver / CUDA mismatch)'; return
        a = torch.randn(8192, 8192, device='cuda', dtype=torch.bfloat16); b = torch.randn_like(a)
        a @ b; torch.cuda.synchronize(); started.set()       # the first job (and cuBLAS) is up: from here the GPU is busy
        t_end = time.time() + seconds; n = 0; t0 = time.time()
        while time.time() < t_end and not stop.is_set():
            for _ in range(8): a @ b
            torch.cuda.synchronize(); n += 8
        res['tflops'] = round(n * 2 * 8192 ** 3 / max(time.time() - t0, 1e-6) / 1e12, 1)
    except Exception as e: res['bad'] = 'the GPU fails a basic CUDA job (' + type(e).__name__ + ': ' + str(e)[:100] + ')'
s0 = snap()
if s0 is None: print('🩺 GPU check: nvidia-smi not found, GPU not checked'); sys.exit(0)
stop = threading.Event(); th = threading.Thread(target=load, args=(10, stop), daemon=True); th.start()
t_wait = time.time()
while not started.is_set() and th.is_alive() and time.time() - t_wait < 150: started.wait(1.0)
if not started.is_set():                          # never under load: nothing to judge (slow first start, PyTorch missing)
    stop.set(); th.join(timeout=30)
    if res.get('bad'):
        print('=' * 78); print(f'BAD HOST: {res["bad"]}.'); print('Destroy this instance and rent another (nothing was downloaded).'); print('=' * 78); sys.exit(3)
    print('🩺 GPU check: the test load could not start' + (f' ({res["note"]})' if res.get('note') else ' in time') + ', so the GPU was not judged. Installing.')
    sys.exit(0)
time.sleep(1.0)
samples = []
for _ in range(7):
    s = snap()
    if s: samples.append(s)
    time.sleep(1.0)
stop.set(); th.join(timeout=60)
name = s0.get('name') or 'GPU'
if res.get('bad'):
    print('=' * 78); print(f'BAD HOST: {res["bad"]}.'); print('Destroy this instance and rent another (nothing was downloaded).'); print('=' * 78); sys.exit(3)
busy = [s for s in samples if (s.get('utilization.gpu') or 0) >= 80]
if not busy and any(s.get('utilization.gpu') is not None for s in samples):     # readable, but never busy: not judged
    print('🩺 GPU check: the GPU never got busy during the test, so it was not judged. Installing.'); sys.exit(0)
busy = busy or samples
med = lambda k: statistics.median([s[k] for s in busy if s.get(k) is not None]) if any(s.get(k) is not None for s in busy) else None
clk, mx, pw, lim, temp = med('clocks.sm'), s0.get('clocks.max.sm'), med('power.draw'), s0.get('power.limit'), med('temperature.gpu')
tf = f", {res['tflops']} TFLOPS bf16" if res.get('tflops') else ''
if clk and mx and clk < HELD_BACK * mx:
    why = ''
    if pw and lim and pw >= 0.95 * lim and temp is not None and temp < COOL_C:
        why = f' It reports {pw:.0f} W (its limit) yet stays at {temp:.0f} °C, so its power reading or power delivery is off.'
    elif temp is not None and temp >= 85: why = f' It is at {temp:.0f} °C: the host cools it badly.'
    print('=' * 78)
    print(f'BAD HOST: the {name} is held back: {clk:.0f} MHz under load of a possible {mx:.0f} MHz (about {100 * clk / mx:.0f}%){tf}.')
    print(f'Takes would run roughly {mx / max(clk, 1):.1f}x slower than they should.{why}')
    print('Destroy this instance, note the machine ID, report it to Vast, and rent another (nothing was downloaded).')
    print('To install here anyway: DIRECTOR_SKIP_GPU_CHECK=1 in the template, or run the provisioning script again with it.')
    print('=' * 78); sys.exit(3)
state = f'{clk:.0f} of {mx:.0f} MHz under load ({100 * clk / mx:.0f}%)' if clk and mx else 'clock not readable'
print(f'🩺 GPU check: {name} looks healthy: {state}{tf}' + (f', {temp:.0f} °C' if temp is not None else '') + (f'. ({res["note"]})' if res.get('note') else '.'))
PY
}
mkdir -p /workspace
director_gpu_precheck 2>&1 | tee -a /workspace/director_provision.log
if [ "${PIPESTATUS[0]}" = "3" ]; then echo "DIRECTOR_PROVISION_STOPPED: bad host (see above)" | tee -a /workspace/director_provision.log; exit 0; fi
if [ "${DIRECTOR_PROVISION_FOREGROUND:-}" = "1" ]; then director_provision_main; exit $?; fi
# Detach: a new session, so it keeps running after Vast's provisioning step ends and nothing waits on it.
setsid bash -c "$(declare -f apt_heal director_provision_main); director_provision_main" </dev/null >>/workspace/director_provision.log 2>&1 &
echo "Director provisioning continues in the background (PID $!). Watch it: tail -f /workspace/director_provision.log"
exit 0
