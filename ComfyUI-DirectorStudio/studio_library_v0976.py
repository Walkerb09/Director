"""📚 V0.9.76 The place library: your photos of places, kept across projects, each checked for how well H3 can work in it.

Why: H3 places and moves people well when it has plenty of real room to work with, and badly in a zoomed-in still. A few
places known to work well, ready in every project, give 🧩 built frames and 🔭 "open wider" something to build on.

Clean Chain: only real photos go in (yours, or real photos released with no rights reserved); never a generated or
"cleaned up" picture. Adding one asks you to confirm it, like adding any original.

The check (pure measurements, no model): nobody in it (people in a place photo get pasted over or clash with your cast),
wide enough to crop to H3's 9:16 frame with room on both sides, sharp, evenly exposed, and the camera level (tilted
verticals mean a tilted floor, and people then stand or walk at odd angles). -> a score and plain reasons.

Lives in <projects root>/_library: places/<sha>.<ext> and index.json. Backed up to your cloud repo with your projects.
"""
from __future__ import annotations
import hashlib, json, os, re, shutil, threading, time
from pathlib import Path

EXT = ('.jpg', '.jpeg', '.png', '.webp')
MAX_BYTES = 40 * 1024 * 1024
_LOCK = threading.Lock()


class LibraryError(Exception):
    pass


