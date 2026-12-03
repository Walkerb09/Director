# Director on Vast with one click: your own template

After this one-time setup, a new instance installs the whole Director by itself on first boot:
rent from your template → wait → restart ComfyUI → open `/director`.

## One-time setup (about 15 minutes, plus one upload)

**1. Put the install bundle in a PRIVATE Hugging Face repo.** On a running Vast instance that has the installer unpacked
(and your token saved, from any earlier install), upload the bundle:

    /venv/main/bin/python /workspace/DirectorFullInstall/vast_template/upload_to_hf.py YOURNAME/director-private /workspace/Director_FreshVast_FullInstall_V09114.zip

- It creates `YOURNAME/director-private` as **private** if it doesn't exist, and refuses to upload if that repo is public
  (the bundle holds your reference images).
- Your token needs **write** access for this step (huggingface.co > Settings > Access Tokens). Instances only need read, unless you use ☁ Cloud backup (it uploads, so it needs write).
- It also writes `latest.json` (the file name and SHA-256), which is how new instances know which bundle to install.

**2. Put the provisioning script somewhere public.** `director_provision.sh` holds nothing private (no token, no repo name).
Easiest: gist.github.com → paste the file → name it `director_provision.sh` → **Create secret gist** → click **Raw** and
copy that URL. (A "secret" gist is unlisted but readable by link, which is what Vast needs.)

**3. Add your token to Vast once.** cloud.vast.ai → **Account** → **Environment Variables**: add `HF_TOKEN` with your
token. Vast puts account variables into every instance you start, so the token never goes in the template or the script.
Optional (V0.9.93): add `BRAVE_API_KEY` (Brave Search) or `TAVILY_API_KEY` (Tavily) the same way to turn on 🔎 Research
staging on the web in 🎬 Make a film. Only generic craft searches go out (never your brief, names or photos), and the key
is sent only to its own search host.

**4. Make the template.** Vast → **Templates** → find the **ComfyUI** template you normally use → **Edit** (this saves a
copy as your own) and, under **Environment Variables**, add:

| Name | Value |
|---|---|
| `PROVISIONING_SCRIPT` | the gist's Raw URL from step 2 |
| `DIRECTOR_HF_REPO` | `YOURNAME/director-private` |
| `DIRECTOR_BACKUP_REPO` | optional: `YOURNAME/director-backups` turns ☁ Cloud backup on by itself, and a fresh instance restores your projects from it about 1.5 minutes after ComfyUI starts (V0.9.66). Your `HF_TOKEN` then needs **write** access |
| `DIRECTOR_INSTALL_FLAGS` | `--qwen36` (Qwen3.6 27B; it also thinks for the film writer). Add `--pose` for 🎭 Movement; `--qwen32b --think` only if you want the older 32Bs |

Set the **disk to at least 300 GB** (H3 ~124 GB + Qwen 8B ~17 GB + Qwen3.6 27B ~56 GB + room for takes; 420 GB if you also add the 32Bs), name it e.g.
"Director H3", and save.

## A second template: the 24 GB demo (V0.9.70)

For showing the Director on an ordinary 24 GB GPU (RTX 4090, 3090, A5000, L4...): Comfy-Org's own smaller H3 files, which
stock ComfyUI loads (no extra custom nodes), and Qwen 8B. It is a demo: the smaller files lose some detail and identity
against your full BF16 set, so keep making your films on the full template.

| | full template | 24 GB demo template |
|---|---|---|
| H3 | ref2va BF16, 66 GB | ref2va **pruned w6a8**, 16 GB |
| H3 text encoder | BF16, 51.5 GB | **nvfp4_awq**, 15.7 GB (no Blackwell needed) |
| Video VAE | fp16, 5.2 GB | **int8_convrot**, 2.8 GB |
| Qwen | 8B + 27B | 8B only |
| Disk | 300 GB | **120 GB** |

1. In Vast > Templates, open your Director template and use **Copy** (or make a new one the same way). Name it e.g.
   "Director 24GB demo".
2. In its environment variables add `DIRECTOR_PROFILE` = `lite24`. Keep `DIRECTOR_HF_REPO`, `HF_TOKEN` and
   `PROVISIONING_SCRIPT` as they are (the same bundle installs either set). Take out `PROVISIONING_COMFYUI_WORKFLOWS` if
   it is there (a 7 GB model the Director never uses).
3. Disk: **120 GB**. Save.
4. Search for 24 GB GPUs; the system RAM matters too: **64 GB or more** (ComfyUI parks the text encoder and parts of H3
   in RAM while the other runs). Check the 🩺 machine card in the first minute, as always.

The Director shows "🧪 24 GB demo" at the top when it runs this set, and 💾 Project > 🩺 This machine names the model set.
Installing by hand instead: `bash install.sh --lite24`.

## Every time

1. Rent an RTX PRO 6000 (96 GB) from **your** template.
2. Watch it: `tail -f /workspace/director_provision.log` then `tail -f /workspace/director_install.log`.
   The first boot downloads ~260 GB, so it takes a while (depends on the host's connection).
3. When it says `FULL INSTALL COMPLETED`: restart ComfyUI, then
   `/venv/main/bin/python /workspace/DirectorFullInstall/check_ready.py`
4. Open your ComfyUI link with `/director` at the end. In Settings, choose Qwen model Qwen3.6 27B and your Film writer.

## New Director versions

Upload the new installer zip with step 1 again. Instances started after that get it. (On an instance that is already
running, use **⬆ Update** in the Director as usual.)

## If something stops

- `director_provision.log` ends with `DIRECTOR_PROVISION_STOPPED:` and the reason (no token, repo not readable, SHA
  mismatch, no ComfyUI). Fix it, then run it by hand: `bash /workspace/DirectorFullInstall/vast_template/director_provision.sh`
  (that needs `DIRECTOR_HF_REPO` and `HF_TOKEN` set in the terminal, or just run `bash /workspace/DirectorFullInstall/install.sh --qwen36`).
- The installer itself can always be run again: finished, hash-checked downloads are kept.
