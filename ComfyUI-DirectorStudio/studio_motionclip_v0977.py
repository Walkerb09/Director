"""🎞 V0.9.77 a shot's own motion clip: a short stretch of one of YOUR videos sent to H3 as a motion reference (<Video N>).

The clip is prepared the same way as the cut-out stills: every frame's people are cut out (the same U^2-Net-P person mask)
and put on the plain grey backdrop (128, 128, 128) that every prompt already calls "not part of the scene", so the room,
the light and the clutter of your video never reach the take: only the movement does. Faces can be covered with the same
grey (a movement video of you acting out someone else's move must not lend them your face).

Plain image processing on your original video; nothing is generated (Clean Chain). 73 frames at 24 fps (about 3 s, H3's
own grid, like every reference clip), no sound (a motion reference has no voice to give).

The page asks for it inside the 🎭 movement field (studio_routes_v080.py may carry your edits, so its plan route is left
alone): the movement choice's source is spelled  clip[,cover|,keep][+pose]:<video id>
  clip:mot:ab12...        the clip itself, faces covered unless it is the moving person's own original video (auto)
  clip,keep:orig:...      the clip itself, faces kept
  clip,cover+pose:mot:... the clip AND the stick figures (🦴) from the same stretch
"""
import json, os, re, shutil, subprocess, tempfile
from pathlib import Path

import cv2
import numpy as np

import studio_media_v080 as media

FRAMES = media.REF_CLIP_FRAMES            # 73 = 17k+5, about 3 s
SECONDS = FRAMES / 24
MAX_SIDE = 1344
SMOOTH = 0.55                             # the mask follows the person, without flickering from frame to frame
FACE_HOLD = 8                             # a face not found for a few frames (turned away, blur) stays covered where it was
NOBODY = 0.015                            # less than this share of the frame is a person, on average: nobody to follow
KIND = 'motion_clip'
OWNER = '__motion'

class MotionClipError(ValueError):
    pass

SPEC = re.compile(r'^clip(?:,(cover|keep|auto))?(\+pose)?:(.+)$')

def parse(pose):
    """The movement choice from the page -> (clip spec or None, the pose choice left for the stick figures)."""
    if not isinstance(pose, dict): return None, pose
    m = SPEC.match(str(pose.get('source') or ''))
    if not m: return None, pose
    face, with_pose, src = m.group(1) or 'auto', bool(m.group(2)), m.group(3)
    clip = {'source': src, 'start': max(0.0, round(float(pose.get('start') or 0), 2)), 'face': face,
            **({'who': pose['who']} if pose.get('who') else {}),
            **({'person': str(pose['person'])[:40]} if pose.get('person') else {})}       # 🔁 V0.9.116 only this person moves
    return clip, ({**pose, 'source': src} if with_pose else 'none')

def key_of(source_sha, start, cover):
    return f"{source_sha[:12]}_{int(round(start * 100)):06d}_{'c' if cover else 'k'}"

def _frames(src, tmp, start):
    """The stretch at 24 fps, scaled so the longer side is at most 1344 (rotation applied by ffmpeg), as PNG frames."""
    vf = f"fps=24,scale='if(gt(iw,ih),min({MAX_SIDE},iw),-2)':'if(gt(iw,ih),-2,min({MAX_SIDE},ih))'"
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{start:.3f}', '-i', str(src), '-t', f'{SECONDS + 0.5:.3f}',
           '-vf', vf, '-frames:v', str(FRAMES), str(Path(tmp) / 'f%03d.png')]
    subprocess.run(cmd, check=True, timeout=300, capture_output=True)
    return sorted(Path(tmp).glob('f*.png'))

def _even(im):
    h, w = im.shape[:2]
    return im[:h - h % 2, :w - w % 2]