def check(im, faces=None):
    """How well a place photo suits H3. im: BGR array; faces: the face finder's faces in it (None = not looked for).
    -> {'score': 0-100, 'verdict': good|ok|poor, 'good': [..], 'issues': [..], 'measures': {..}}"""
    import cv2, numpy as np
    h, w = im.shape[:2]; good, issues = [], []; score = 100; m = {'w': int(w), 'h': int(h)}
    if faces:
        score -= 45; issues.append(f"{len(faces)} {'person' if len(faces) == 1 else 'people'} in it: a place photo should be empty (they would clash with your cast)")
    elif faces is not None: good.append('nobody in it')
    a = w / h; m['aspect'] = round(a, 3)
    if a >= 1.25: good.append('wide: room on both sides of the 9:16 frame')
    elif a >= 0.9: score -= 8; issues.append('square-ish: a little room around the 9:16 frame')
    else: score -= 22; issues.append('tall (portrait): no room around the 9:16 frame, so people can\'t move far or come in from the sides')
    if min(w, h) < 720: score -= 15; issues.append(f'small ({w}x{h}): under 720 pixels on the short side looks soft in H3')
    g = cv2.cvtColor(cv2.resize(im, (960, int(960 * h / w))) if w > 960 else im, cv2.COLOR_BGR2GRAY)
    sharp = float(cv2.Laplacian(g, cv2.CV_64F).var()); m['sharpness'] = round(sharp, 1)
    if sharp < 40: score -= 18; issues.append('blurry')
    elif sharp < 90: score -= 6; issues.append('a little soft')
    else: good.append('sharp')
    mean = float(g.mean()); clip = float(((g < 8) | (g > 247)).mean()); m['brightness'] = round(mean, 1); m['clipped'] = round(clip, 3)
    if mean < 45: score -= 15; issues.append('dark: H3 invents detail in the shadows')
    elif mean > 215: score -= 12; issues.append('very bright / washed out')
    if clip > 0.18: score -= 10; issues.append(f'{100 * clip:.0f}% blown-out or crushed black')
    elif 45 <= mean <= 215: good.append('evenly exposed')
    e = cv2.Canny(g, 60, 160)
    lines = cv2.HoughLinesP(e, 1, np.pi / 180, 80, minLineLength=max(40, g.shape[0] // 8), maxLineGap=6)
    tilts = []
    for x1, y1, x2, y2 in (lines.reshape(-1, 4) if lines is not None else []):
        ang = np.degrees(np.arctan2(abs(x2 - x1), abs(y2 - y1)))              # 0 = exactly vertical
        if ang < 20: tilts.append(np.degrees(np.arctan2(x2 - x1, y2 - y1)) if y2 > y1 else np.degrees(np.arctan2(x1 - x2, y1 - y2)))
    if len(tilts) >= 4:
        t = float(np.median(tilts)); m['tilt'] = round(t, 1)
        if abs(t) > 3: score -= 12; issues.append(f'the camera is tilted about {abs(t):.0f}° (verticals lean): people would stand at an angle')
        else: good.append('camera level')
    score = max(0, min(100, score))
    return {'score': score, 'verdict': 'good' if score >= 75 else 'ok' if score >= 50 else 'poor', 'good': good, 'issues': issues, 'measures': m}


class Library:
    def __init__(self, projects_root):
        self.root = Path(projects_root) / '_library'; self.places = self.root / 'places'; self.index_file = self.root / 'index.json'

    def _index(self):
        try: return json.loads(self.index_file.read_text())
        except (OSError, ValueError): return {}

    def _save(self, idx):
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.index_file.with_suffix('.tmp'); tmp.write_text(json.dumps(idx, indent=1, ensure_ascii=False)); os.replace(tmp, self.index_file)

    def list(self):
        idx = self._index()
        return sorted(({'id': k, **v} for k, v in idx.items() if (self.places / v['file']).is_file()), key=lambda r: (-r['check']['score'], r['name'].lower()))

    def path(self, pid):
        v = self._index().get(pid)
        if not v: raise LibraryError('NO_SUCH_PLACE_IN_THE_LIBRARY')
        f = self.places / v['file']
        if not f.is_file(): raise LibraryError('LIBRARY_FILE_MISSING')
        return f

    def add(self, src, *, name, attest=False, source='', license='', author='', note=''):
        """Copy a photo in and check it. attest: you confirm it's a real photo (yours, or one released with no rights reserved),
        not generated or retouched. -> the entry."""
        if not attest: raise LibraryError('CONFIRM_REAL_PHOTO: only real photos go in the library (Clean Chain): confirm it is not generated or retouched')
        name = ' '.join(str(name or '').split())[:60]
        if not name: raise LibraryError('NAME_REQUIRED')
        src = Path(src); ext = src.suffix.lower()
        if ext not in EXT: raise LibraryError('PHOTO_ONLY: a .jpg, .png or .webp photo')
        data = src.read_bytes()
        if len(data) > MAX_BYTES: raise LibraryError('PHOTO_TOO_BIG: over 40 MB')
        import cv2, numpy as np
        im = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if im is None: raise LibraryError('NOT_A_PICTURE')
        sha = hashlib.sha256(data).hexdigest(); pid = sha[:16]
        try:
            import studio_media_v080 as media
            faces = media.faces(im)
        except Exception: faces = None
        res = check(im, faces)
        with _LOCK:
            idx = self._index()
            if pid in idx: return {'id': pid, **idx[pid], 'already': True}
            self.places.mkdir(parents=True, exist_ok=True)
            (self.places / f'{pid}{ext}').write_bytes(data)
            idx[pid] = {'name': name, 'file': f'{pid}{ext}', 'sha256': sha, 'added': time.strftime('%Y-%m-%d %H:%M:%S'), 'check': res,
                        **{k: ' '.join(str(v).split())[:300] for k, v in (('source', source), ('license', license), ('author', author), ('note', note)) if v}}
            self._save(idx)
        return {'id': pid, **idx[pid]}

    def remove(self, pid):
        with _LOCK:
            idx = self._index(); v = idx.pop(pid, None)
            if not v: raise LibraryError('NO_SUCH_PLACE_IN_THE_LIBRARY')
            self._save(idx)
            try: (self.places / v['file']).unlink()
            except OSError: pass
        return {'removed': pid}

    def use(self, studio, pid, *, location=None, name=None):
        """Put a library photo into a project: as a new place (name) or as another photo of one of its places (location id)."""
        f = self.path(pid); v = self._index()[pid]
        st = studio.state()
        desc = f"from your place library: {v['name']}" + (f" ({v['license']})" if v.get('license') else '')
        if location:
            if location not in st['locations']: raise LibraryError('NO_SUCH_PLACE_IN_THIS_PROJECT')
            studio.add_media(location, f, attest_original=True)
            return {'location': location, 'added_to': st['locations'][location]['name']}
        before = set(st['locations'])
        want = ' '.join(str(name or v['name']).split())[:54]; taken = {L['name'].lower() for L in st['locations'].values()}
        final, n = want, 2
        while final.lower() in taken: final = f'{want} ({n})'; n += 1          # a free name, never "place exists"
        studio.add_location(final, f, attest_original=True, description=desc)
        new = sorted(set(studio.state()['locations']) - before)
        return {'location': new[0] if new else None, 'made': final}


URL_OK = re.compile(r'^https://[A-Za-z0-9.-]+(?::\d+)?/[^\s]*$')


# a photo's PAGE (WordPress Photo Directory, Wikimedia Commons) -> its full-size file
PAGE_PHOTO = [re.compile(r'https://pd\.w\.org/\d{4}/\d{2}/[A-Za-z0-9._-]+\.(?:jpe?g|png|webp)'),
              re.compile(r'https://upload\.wikimedia\.org/wikipedia/commons/[0-9a-f]/[0-9a-f]{2}/[^"\'?\s<>]+\.(?:jpe?g|png|webp)', re.I),
              re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\'](https://[^"\']+)["\']', re.I)]

def photo_on_page(html):
    """The full-size photo a photo page links to, or None."""
    for rx in PAGE_PHOTO:
        hits = [m.group(1) if rx.groups else m.group(0) for m in rx.finditer(html or '')]
        full = [h for h in hits if not re.search(r'-\d{2,5}x\d{2,5}\.[a-z]+$', h)]      # never a thumbnail size
        if full or hits: return (full or hits)[0]
    return None


def fetch(url, dest_dir, _depth=0):
    """Download a photo from a link (https only, an image, up to 40 MB) into dest_dir; a link to a photo's page (WordPress
    Photo Directory, Wikimedia Commons) is followed to its full-size file. -> path."""
    import urllib.request
    if not URL_OK.match(url or ''): raise LibraryError('LINK_MUST_BE_HTTPS')
    req = urllib.request.Request(url, headers={'User-Agent': 'DirectorStudio/0.9.76 (place library)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        ctype = (r.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        ext = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/webp': '.webp'}.get(ctype)
        if not ext and ctype == 'text/html' and _depth == 0:
            found = photo_on_page(r.read(3 * 1024 * 1024).decode('utf-8', 'replace'))
            if found: return fetch(found, dest_dir, 1)
            raise LibraryError('NO_PHOTO_ON_THAT_PAGE: use the direct link to the photo file')
        if not ext: raise LibraryError(f'NOT_A_PHOTO_LINK: the link gives {ctype or "no type"}, not a .jpg / .png / .webp (use the direct file link)')
        Path(dest_dir).mkdir(parents=True, exist_ok=True)
        out = Path(dest_dir) / f'fetch_{int(time.time() * 1000)}{ext}'; size = 0
        with open(out, 'wb') as f:
            while True:
                b = r.read(1 << 20)
                if not b: break
                size += len(b)
                if size > MAX_BYTES: f.close(); out.unlink(missing_ok=True); raise LibraryError('PHOTO_TOO_BIG: over 40 MB')
                f.write(b)
    return out


# 📚 a starter set: real photos released under CC0 (no rights reserved) in the WordPress Photo Directory, chosen for H3:
# landscape, empty, eye-level rooms with depth. Each is downloaded on your instance and checked like any photo you add.
STARTERS = [
    ('Glass-walled hallway', 'https://wordpress.org/photos/photo/99667dd307/', 'Nilo Velez'),
    ('School hallway with lockers', 'https://wordpress.org/photos/photo/38365088dd/', 'Shawn Hooper'),
    ('Modern corridor', 'https://wordpress.org/photos/photo/840678e169/', 'Nilo Velez'),
    ('Conference room', 'https://wordpress.org/photos/photo/268678e0be/', 'Nilo Velez'),
    ('Living room with sofas', 'https://wordpress.org/photos/photo/47469edc99/', 'Ghasali Muhammad Elba'),
    ('Old living room with piano', 'https://wordpress.org/photos/photo/8126a90fc8/', 'louise18'),
    ('Bright lounge by the water', 'https://wordpress.org/photos/photo/266ad25674/', 'Mohammed Kateregga'),
    ('Minimalist lounge', 'https://wordpress.org/photos/photo/5976af49ca/', 'Dilip Modhavadiya'),
    ('Empty breakfast restaurant', 'https://wordpress.org/photos/photo/47966cf0ba/', 'Malcolm Peralty'),
    ('Empty classroom', 'https://wordpress.org/photos/photo/5446a6a596/', 'gabrielloayza'),
    ('Stone-walled classroom', 'https://wordpress.org/photos/photo/9106978ad3/', 'sweekar7'),
    ('Office lounge with bean bags', 'https://wordpress.org/photos/photo/5576481dc2/', 'Ronik@UnlimitedWP'),
]
STARTER_LICENSE = 'CC0 (WordPress Photo Directory)'


def add_starters(lib, tmp_dir, fetcher=None):
    """Download and check the starter set (the ones not in the library yet). -> {'added', 'skipped', 'failed'}."""
    fetcher = fetcher or fetch; have = {v.get('source') for v in lib._index().values()}
    out = {'added': [], 'skipped': [], 'failed': []}
    for name, page, author in STARTERS:
        if page in have: out['skipped'].append(name); continue
        f = None
        try:
            f = fetcher(page, tmp_dir)
            e = lib.add(f, name=name, attest=True, source=page, license=STARTER_LICENSE, author=author)
            out['added'].append({'name': name, 'score': e['check']['score'], 'verdict': e['check']['verdict']})
        except Exception as e: out['failed'].append(f'{name}: {str(e)[:160]}')
        finally:
            if f:
                try: os.unlink(f)
                except OSError: pass
    return out


def register(routes, *, projects_root, make_studio, project_lock=None):
    """The library's own routes (kept out of studio_routes_v080.py, which may carry your edits)."""
    import asyncio, tempfile
    from aiohttp import web
    lib = Library(projects_root)
    SLUG = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')

    def err(e): return web.json_response({'ok': False, 'error': str(e)}, status=400)

    @routes.get('/director/api/library')
    async def library_list(request):
        return web.json_response({'ok': True, 'places': lib.list()})

    @routes.get('/director/api/library/photo/{pid}')
    async def library_photo(request):
        try: return web.FileResponse(lib.path(request.match_info['pid']))
        except LibraryError: raise web.HTTPNotFound()

    @routes.post('/director/api/library/add')
    async def library_add(request):
        tmp = None; fields = {}
        try:
            if request.content_type.startswith('multipart/'):
                reader = await request.multipart()
                async for part in reader:
                    if part.name == 'file':
                        suffix = Path(part.filename or 'photo.jpg').suffix.lower()[:6]
                        if suffix not in EXT: return err(LibraryError('PHOTO_ONLY: a .jpg, .png or .webp photo'))
                        fd, tmp = tempfile.mkstemp(suffix=suffix); size = 0
                        with os.fdopen(fd, 'wb') as f:
                            while True:
                                chunk = await part.read_chunk(1 << 20)
                                if not chunk: break
                                size += len(chunk)
                                if size > MAX_BYTES: return err(LibraryError('PHOTO_TOO_BIG: over 40 MB'))
                                f.write(chunk)
                    else: fields[part.name] = (await part.text())[:400]
            else: fields = {k: str(v)[:400] for k, v in (await request.json()).items()}
            if not tmp and fields.get('url'): tmp = str(await asyncio.to_thread(fetch, fields['url'], tempfile.gettempdir()))
            if not tmp: return err(LibraryError('NO_PHOTO: a file or a link'))
            entry = await asyncio.to_thread(lib.add, tmp, name=fields.get('name'), attest=fields.get('attest') in ('yes', 'true', '1'),
                                            source=fields.get('source') or fields.get('url') or '', license=fields.get('license', ''),
                                            author=fields.get('author', ''), note=fields.get('note', ''))
            return web.json_response({'ok': True, 'place': entry})
        except LibraryError as e: return err(e)
        except Exception as e: return err(f'{type(e).__name__}: {str(e)[:200]}')
        finally:
            if tmp:
                try: os.unlink(tmp)
                except OSError: pass

    @routes.post('/director/api/library/starters')
    async def library_starters(request):
        try: return web.json_response({'ok': True, **(await asyncio.to_thread(add_starters, lib, tempfile.gettempdir()))})
        except Exception as e: return err(f'{type(e).__name__}: {str(e)[:200]}')

    @routes.post('/director/api/library/{pid}/remove')
    async def library_remove(request):
        try: return web.json_response({'ok': True, **lib.remove(request.match_info['pid'])})
        except LibraryError as e: return err(e)

    @routes.post('/director/api/library/{pid}/use')
    async def library_use(request):
        b = await request.json(); slug = str(b.get('slug') or '')
        if not SLUG.match(slug): return err('bad project id')
        def go():
            s = make_studio(slug)
            if project_lock is not None:
                if not project_lock.acquire(timeout=40): raise LibraryError('BUSY_WORKING: the Director is busy; try again in a moment')
                try: return lib.use(s, request.match_info['pid'], location=b.get('location') or None, name=b.get('name') or None)
                finally: project_lock.release()
            return lib.use(s, request.match_info['pid'], location=b.get('location') or None, name=b.get('name') or None)
        try: return web.json_response({'ok': True, **(await asyncio.to_thread(go))})
        except LibraryError as e: return err(e)
        except Exception as e: return err(f'{type(e).__name__}: {str(e)[:200]}')

    return lib
