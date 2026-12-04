"""🔁 V0.9.116 Replace a person in your video with one of your characters.

A re-performance, not a pixel swap: H3 makes each shot again, with
  * the motion clip of ONLY the person you picked (found and followed by face, the SFace fingerprint V0.9.114 uses), cut out
    on grey with the face covered, so H3 copies the movement and timing, never their look;
  * the room from your video with the people taken out (several frames of a still camera are combined, so the room behind
    someone who moves shows through; ordinary image processing, nothing generated);
  * that camera view locked (like a 🔒 film), and your character's references.
Longer than ~3 s: a run of shots, each picking the video up where the one before left off. Your videos only (Clean-Chain).
Its routes live here (studio_routes_v080.py may carry your edits).
"""
import json, math, re, subprocess, tempfile, threading, time, uuid
from pathlib import Path

import numpy as np
import cv2

import studio_media_v080 as media
import studio_motionclip_v0977 as mclip

WHO = ('main', 'left', 'middle', 'right')
MAX_SHOTS = 5                    # ~15 s of your video per run
STEP = mclip.SECONDS             # each shot follows ~3 s of the video (the motion clip's length)


class ReplaceError(Exception):
    pass


def _grab(src, t):
    """One frame at t seconds, at the motion clip's scale."""
    S = mclip.MAX_SIDE
    vf = f"scale='if(gt(iw,ih),min({S},iw),-2)':'if(gt(iw,ih),-2,min({S},ih))'"
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{max(0.0, t):.3f}', '-i', str(src), '-frames:v', '1', '-vf', vf,
                        f'{d}/f.png'], capture_output=True, timeout=120)
        return cv2.imread(f'{d}/f.png', cv2.IMREAD_COLOR)


def sample(src, start, seconds, n):
    ts = [start + seconds * (i + 0.5) / n for i in range(n)]
    return [(t, im) for t in ts for im in [_grab(src, t)] if im is not None]


def target(src, start, seconds, who='main', duration=None):
    """The fingerprint of the person to replace. 'main': the person who is clearly the focus of the WHOLE video (by face).
    left / middle / right: that person where they first show up in the stretch, by place."""
    if who not in WHO: raise ReplaceError('REPLACE_WHO_IS_MAIN_LEFT_MIDDLE_OR_RIGHT')
    frames = sample(src, 0.0, duration, 24) if (who == 'main' and duration) else sample(src, start, seconds, 16)
    if not frames: raise ReplaceError('REPLACE_UNREADABLE_VIDEO')
    if who == 'main':
        ids = media.identity_groups(frames)
        if ids is None: raise ReplaceError('REPLACE_NEEDS_THE_FACE_MODELS: they come with the install (YuNet + SFace)')
        if not ids['people']: raise ReplaceError('REPLACE_NO_FACE_FOUND: nobody\'s face shows in that part of the video')
        if len(ids['people']) > 1 and not ids['clear']:
            raise ReplaceError('REPLACE_NO_CLEAR_MAIN_PERSON: several people share the video; pick left, middle or right')
        return ids['people'][0]['emb']
    for _, im in frames:
        fs = media.people_faces(im)
        embs = media._emb_faces(im)
        if embs is None: raise ReplaceError('REPLACE_NEEDS_THE_FACE_MODELS: they come with the install (YuNet + SFace)')
        if not fs or not embs: continue
        srt = sorted(fs, key=lambda f: f['cx'])
        f = srt[0] if who == 'left' else srt[-1] if who == 'right' else min(srt, key=lambda f: abs(f['cx'] - 0.5))
        e = min(embs, key=lambda e: abs(e['cx'] - f['cx']) + abs(e['cy'] - f['cy']))
        if abs(e['cx'] - f['cx']) <= max(f['w'], 0.04): return e['emb']
    raise ReplaceError('REPLACE_NO_FACE_FOUND: nobody\'s face shows in that part of the video')


def where(src, start, seconds, emb):
    """Where the person with fingerprint emb mostly stands: 'on the left' / 'in the middle' / 'on the right' (or None)."""
    xs = []
    for _, im in sample(src, start, seconds, 8):
        fs = media.people_faces(im); embs = media._emb_faces(im) or []
        k = media._which(fs, embs, emb) if fs else None
        if k is not None: xs.append(fs[k]['cx'])
    if not xs: return None
    x = float(np.median(xs))
    return 'on the left' if x < 0.4 else 'on the right' if x > 0.6 else 'in the middle'


def others_count(src, start, seconds, emb):
    """How many OTHER people show up (by face) next to the one being replaced."""
    ids = media.identity_groups(sample(src, start, seconds, 12)) or {'people': []}
    return sum(1 for q in ids['people'] if float(q['emb'] @ emb) < media.SAME_PERSON)


