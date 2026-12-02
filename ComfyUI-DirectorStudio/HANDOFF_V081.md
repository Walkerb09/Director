# Handoff addendum: Director Studio V0.8.1 (2026-10-19, night)

Read after `COMPLETE_DIRECTOR_HANDOFF.md` and `HANDOFF_V080.md`. Everything there still holds.

## User requests in this round (all implemented)
1. Works with other references and from scratch, with consistent backgrounds and clean references every time.
2. More emotions.
3. Make sure everything works.
4. Learn from every shot; optical-flow-based cutting.
5. Max 9 ref images (MiniMax R2V), multiple ref videos, max 2 people per shot, eventual LoRA support.
6. Qwen implementations and their jobs must work.

## What changed
- **Media intake** (`studio_media_v080.py`):
  - **Images:** EXIF rotation, alpha flattened to neutral grey, greyscale, and HEIC through an ffmpeg fallback. Images under 96 px are refused; below 256 px they get a warning.
  - **Video:** frames are sampled by ffmpeg (auto-rotated, downscaled to at most 1600 px, so 4K/60fps and HEVC/VP9 are fast).
  - **Quality gate** with plain reasons. Blur is only judged on faces of 64 px or more, since the user's real 26 px grandpa face crop worked live.
- **Clean refs.** U²-Net-P (Apache-2.0, `models/u2netp.onnx`) cuts the person onto neutral grey. Upper and full stills are stored raw and clean, each with a background signature.
  - **Per shot**, raw is used when the person was filmed in the shot's place (signature distance < 0.50; measured 0.29 same hallway, 0.86–0.91 elsewhere), otherwise clean. Setting `clean_refs` = auto / always / never.
  - **The prompt** states that the grey isn't part of the scene.
- **Places.** Up to 3 empty-room plates (no faces first, diverse angles), plus a 5 s clip from location videos.
  - **The same plate is reused** for consecutive shots in a place; "another angle" switches to a different one; a second angle is added when there's room.
  - **Takes are checked** for BACKGROUND_DRIFT (> 0.55; same place 0.26–0.40) and PEOPLE_COUNT (measured faces vs the cast).
