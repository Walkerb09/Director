# Director Studio V0.9.40: full install for a fresh Vast instance

One zip, one command. It installs everything the Director needs on a fresh Vast ComfyUI instance:

| What | Where | Size |
|---|---|---|
| **MiniMax H3 full BF16** diffusion model (not Turbo), BF16 text encoder, video VAE, audio VAE (official `Comfy-Org/MiniMax-H3`, each SHA-256 pinned) | `ComfyUI/models/...` | ~124 GB |
| **Qwen3-VL-8B-Instruct** observer model + its own Python env | `/workspace/.cache/huggingface`, `/workspace/h3-qwen-venv` | ~17.5 GB |
| **Director Studio V0.9.29** (the `/director` web app, with its face, cut-out and identity models) | `ComfyUI/custom_nodes/ComfyUI-DirectorStudio` | 53 MB |
| VideoHelperSuite, ComfyUI_Eclipse | `ComfyUI/custom_nodes/` | small |
| Qwen observer chain (V0.6.5 → V0.7.5) and the saved-shot queue | `/workspace/Director*` | small |
| Your six original hallway reference images (SHA-256 pinned) + the clean H3 workflow template | `ComfyUI/input`, `/workspace/DirectorWorkflows` | small |

The model weights are **downloaded on the instance** from Hugging Face; they are far too big to ship in a zip.

## Before you start
- A Vast template with **ComfyUI at `/workspace/ComfyUI`** and its Python at `/venv/main/bin/python` (the standard Vast ComfyUI template), plus ffmpeg and git.
- **At least 160 GB free disk** on `/workspace`.
- A big GPU: full BF16 H3 ran on about 96 GB VRAM before.

## Install
Upload this zip to `/workspace`, then in the Vast terminal (or Jupyter terminal):

    cd /workspace && unzip -o Director_FreshVast_FullInstall_V09114.zip -d DirectorFullInstall && bash DirectorFullInstall/install.sh

- It asks for your **HuggingFace token** first (hidden while you paste; Enter alone skips it) and saves it in
  `/workspace/.cache/huggingface/token` (only you can read it) so the background downloads use it. The log says
  `HF_TOKEN found` or `NOT SET`. Use a **bash** terminal for this; `export HF_TOKEN=...` before the command also works.
- It runs **in the background**, so it's safe if your terminal disconnects. Watch it with `tail -f /workspace/director_install.log`.
- When it prints `FULL INSTALL COMPLETED`, **restart ComfyUI** (only when it's idle).
- Then check everything:

      /venv/main/bin/python /workspace/DirectorFullInstall/check_ready.py

- Open your usual ComfyUI link with **/director** at the end.

## If something stops
- **Just run `bash install.sh` again.** Finished, hash-checked models are kept and interrupted downloads resume. Nothing that differs is overwritten: an older Director Studio is moved to `/workspace/DirectorBackups/`.
- **The bigger Qwen (32B Abliterated) for the rewriter, the 🎬 film planner and the take check:** `bash install.sh --qwen32b`
  also downloads huihui-ai's Qwen3-VL-32B-Instruct Abliterated (~66 GB; use a disk of about 300 GB), then pick it in the Director: Settings > Qwen model > 32B. It can also be downloaded
  later from that same setting.
- **The newest Qwen (Qwen3.6-27B Abliterated, V0.9.55) for the rewriter, the 🎬 film planner and the take check:** `bash install.sh --qwen36`
  (~56 GB plus its own Python environment, since it needs transformers 5). Then Settings > Qwen model > Qwen3.6 27B. It thinks first itself for
  the 🧠 film writer, so it needs no Thinking download. It can also be set up later with ⬇ Download in that setting.
- **🧠 The Thinking film writer:** add `--think` to also download huihui-ai's Qwen3-VL-32B-Thinking Abliterated (~66 GB), e.g.
  `bash install.sh --qwen32b --think` (about 330 GB of disk). Then Settings > 🎬 Film writer. It can also be downloaded later from that setting.
- **One-click installs from your own Vast template:** see `vast_template/VAST_TEMPLATE_SETUP.md`.
- **🎭 Movement from your video (pose control):** add `--pose` (about 15 GB to download, ~23 GB on disk: SDPose, RT-DETR
  and a MiniMax H3 Fun ControlNet Union 2.0 BUILT for the full BF16 H3: Comfy-Org's file with the full AdaLN layers
  from Alibaba's original, because Comfy-Org's pruned file only fits the pruned base models), e.g.
  `bash install.sh --qwen32b --pose`. It can also be downloaded later from the 🎭 Movement
  panel in the Director. Restart ComfyUI afterwards.
- **ComfyUI too old for H3** ("no MiniMaxH3ReferenceToVideo"): run `bash install.sh --update-comfyui`. It updates ComfyUI with `git pull --ff-only` + requirements, and only if ComfyUI has no local code changes. Nothing is downloaded before this check passes.
- **Not enough disk:** it stops before downloading, showing what it needs.
- **OpenCV:** the Studio uses the OpenCV that ComfyUI already has. It only installs one if there's none, or upgrades the existing one if it's too old for the face models.

## What it never does
It never starts H3 or Qwen, never restarts ComfyUI, and never approves anything. It uses no Turbo or FP8 models and never uses generated frames as references.

## Tested vs not tested
- **Tested here:** a dry run on a simulated fresh instance, skipping only the model downloads and pip, which are blocked in this sandbox. Payload hashes verified, nodes cloned, the Qwen chain and saved-shot queue installed, the inherited 242 tests passed, Director Studio installed and integrity-checked. A second run changed nothing, and `check_ready.py` read the Studio health page from a running server.
- **Not tested until your instance:** the Hugging Face downloads themselves (same code and pinned hashes as the earlier bootstrap), pip on Vast, and loading H3 on the GPU.

## ComfyUI memory settings (added automatically)
Full BF16 H3 is about 118 GB of weights. The installer adds `--disable-dynamic-vram --disable-pinned-memory` to Vast's
ComfyUI launch line (`/opt/supervisor-scripts/comfyui.sh`, original kept as `comfyui.sh.before_director`), so ComfyUI
doesn't hold both models in system RAM at once and get killed mid-take. It takes effect when ComfyUI restarts.

It also caps ComfyUI's CPU threads at the cores your rental really gets. Vast shows every core of the host (e.g. 384) while a
rental gets a share (e.g. 46); with a thread per visible core, every CPU step crawled (references took minutes, the finish
after sampling took 15-30 minutes with the GPU idle). Check your share any time:
`cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us /sys/fs/cgroup/cpu/cpu.cfs_period_us` (first ÷ second = cores).

## Later updates: no reinstall
Once V0.9.29 is installed, newer Director versions install from inside the Director: **⬆ Update** in the top bar →
choose the new `ComfyUI-DirectorStudio_v0xx.zip` → **Check** → **Install update** → **Restart ComfyUI**. Your projects are
backed up first, and the previous version is kept in `/workspace/DirectorBackups` (one click to go back).
