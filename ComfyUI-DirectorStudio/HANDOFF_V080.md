# Handoff addendum: Director Studio V0.8 (2026-10-19, evening)

Read after `COMPLETE_DIRECTOR_HANDOFF.md` (2026-10-19). Everything there still holds; this records what was added.

## Delivered today, in order
1. **Shot 3 workflow JSON** (`reference/Director_H3_Hallway_Shot03_Continuation_CANDIDATE.json`). Built by the project's own V0.7.35 builder; prompt, seed 124287278408104 and prefix equal the live Vast `plan_shot03_v0735.json`. Not yet run on Vast.
2. **V0.7.39**: natural-language CLI Director for the hallway project (`director_v0739.py`). Take reject/retake lifecycle, N-shot edit overlay, backup of all ledgers, optional `--generate`.
3. **Root cause of the V0.7.38 failure:** the real Duo01/Shot02 MP4s embed the exact `/prompt` JSON the live server ran. `comfy_graph_v0739.to_api_prompt` reproduces both exactly, including `ref_images.ref_image_0` and the VHS `crf/pix_fmt/save_metadata/trim_to_audio` inputs that V0.7.38 wrongly rejected.
4. **Director Studio V0.8** (this package = ComfyUI custom node `ComfyUI-DirectorStudio`, UI at `/director`):
   - **Any scene:** people (name, pronoun, nicknames, look) and places, with references from photos OR videos. A person video yields face, alternate face, upper-body and full-body stills plus a 5-second 24fps clip.
   - **Clean-Chain gate:** attestation is required. It refuses files with ComfyUI metadata (PNG text chunks or MP4 tags), files in ComfyUI/output, and anything matching a take or render hash.
   - **Simple prompts:** "The woman walks towards the camera" resolves the cast, then picks at most 6 refs (location first), composes the prompt and builds the graph from the proven template. The V0.6.6 capture node is dropped; `widgets_values_named` is stripped.
   - **Intake:** scans ComfyUI/output for the plan's prefix. It ingests only if the embedded prompt and seed equal the plan and the reference images equal the plan's.
   - **Measured analysis** (`studio_media_v080.py`, no VLM): hidden-cut detection (finds the real TEST F101, no false cuts on Duo01/Shot02/F36), faces via MIT RFB-640 ONNX, motion, per-frame audio RMS, last-22-frame end state.
   - **Auto-edit on every take:** clean segment only; entry at a pause and after the settling start, with histogram match and pacing. The outgoing tail is never trimmed for quiet. Jump-cut warnings. Kept take beats newest; rejected takes are never used; human trims win. Undo for plans, reviews, trims, exclusions, order and settings.

## Evidence
- 34 Studio unit tests, 62 V0.7.39 tests, 88 + 242 inherited tests: all pass.
- **Browser end-to-end** (Playwright Chromium, aiohttp 3.11.18 from source, custom node loaded the way ComfyUI loads it, fake `/prompt` writing real clips with embedded metadata):
  - Project, people, place, and video upload with attestation refusal.
  - Plain-sentence shot and button-built shot, three generations, auto-cut timeline.
  - Keep, render (12.375 s movie), nudge F30→F36 and Undo back to F30.
  - Zero JavaScript errors.

## Not verified (do these first on Vast)
- Custom node loads in the real ComfyUI (`[DirectorStudio] ready at /director`) and the page opens through the Vast link.
- Generate queues a real H3 job from `/director`, and the take appears after it finishes (VHS must embed `prompt`; it did on Duo01/Shot02).
- Upload size: ComfyUI's own `--max-upload-size` default (100 MB) may limit phone videos. Studio streams up to 2 GB if ComfyUI allows it.
- `ref_videos` direct video conditioning stays off (never run on this instance). Clips are saved for later verification against live `/object_info`.

## Next ideas
- Optional Qwen observer hints (V0.7.4) shown per take as UNVERIFIED.
- Learn cut preferences from the user's nudges and undos.
- Import the hallway V0.7.35/39 project into a Studio project.
- Storyboard view and drag-to-reorder.