def one_person_mask(emb):
    """A person mask that keeps only the person with fingerprint emb (their connected part of the mask, found under their
    face; followed by overlap while their face doesn't show). Everyone else goes to grey."""
    state = {'prev': None}

    def fn(im):
        m = media.person_mask(im)
        if m is None: return None
        m = m.astype(np.float32)
        n, lab = cv2.connectedComponents((m > 0.5).astype(np.uint8))
        if n <= 1: state['prev'] = None; return m * 0
        keep = None
        fs = media.people_faces(im); embs = media._emb_faces(im) or []
        k = media._which(fs, embs, emb) if fs else None
        if k is not None:
            H, W = im.shape[:2]; x, y, w, h = fs[k]['box']
            pts = [(int(x + w / 2), int(y + h / 2)), (int(x + w / 2), int(min(H - 1, y + h * 1.6)))]
            ids = {int(lab[py, px]) for px, py in pts if 0 <= px < W and 0 <= py < H} - {0}
            if not ids:                                             # the face sits just off the mask: the nearest part
                cx, cy = x + w / 2, y + h
                best = min(range(1, n), key=lambda i: float(np.min(np.hypot(*(np.argwhere(lab == i)[:, ::-1] - [cx, cy]).T))))
                ids = {best}
            keep = np.isin(lab, list(ids))
        elif state['prev'] is not None and state['prev'].shape == lab.shape:
            H, W = im.shape[:2]; others = set()                     # a part under a face that is SOMEONE ELSE is never followed
            for f in fs:
                near = [e for e in embs if abs(e['cx'] - f['cx']) <= max(f['w'], 0.04) * 0.7 and abs(e['cy'] - f['cy']) <= max(f['h'], 0.04) * 0.7]
                if near and max(float(e['emb'] @ emb) for e in near) < media.SAME_PERSON:
                    x, y, w, h = f['box']
                    for px, py in ((int(x + w / 2), int(y + h / 2)), (int(x + w / 2), int(min(H - 1, y + h * 1.6)))):
                        if 0 <= px < W and 0 <= py < H and lab[py, px]: others.add(int(lab[py, px]))
            ov = max(((int(((lab == i) & state['prev']).sum()), i) for i in range(1, n) if i not in others), default=(0, 0))
            if ov[0] > 0: keep = lab == ov[1]
        if keep is None: state['prev'] = None; return m * 0         # not in this frame
        state['prev'] = keep
        region = cv2.dilate(keep.astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)
        return np.where(region, m, 0).astype(np.float32)
    return fn


def room_plate(src, start, seconds):
    """The room of your video with the people taken out. With a still camera, several frames are combined (the room behind
    someone who moves shows through); a moving camera uses the first frame. -> (BGR image, info)."""
    frames = [im for _, im in sample(src, start, seconds, 9)]
    if not frames: raise ReplaceError('REPLACE_UNREADABLE_VIDEO')
    shape = frames[0].shape; frames = [f for f in frames if f.shape == shape]
    masks = []
    for im in frames:
        m = media.person_mask(im)
        hard = (m > 0.35).astype(np.uint8) if m is not None else np.zeros(im.shape[:2], np.uint8)
        k = max(9, int(0.03 * max(im.shape[:2])) | 1)
        masks.append(cv2.dilate(hard, np.ones((k, k), np.uint8)).astype(bool))
    g = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (96, 96)).astype(np.float32) for f in frames]
    gm = [cv2.resize(mk.astype(np.uint8), (96, 96)).astype(bool) for mk in masks]
    diffs = [float(np.mean(np.abs(g[0] - g[i])[~(gm[0] | gm[i])])) for i in range(1, len(g)) if (~(gm[0] | gm[i])).any()]
    still = bool(diffs) and float(np.median(diffs)) < 10.0
    if still and len(frames) > 2:
        stack = np.stack(frames).astype(np.float32); valid = ~np.stack(masks)
        stack[~valid] = np.nan
        with np.errstate(all='ignore'): med = np.nanmedian(stack, axis=0)
        holes = np.isnan(med).any(axis=2)
        im = np.nan_to_num(med, nan=0).astype(np.uint8)
    else:
        im = frames[0].copy(); holes = masks[0]
    frac = float(holes.mean())
    if frac > 0.6: raise ReplaceError('REPLACE_ROOM_IS_MOSTLY_PEOPLE: too little of the room shows to rebuild it')
    if frac > 0: im = media.fill_people(im, holes.astype(np.uint8))
    return im, {'still_camera': still, 'filled': round(frac, 3), 'frames': len(frames)}


def shots_for(duration, start, seconds=None):
    left = max(0.0, duration - start)
    seconds = min(left, float(seconds) if seconds else left, MAX_SHOTS * STEP)
    if seconds < 1.0: raise ReplaceError(f'REPLACE_TOO_SHORT: at least 1 s of video from {start:g} s, please')
    return max(1, math.ceil((seconds - 0.5) / STEP)), seconds


