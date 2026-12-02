# Director V0.9.108: GitHub copy

The full Director (the ComfyUI node in `ComfyUI-DirectorStudio/`, plus the Vast installer and template), with the test
photos and videos left out on purpose: they show real people, and photos of people stay off GitHub. What's new in each
version is in `CHANGELOG.md`.

Left out (and kept out by `.gitignore`):
- `ComfyUI-DirectorStudio/originals/` (the test cast's photos)
- `ComfyUI-DirectorStudio/media/`, `reference/media/`, `reference/studio_media/`, `reference/live_vast_truth/` (test takes)

What that means:
- The Director itself is complete: it runs the same as the release.
- Tests that use those fixtures fail with a missing file; the rest run as usual.
- `package_manifest.json` was rebuilt for this copy, so `python3 verify_package.py` passes here; it is not the release's
  manifest (use the release zips to install on Vast).

Keep the repository PRIVATE. No keys are in it; never add any (they live in Vast's environment variables only).