def cut_out(frames, cover_faces=True, mask_fn=None, faces_fn=None):
    """BGR frames -> the same frames with the people cut out on grey (and faces covered). -> (frames, info)."""
    mask_fn = mask_fn or media.person_mask; faces_fn = faces_fn or media.faces
    grey = np.array(media.NEUTRAL, np.float32)
    out = []; prev = None; held = []; share = []; covered = 0
    for im in frames:
        m = mask_fn(im)
        m = np.zeros(im.shape[:2], np.float32) if m is None else m.astype(np.float32)
        if prev is not None and prev.shape == m.shape: m = SMOOTH * m + (1 - SMOOTH) * prev
        prev = m
        share.append(float((m > 0.5).mean()))
        a = np.clip((m - 0.25) / 0.5, 0, 1)[..., None]                 # a clean edge, softly
        res = im.astype(np.float32) * a + grey * (1 - a)
        if cover_faces:
            fs = faces_fn(im) or []
            boxes = [f['box'] for f in fs if f.get('box')]
            if boxes: held = [(b, FACE_HOLD) for b in boxes]
            else: held = [(b, n - 1) for b, n in held if n > 1]
            if held: covered += 1
            for (x, y, w, h), _ in held:
                cx, cy = x + w / 2, y + h / 2
                face = np.zeros(im.shape[:2], np.uint8)
                cv2.ellipse(face, (int(cx), int(cy - 0.05 * h)), (int(w * 0.75), int(h * 0.95)), 0, 0, 360, 255, -1)
                f = cv2.GaussianBlur(face.astype(np.float32) / 255.0, (0, 0), max(2.0, w * 0.06))[..., None]
                res = res * (1 - f) + grey * f
        out.append(_even(np.clip(res, 0, 255).astype(np.uint8)))
    info = {'frames': len(out), 'person_share': round(float(np.mean(share)) if share else 0.0, 4),
            'faces_covered_frames': covered if cover_faces else 0}
    return out, info

def _write(frames, dest):
    h, w = frames[0].shape[:2]
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', '24', '-i', '-',
           '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-level', '4.1',
           '-movflags', '+faststart', '-map_metadata', '-1', str(dest)]           # plays in any browser, from the first byte
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for f in frames: p.stdin.write(f.tobytes())
        p.stdin.close(); err = p.stderr.read(); p.wait(timeout=300)
    finally:
        if p.poll() is None: p.kill()
        p.stderr.close()
    if p.returncode != 0: raise MotionClipError('MOTION_CLIP_ENCODE_FAILED: ' + err.decode(errors='replace')[-300:])

def make(src, dest, *, start=0.0, cover_faces=True, mask_fn=None, faces_fn=None):
    """Your video -> the grey cut-out motion clip at `dest` (made once; the .json beside it keeps what was done)."""
    dest = Path(dest); meta = dest.with_suffix('.json')
    if dest.is_file() and meta.is_file():
        try:
            info = json.loads(meta.read_text())
            if info.get('sha256') == media.sha256(dest): return info
        except Exception: pass
    try: dur = float(media.probe(src).get('duration') or 0)
    except Exception: dur = 0.0
    if dur and start >= dur - 0.5:
        raise MotionClipError(f'MOTION_CLIP_START_IS_PAST_THE_END_OF_THE_VIDEO: it starts at {start:g} s and the video is {dur:.1f} s long: '
                              f'pick a start before {max(0.0, dur - 1):.1f} s')
    with tempfile.TemporaryDirectory() as tmp:
        try: files = _frames(src, tmp, start)
        except subprocess.CalledProcessError as e: raise MotionClipError('MOTION_CLIP_UNREADABLE_VIDEO: ' + (e.stderr or b'').decode(errors='replace')[-200:])
        if len(files) < 24: raise MotionClipError('MOTION_CLIP_TOO_SHORT: at least 1 second of video from that point, please')
        ims = [cv2.imread(str(f), cv2.IMREAD_COLOR) for f in files]
        out, info = cut_out([i for i in ims if i is not None], cover_faces=cover_faces, mask_fn=mask_fn, faces_fn=faces_fn)
    if info['person_share'] < NOBODY: raise MotionClipError('MOTION_CLIP_NOBODY_TO_FOLLOW: no person was found in that part of the video')
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.stem + '_part.mp4')
    _write(out, part); os.replace(part, dest)
    info = {**info, 'seconds': round(len(out) / 24, 3), 'start': round(float(start), 2), 'faces_covered': bool(cover_faces),
            'short_by': max(0, FRAMES - len(out)), 'sha256': media.sha256(dest)}
    meta.write_text(json.dumps(info, indent=1))
    return info