- **38 emotions**, matched by first position in the sentence, with false-positive guards ("walks down", "scarf", "hopefully", "I love this take", "focused"). UI: 12 chips plus *More emotions*.
- **Limits:**
  - **9 image refs** max (7–9 not yet run on the user's instance).
  - **3 reference videos**: core `LoadVideo` → `GetVideoComponents` → `ref_videos.ref_video_k`; `ref_video_audios` only if `voice_refs` is on. Video provenance is traced to declared original clips in the validator and at intake.
  - **2 people per shot** max; more gets a question.
- **LoRAs.** `settings.loras` (max 4): name, strength, scope (all or one person), trigger words. The chain is UNETLoader → LoraLoaderModelOnly* → scheduler/guider. Generate checks the live LoRA file list.
- **Generate reads the live `/object_info`.** Without video nodes it builds a stills-only take automatically (plan mode `fallback`) and tells the user.
- **Optical flow** (Farneback 144x252) per take: global (camera) motion, local motion, direction, zoom. On real footage the spike is exactly at the TEST F101 cut, and Duo01's camera is static.
- **Editor**: 7 normalised costs (speech, settle, match, pace, camera, flow continuity, energy).
  - **Learned taste:** perceptron-style updates from each human nudge of an AUTO cut (features stored in TRIM_SET), bounded to 0.3–3x the defaults. The pace target is a running mean.
  - **Undo-aware:** learning is derived by replay. It's persisted per project in `<projects_root>/_taste/` and used as a prior for other projects.
- **Lessons.** Rejected-take notes become "avoid", kept-take notes "keep", for shots sharing cast. LESSONS_CLEARED event; `learn` setting.
- **Colour match at render**: bounded mean/std per-channel grade toward the first clip (gain ±15%, offset ±20), with `format=rgb24` first (the takes are 10-bit). The verification applies the same grade.
- **Render audio check fix**: ±4-sample alignment search. Sub-sample segment starts made the strict check fail at 0.92 on correct audio.
- **Qwen**:
  - **The dispatcher bug:** V0.7.5 never unloaded H3, and V0.7.2.2 needs ≥ 22 GiB free.
  - **V0.7.5.1** (`qwen/director_idle_dispatcher_v0751.py`) does idle → POST /free → wait for `nvidia-smi` ≥ 22.5 GiB → recheck → run. Not enough memory = DEFERRED. The URL comes from `DIRECTOR_COMFY_URL`.
  - **The bridge** (`studio_qwen_v081.py`) writes a V0.6.6-identical job for every Studio take (same job-id formula), plus a cast profile per project. It starts one dispatcher pass on "Observe now" or automatically (`qwen` = manual / auto / off), and maps V0.7.4 results to unverified hints.
- **Health** (`/director/api/health`): H3, VHS, LoadImage, the four model files, video and LoRA nodes (optional), the Qwen chain (optional), nvidia-smi, writable folders, and the Director models.
- **From scratch:** `fresh_instance/Director_FreshVast_ComfyUI_FullBootstrap_2026-10-18.zip` installs H3, VHS, the Qwen chain and its venv, and models only if missing.

## Round 2 (user: "focus on the recovery gap", "remember the previous clips", "Clean Chain only, no last frame references EVER")
- **Recovery** (`studio_v080.py` `sync`, every scan, every take):
  - Takes are only read once ComfyUI has stopped writing them (no change for 4 s, `DIRECTOR_SETTLE_SECONDS`). A half-written file is never captured or refused.
  - A failed measurement is recorded (TAKE_ANALYSIS_FAILED) and retried on every scan; it's announced once.
  - An unreviewed take whose file was finished after it was first seen is re-bound (TAKE_RECAPTURED) only if the final file still carries exactly this plan's embedded prompt, seed and references. Reviewed takes are never re-bound.
  - Missing or changed take files are left out of the movie and announced once; if the verified file comes back, it's put back (TAKE_FILE_RESTORED).
  - Lost or corrupt measurement files are rebuilt (also inside the editor).
  - Failed Qwen job queueing is retried.
  - A deleted plan workflow is rebuilt byte-identically from the ledger.
  - Submitted-but-not-arrived generations are listed (`waiting_for`) and still picked up after a restart.
  - Shots added after a reorder are no longer dropped from the movie.
  - The importer builds aside and renames when complete, so a crash never leaves half a project.
- **Story memory**: `Studio.story()` covers every earlier shot in the film, in movie order.
  - Each entry holds your direction, your note, the kept take and the measured end state. History-only shots are included.
  - It goes into every new prompt as TEXT ("Story so far…"), bounded to about 900 characters with the most recent kept. Retakes use the story before that shot.
  - It is stored in the ledger, so it survives restarts. UI panel: *📖 Story so far*.
- **Clean-Chain pixel guard** (`studio_cleanchain_v081.py`): every upload is compared against every take in ComfyUI/output and this project's renders.
  - Methods: whole-frame correlation on all frames (and mirrored), ORB+homography crop matching with neighbour refinement, and multi-scale template matching on the last 12 frames.
  - Refused at ≥ 0.955: a last frame as PNG, a half-size JPEG, an upper-body crop, a mirrored frame, and a generated take re-encoded as a phone video.
  - Accepted with three real takes present: the real originals, max 0.933 (presenter face vs TEST take).
  - Fingerprints are cached in `<projects_root>/_fingerprints`.
  - Words: "use the last frame…", "start from the final frame", "screenshot of the previous clip" are refused and shown as *Not done*. "cut at the last frame" (an edit) is not refused.
- **Hallway importer** (`studio_import_v081.py`, UI button *Import hallway project*, `GET/POST /director/api/import_hallway`, source `DIRECTOR_HALLWAY_PROJECT` or `/workspace/DirectorProjects/hallway_interview_v1`).
  - It's read-only on the source; every ledger is re-verified.
  - It brings over Presenter, Grandpa and Hallway with the hash-checked originals (plus clean cut-outs), Shot 1/2 and later takes, and the active cut as your trims (F36 → 212 frames). The F36/F42 history goes in the IMPORTED record.
  - Lenient: footage that's missing or changed becomes text-only story memory (MEMORY_SHOT), so new shots still continue from it.
- **Tests:** `tests_v080/test_studio_v081b.py` (20).

## Evidence
- **New tests:** 34 in `test_studio_v081`, 34 in `test_studio_v080`, and 46 for the dispatcher (38 original V0.7.5 plus 8 GPU hand-over).
- **Inherited:** the V0.7.39 suites (62 + 88 + 242). The original Qwen-chain suites (252) pass in the archive.
- **Qwen compatibility:** a Studio take is listed as a CANDIDATE by the real V0.7.5.1 dispatcher, and the real V0.7.2.2 `validate_profile` / `validate_job` accept it.
- **Browser end-to-end:** health banner, More emotions, chips reset, LoRA editor, Qwen badges, learning panel, nudge/undo, render.

## Not verified (first things to try on Vast)
- `/director` loads through the Vast link.
- **Generation:** a real generation with 5–6 image refs, then 7–9, then with reference clips.
- **Qwen memory hand-over:** a real "Observe now" after a generation. Watch the dispatcher log for V0751_DEFER_GPU, and check `nvidia-smi` frees up after the `/free` call.
- **LoRA with H3:** compatibility unknown.

## V0.8.2 (same night)
User: numbered reference mapping, "work with any video and references I upload", change the background with a reference image or use the background in the characters' own images, "and obviously change the characters".
- `ref_numbering` setting (default on): references are grouped per person in a fixed order, and the prompt maps "images 2-5 = Ava (...)" and "video 1 = Ava". `Studio.ref_map()`. The LoadImage slot order is verified to equal `plan['refs']`.
- Background modes in `plan(..., background=None|'people'|loc_id)` and `plan['background']`:
  - In words: "keep the background from her video" / "background from his photo"; naming a place switches back.
  - 'people' mode: that person's RAW full/upper image is image 1 and the scene anchor. Other people are raw if their background matches it (< 0.50), else clean. There's no drift check in this mode (its threshold isn't calibrated).
- Character changes: CHARACTER_UPDATED / LOCATION_UPDATED, REF_REMOVED (refs stay in history, flagged `removed`), *_RETIRED / *_RESTORED, upload `replace=yes`. All are undoable.
  - Recasting words: replace X with Y, Y instead of X, swap X for Y, without X. Inherited actions, dialogue and subject are rewritten for the new cast, and the instruction itself is stripped from ACTION.
- Multi-person media: `who=left|middle|right` (`studio_media_v080.pick_person`): split the frame halfway between faces, then track by position continuity. Ambiguous frames are skipped. With no `who` and ≥20% multi-person frames → `SEVERAL_PEOPLE_CHOOSE_WHICH:n` (the UI asks). No ref clip is kept from a multi-person video.
- Qwen hints mention a microphone only when one is seen.
- Tests: `tests_v080/test_studio_v082.py` (16), including a from-scratch "Coffee Date" project with new names and places, 5 shots, an auto-edit and a render. It asserts no hallway/presenter/grandpa/microphone/interview text leaks into prompts.

## V0.9 (same night)
User: "Yes to all": backup/restore, identity check, several takes ranked, A/B tests, finishing (fades, J/L, editor export), storyboard.
- `studio_backup_v090.py`: zip with a manifest (sha256 per file) holding the sqlite snapshot (backup API), plans/analysis/uploads, every ref input file, optional takes, and taste.
  - Restore extracts to a staging dir, verifies hashes and the ledger tail, refuses conflicts and zip-slip, renames into place, then runs sync.
  - Routes: `GET /p/{slug}/backup[?takes=1]`, `POST /director/api/restore`.
- `studio_identity_v090.py`: YuNet + SFace (`models/`, licences included). Per-take median cosine per cast member over the clean range, a brute-force face↔person assignment, and screen order.
  - Measured thresholds: MATCH 0.30, MARGIN 0.05.
  - Warnings go into the take checks; SCREEN_SIDES compares with the previous story shot. `_recognise_side` auto-picks a known person in multi-person uploads. Setting: `identity_check`.
- `take_score()` + `rank_takes()`. The timeline uses the best-scored CAPTURED take when there are several (ACCEPTED always wins). `more_takes(shot, take, n)`; the generate route takes `count`.
- `ab_test(shot, setting)` covers ref_numbering / max_refs / video_refs / clean_refs, with the same seed and `plan(_settings=…, _seed=…, target_shot=…)`. Identical results are undone and refused. Events AB_TEST / AB_RESULT; `ab_summary()` tally. Reference grouping is now ALWAYS on; numbering changes only the text.
- `storyboard(lines)` (mode next, stops at a question); `unsent_plans()`; `story()` now includes planned-not-filmed shots. Routes `/storyboard`, `/generate_all`.
- Renderer (`director_v0739.render`): optional per-segment `a_in`/`a_out` (J/L) and `afade`. When they're used, video and audio are concatenated separately; the total audio length must equal the picture length, and the audio check judges the middle of each clip's own audio span. Old timelines render exactly as before (the F36 test still passes).
  - Studio: `audio_overlaps()` (6 frames, speech = level above 0.6×p75), settings `audio_fades`, `audio_overlap`.
- `studio_export_v090.py`: EDL (CMX3600, 24 fps NDF, record start 01:00:00:00), xmeml v4, FCPXML 1.9 + media/. Route `GET /p/{slug}/export`.
- Settings also gain `max_refs` (1–9).
- Tests: `tests_v080/test_studio_v090.py` (16).
- Background work (found via a 504 in the browser test: a click waited behind take measuring for the global lock, and the HTTP proxy timed out):
  - `sync(analyze=False)` in the web summary; a per-process analyzer thread runs `Studio.analyze_pending()` without the lock, with 30 s backoff per take.
  - Notes are delivered on the next summary. `run()` retries STATE_CHANGED_RETRY.
  - Render, backup and export are background jobs (`POST /p/{slug}/render`, `POST /p/{slug}/prepare/{backup|backup_with_takes|export}`, `GET /director/api/jobs/{id}`); the UI polls.
- Fresh Vast: `Director_FreshVast_FullInstall_V090.zip` (built from the 2026-10-18 bootstrap). It installs Studio V0.9 into custom_nodes (an older copy is moved to /workspace/DirectorBackups), detects port 18188/8188, has `--update-comfyui`, leaves OpenCV alone when it's already good, and runs in the background via install.sh. `check_ready.py` reads `/director/api/health`. install.sh path bug (relative $0 after cd) fixed after the user hit it.

## V0.9.1 (first real Vast session, 2026-10-20 night)
User reports and fixes:
- **Add not obvious:** choosing a file now uploads. Upload errors persist in the card in plain words. Names are required.
- **Undo → 500 everywhere:** undoing a SHOT_PLANNED whose take had arrived made the replay KeyError. Now:
  - the replay skips orphan takes (`st['orphans']`);
  - `undo()` refuses CANNOT_UNDO_SHOT_x_TAKE_y_IT_WAS_ALREADY_GENERATED;
  - undoing a submitted-not-arrived plan cancels it in ComfyUI (POST /queue delete, or /interrupt if running).
  - The user's instance was hot-patched by hand.
- **Photo "uploads nothing":** add_media skipped ref ids that existed as REMOVED, and `replace` removed the old refs before that. Fixed (unique ids, `replace` only when something new is made); hot-patched by hand.
- **Closing the page lost the plan card:** summary now has `open_plan`, `last_render` and running jobs; the browser keeps drafts per project.

New features:
- **Prompt format `official`** (default for new projects; tests pin `classic` via `extra_settings`). `compose_official()` follows MiniMax-H3 `docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md`:
  - six sections; `<Picture N>` = Nth image input, `<Video N>` = Nth video input;
  - dialogue with `(S#)` and `<d>[Language] …</d>`; voice descriptor plus speaking rate on first line; silent subjects stated;
  - `action_without_lines()` keeps lines only inside `<d>`; `dialogue_budget()` at 2.5 words/s.
  - Settings: `speech`, `dialogue_language`, `music`.
- **Extension:** `Studio.extend(source_sha256, text)`.
  - It creates a `tail_clip` ref (last 5 s, captions cleaned) and a SOURCE_ADDED shot (conformed last ≤16 s in `project/sources`, ACCEPTED, provenance USER_ORIGINAL_SOURCE; never Qwen-queued; included in backup and export).
  - The plan has `extend` (summary `[video continuation]`, `<Video 1>: fully_preserved`). Retakes of that shot keep `extend`.
  - Later shots never get tail clips (`choose_videos` only picks `ref_clip`). Only uploaded originals can be extended.
- **`set_main_source(cid, sha)`:** `choose_refs` / `choose_videos` prefer that source.
- **Captions:** `studio_text_v090.py` (PP-OCRv3 det, Apache-2.0).
  - Rules: off-person text is removed; text over a face is never touched; on-person text is removed only when its pixels stay screen-static (NCC > 0.85) while the body centroid moves > 5% W.
  - Frames with on-person text area above the 20th-percentile baseline are avoided for stills; clips get delogo or are skipped. Setting `ignore_text`.
- **Progress panel:** ComfyUI websocket (client_id `director-studio-v081`) plus `GET /p/{slug}/progress` (queue + history errors). The harness emulates /ws, /queue and /history.
- **Shot length:** `spec['duration']` → `length_cut()`; `gen_length` setting (124 proven; 72/96/148/172 experimental), validator and renderer accept per-take frames.
- **Tests:** `test_studio_v090.py` gains Durations, NoSpokenDirections, OfficialFormat, ExtendYourVideo, CaptionsIgnored.

## V0.9.2
- `studio_script_v091.py`: `parse()` ("Name (delivery): line", parenthesised/standalone stage directions; budget split via `split_line`) and `directions()` (alternating over_shoulder/close-up while the same speaker continues).
  - `Studio.plan_script(script, preview=False)`. The `/storyboard` route auto-detects scripts.
- `Studio.edit_prompt(shot, take, prompt)` → new take (mode `edited`, same refs/seed/length), validated, with FORBIDDEN_VISUAL_SIMPLE refused. Route `POST /p/{slug}/prompt`.
- `Studio.retry_plan(shot, take, same|fewer_refs|no_clips)` → route `POST /p/{slug}/retry`; buttons in the Generation panel on errors.
- `Studio.angles(shot, take)` → the current take plus wider and close_up/over_shoulder retakes; route `POST /p/{slug}/angles`.
- Tests: DialogueScript, EditPrompt, RetryAfterFailure, Angles in `test_studio_v090.py`.