# -- routes: planning a run can take minutes on the instance's CPU, so it runs as a job the page asks about ---------------
JOBS = {}
MAX_VIDEO = 2 * 1024 ** 3        # an outside video: up to 2 GB


def register(routes, *, make_studio, project_lock=None):
    from aiohttp import web
    SLUG = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')

    def run_job(jid, slug, b):
        try:
            s = make_studio(slug)
            def go():
                return s.replace_person(str(b.get('source') or '')[:120], str(b.get('character') or '')[:80], who=b.get('who') or 'main',
                                        start=float(b.get('start') or 0), seconds=float(b['seconds']) if b.get('seconds') else None,
                                        text=str(b.get('text') or '')[:600], lock=b.get('lock') or 'frame',
                                        others=b.get('others') or 'out', others_as=[str(x)[:80] for x in (b.get('others_as') or [])][:3],
                                        room=str(b.get('room') or 'video')[:80])
            if project_lock is None: res = go()
            else:
                if not project_lock.acquire(timeout=600): raise ReplaceError('BUSY_WORKING: the Director is busy; try again in a moment')
                try: res = go()
                finally: project_lock.release()
            JOBS[jid] = {'done': True, 'result': res, 'at': time.time()}
        except Exception as e:
            JOBS[jid] = {'done': True, 'error': str(e)[:600], 'at': time.time()}

    @routes.post('/director/api/p/{slug}/replace_person')
    async def replace_start(request):
        slug = request.match_info['slug']
        if not SLUG.match(slug): raise web.HTTPBadRequest(text='bad project id')
        b = await request.json()
        for k in [k for k, v in JOBS.items() if v.get('done') and time.time() - v.get('at', 0) > 3600]: JOBS.pop(k, None)
        jid = uuid.uuid4().hex[:12]; JOBS[jid] = {'done': False, 'at': time.time()}
        threading.Thread(target=run_job, args=(jid, slug, b), daemon=True).start()
        return web.json_response({'job': jid})

    @routes.post('/director/api/p/{slug}/replace_person/video')        # 🌐 V0.9.118 an outside video (multipart: file, name, attest=yes)
    async def replace_add_video(request):
        import asyncio, os, tempfile as tf
        slug = request.match_info['slug']
        if not SLUG.match(slug): raise web.HTTPBadRequest(text='bad project id')
        s = make_studio(slug); reader = await request.multipart(); fields = {}; tmp = None
        try:
            async for part in reader:
                if part.name == 'file':
                    suffix = Path(part.filename or 'outside.mp4').suffix.lower()[:6]
                    if suffix not in ('.mp4', '.mov', '.m4v', '.webm', '.mkv'): raise web.HTTPBadRequest(text='OUTSIDE_VIDEO_MUST_BE_A_VIDEO')
                    (s.root / 'uploads').mkdir(parents=True, exist_ok=True)
                    fd, tmp = tf.mkstemp(suffix=suffix, dir=s.root / 'uploads'); size = 0
                    with os.fdopen(fd, 'wb') as f:
                        while True:
                            chunk = await part.read_chunk(1 << 20)
                            if not chunk: break
                            size += len(chunk)
                            if size > MAX_VIDEO: raise web.HTTPRequestEntityTooLarge(max_size=MAX_VIDEO, actual_size=size)
                            f.write(chunk)
                else: fields[part.name] = (await part.text())[:200]
            if not tmp: raise web.HTTPBadRequest(text='no file')
            def go():
                if project_lock is None: return s.add_motion(tmp, name=fields.get('name', ''), attest=fields.get('attest') == 'yes', external=True)
                if not project_lock.acquire(timeout=600): raise ReplaceError('BUSY_WORKING: the Director is busy; try again in a moment')
                try: return s.add_motion(tmp, name=fields.get('name', ''), attest=fields.get('attest') == 'yes', external=True)
                finally: project_lock.release()
            try: mid = await asyncio.get_running_loop().run_in_executor(None, go)
            except Exception as e: return web.Response(status=400, text=str(e)[:600])
            return web.json_response({'id': 'mot:' + mid})
        finally:
            if tmp and os.path.exists(tmp): os.unlink(tmp)

    @routes.get('/director/api/p/{slug}/replace_person/{job}')
    async def replace_status(request):
        j = JOBS.get(request.match_info['job'])
        if j is None: return web.Response(status=404, text='REPLACE_JOB_NOT_FOUND: start it again')
        if j.get('error'): return web.Response(status=400, text=j['error'])
        return web.json_response({'done': j['done'], **({'result': j['result']} if j.get('result') else {})}, dumps=lambda o: json.dumps(o, default=str))