# -- the prompt: the clip's own line, after the composer (studio_prompts_v094.py may carry your edits) ----------------
def line_official(n, who_subject, who_name, faces_covered, people=1):
    whom = f'{who_subject} ({who_name})' if who_subject else (who_name or 'the people in this shot')
    many = (people or 1) > 1
    return (f'<Video {n}> is the motion reference for {whom}: ' + ('real people' if many else 'a real person') +
            ' cut out on a plain grey backdrop that is not part of the scene'
            + ((', with the faces covered in grey' if many else ', with the face covered in grey') if faces_covered else '') +
            f'. Take only the body movement from it: the posture, gestures, direction and timing. Never the face, hair, body shape, '
            f'clothes, the grey backdrop or anything else about how that person looks; {"they look" if not who_name else who_name + " looks"} '
            'exactly as in the pictures.')

def line_classic(n, who_name, faces_covered, people=1):
    many = (people or 1) > 1
    return (f' Reference video {n} shows only the movement for {who_name or "the people in this shot"}: ' + ('people' if many else 'a person') + ' cut out on plain grey'
            + ((' with the faces covered' if many else ' with the face covered') if faces_covered else '') + '; copy the body movement and its timing, never how that person looks or the grey.')

def add_to_prompt(prompt, n, who_name, faces_covered, official, people=1):
    """The motion clip's sentence in the prompt the composer wrote (both formats)."""
    if official:
        m = re.search(r'<Subject (\d+)> is ' + re.escape(who_name or '\x00') + r',', prompt) if who_name else None
        line = line_official(n, f'<Subject {m.group(1)}>' if m else None, who_name, faces_covered, people)
        head, sep, rest = prompt.partition('\n\nsummary:\n')
        if m:                                   # their own clip was "for how they look, their movement is new": it follows this one now
            head = re.sub(r'(<Subject ' + m.group(1) + r'> is [^\n]*?)while their movement in this shot is new',
                          lambda x: x.group(1) + f'while their movement in this shot follows <Video {n}>', head, count=1)
        if not sep: return prompt.rstrip() + '\n' + line
        return head + '\n' + line + sep + rest
    line = line_classic(n, who_name, faces_covered, people)
    return prompt.replace(' AUDIO', line + ' AUDIO', 1) if ' AUDIO' in prompt else prompt.rstrip() + line

# -- 👁 preview routes (their own, beside the place library's) -----------------------------------------------------------
def register(routes, *, make_studio, project_lock=None):
    import asyncio
    from aiohttp import web
    SLUG = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')

    def locked(fn):
        if project_lock is None: return fn()
        if not project_lock.acquire(timeout=40): raise MotionClipError('BUSY_WORKING: the Director is busy; try again in a moment')
        try: return fn()
        finally: project_lock.release()

    WORK = {}                      # the same request again while the clip is still being made waits on the same work

    @routes.post('/director/api/p/{slug}/motion_clip/preview')
    async def motion_preview(request):
        """Making the clip can take a minute on the instance's CPU (a person mask and a face search on 73 frames), longer than
        the Vast/Cloudflare connection waits: answer {pending: true} after ~20 s and let the page ask again."""
        slug = request.match_info['slug']
        if not SLUG.match(slug): raise web.HTTPBadRequest(text='bad project id')
        b = await request.json()
        key = json.dumps([slug, str(b.get('source') or '')[:120], b.get('start') or 0, b.get('who') or None])
        try:
            fut = WORK.get(key)
            if fut is None:
                s = make_studio(slug)
                clip, _ = parse({'source': str(b.get('source') or '')[:120], 'start': b.get('start') or 0, 'who': b.get('who') or None})
                if not clip: raise MotionClipError('MOTION_CLIP_PICK_A_VIDEO')
                fut = WORK[key] = asyncio.get_running_loop().run_in_executor(None, lambda: s.motion_clip_preview(clip))
            try: rec = await asyncio.wait_for(asyncio.shield(fut), timeout=20)
            except asyncio.TimeoutError: return web.json_response({'ok': True, 'pending': True})
            WORK.pop(key, None)
        except Exception as e:
            WORK.pop(key, None)
            if type(e).__name__ not in ('MotionClipError', 'StudioError', 'LibraryError'): raise
            raise web.HTTPBadRequest(text=str(e))
        return web.json_response({'ok': True, **rec})

    # the clip itself is served by the Director's own file route (/p/{slug}/file/ref/motion_*.mp4), like every reference
