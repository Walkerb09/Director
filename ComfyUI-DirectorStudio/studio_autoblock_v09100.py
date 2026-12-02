"""📍 V0.9.100 Auto-positions: the film writer places everyone in every shot, so you don't drag dots shot after shot.

Why: every film shot needed its 📍 start and end dots set by hand, or H3 guessed who stands where. Now, after the film's
plan (the outline) and BEFORE each shot is written out, the film writer's brain (Qwen on this GPU, or DeepSeek online)
writes the blocking of the whole film in one go: where each person starts, who comes in and from which side, and where
everyone ends up. Doing the whole film at once keeps screen direction across shots (who is on the left stays on the left).
Each shot is then written FROM those positions (the same as dots you set), and they arrive in the film as ordinary 📍 dots:
drag any of them to change it.

The brain only proposes. The Director checks every proposal against what it knows for certain (rules, no model):
  - the opening picture: who is in it and where is MEASURED (faces matched to your original photos); those spots win, someone
    the brain put at the start who isn't in the picture comes in instead, and someone it brought in who is there starts there;
  - 🔗 a shot that carries straight on starts where the shot before ends (the same spots, posture and facing);
  - ✂ a cut keeps who is on the left and who is on the right (a swap is put back: it would break screen direction);
  - 🚪 an entrance is from the left or right edge, or from the back only when the place has a way in at the back (read from
    the place photo); one that can't happen comes in from the side with room instead;
  - two people on the same spot are moved apart; anyone left out gets a spot; everything goes through the dots' own check.
Every change is said in the film's notes.

The room (🏠 set facts): what the place photo shows (doors and openings, furniture, open floor) is read once per photo by Qwen
(it sees it) and kept, so the online brain, which never gets your photos, still knows where the door is.

V0.9.101 (after a review of V0.9.100):
  - not recognised is not absent: someone the face matcher can't find in the opening picture (turned away, side-on, too far)
    keeps the brain's spot; they only come in when they would be visible (facing the camera) and no unknown face is there;
  - a reply that was cut off keeps every complete shot (it used to lose the whole film's positions);
  - one movement per shot: a walk covers at most about one place across the frame; when a start is moved (the opening
    picture, a carry-on), the end is pulled back within that reach of it;
  - doors have a depth (near the camera or far back), so a far door and a close side door aren't the same entrance;
  - "reverse": true on a shot is a side swap the story means (the cut keeps it);
  - every correction is a row (shot, person, what, was, now, why) kept with the film; many of them raise a flag.

Pure Python (the film worker imports it too)."""
from __future__ import annotations
import hashlib, json, re

import studio_positions_v0945 as pm

SIDES = {'far_left': 0.12, 'left': 0.3, 'center': 0.5, 'right': 0.7, 'far_right': 0.88}
DEPTHS = {'back': 0.27, 'middle': 0.5, 'front': 0.8}
SIDE_ALIASES = {'centre': 'center', 'middle': 'center', 'mid': 'center', 'far left': 'far_left', 'far right': 'far_right',
                'left_center': 'left', 'center_left': 'left', 'right_center': 'right', 'center_right': 'right'}
DEPTH_ALIASES = {'background': 'back', 'far': 'back', 'mid': 'middle', 'midground': 'middle', 'center': 'middle', 'centre': 'middle',
                 'foreground': 'front', 'near': 'front', 'close': 'front'}
POSTURE_ALIASES = {'stand': 'standing', 'stands': 'standing', 'sit': 'sitting', 'sits': 'sitting', 'seated': 'sitting', 'kneel': 'kneeling',
                   'crouch': 'crouching', 'lean': 'leaning', 'walk': 'walking', 'lying': 'lying_back', 'lies': 'lying_back'}
FACING_ALIASES = {'each_other': 'other', 'each other': 'other', 'the_other_person': 'other', 'other_person': 'other', 'toward': 'other',
                  'front': 'camera', 'lens': 'camera', 'back': 'away', 'away_from_camera': 'away', 'profile_left': 'left', 'profile_right': 'right'}
SPREAD = 0.12                       # two people closer than this across (and on the same plane) are moved apart
MAX_WALK = 0.42                     # 🚶 V0.9.101 one movement per shot: start to end at most about one place across (left -> center -> right)
MAX_STEP_BACK = 0.55                # ... and toward / away from the camera
SAME_SPOT = (0.1, 0.15)
BLOCK_TOKENS = 9000
SET_TOKENS = 700
STEP = 'blocking'

BLOCK_RULES = """You are the film's director planning the BLOCKING (who stands where) of every shot of a short film for MiniMax
H3, a video model that makes each shot as one continuous clip in a tall 9:16 frame. You don't write the shots; you place the
people, so the shots can be written from your positions. H3 can only be told positions in words, so use these coarse places:
  side of the frame: far_left | left | center | right | far_right
  distance from the camera: back | middle | front
  posture: standing | sitting | kneeling | crouching | leaning | walking | lying_back | lying_front | lying_side
  facing: camera | away | other (toward the other person) | left | right | "" (no preference)
Rules:
- Place EVERY person of EVERY shot: either at the start ("start") or coming in during the shot ("enters", from left | right | back).
  Give where everyone is at the END of the shot too ("end"), for everyone still in the frame.
- Screen direction: through a scene, whoever is on the left stays on the left and whoever is on the right stays on the right,
  unless the story moves them (one person walks across, and you show it). Never swap sides between shots for no reason.
- A shot whose "join" is carry continues straight on: everyone starts exactly where they were at the end of the shot before.
  A cut jumps ahead in the same scene: people may have moved, but keep their sides. A skip is later: place them afresh.
- One clear movement per shot at most (a few steps, sitting down, turning); the end positions are where that movement ends.
  A walk goes one place across (left to center, center to right), never from one edge to the other.
- If the story MEANS two people to swap sides at a cut (one walked around the other off-screen), put "reverse": true on that
  shot; otherwise the sides stay.
- Two people are never on the same spot: different sides, or one in front of the other.
- Someone comes in ("enters") only when the story brings them in during the shot. "back" means through a door or opening at
  the back of the room: only when the place has one. In a close_up there is one face: place that one person, center.
- Use the room: if a place says where the door, the bed, the bench or the open floor is, put people where that makes sense
  (sitting on the couch, coming in through the door) and say what they sit or lean on in "on", with how if it matters
  ("the director's chair, legs uncrossed"): under 100 characters.
- If the director's opening picture is measured, shot 1 starts EXACTLY as measured.
Reply with JSON only:
{"shots": [{"n": 1, "reverse": false, "start": [{"who": "Name", "side": "left", "depth": "middle", "posture": "standing", "facing": "other", "on": ""}],
            "enters": [{"who": "Name", "from": "right"}],
            "end": [{"who": "Name", "side": "center", "depth": "front", "posture": "standing", "facing": "camera", "on": ""}]}]}"""

SETS_RULE = """
Some places have a photo you can see and no room notes yet. Also describe each of those rooms as the photo shows it, in
"sets" (only what is really visible; leave out anything you can't see):
"sets": {"Place name": {"openings": [{"type": "door", "side": "left|right|back", "depth": "back|middle|front"}], "furniture": [{"what": "bench", "side": "right", "depth": "front"}],
         "open": "left|right|center|none"}}"""

SET_RULES = """You look at ONE photo of a place (a room or an outdoor spot) and describe it for a film director who will place
people in it. The camera sees it exactly as this photo does. Only what is really visible; never guess what is outside it.
Reply with JSON only:
{"openings": [{"type": "door|doorway|arch|stairs|window|gate", "side": "left|right|back", "depth": "back|middle|front (how far from the camera)"}],
 "furniture": [{"what": "bed", "side": "far_left|left|center|right|far_right", "depth": "back|middle|front"}],
 "open": "where the open floor is that people could stand or walk: left|right|center|none",
 "camera": {"height": "low|eye|high", "angle": "straight|from_the_side|corner"}}"""


# ---- 🏠 the room, read from the place photo -------------------------------------------------------------------------
def set_request(label, path, model=None):
    return {'mode': 'set_read', 'system': SET_RULES, 'user': f'The photo is of: {label}. Describe it now.',
            'images': [[str(label), str(path)]], 'max_new_tokens': SET_TOKENS, **({'model_id': model} if model else {})}


def _json_in(reply, need=None):
    """The first JSON object in a model's reply (a <think> block and ``` fences are ignored), or None."""
    import studio_film_v0936 as fm
    if isinstance(reply, dict): return reply
    t = re.sub(r'(?s)<think>.*?</think>', '', str(reply or '')); t = re.sub(r'```(?:json|JSON)?', '', t)
    i = t.find('{')
    while i >= 0:
        objs = fm._objects_in(t, i)
        if objs:
            try:
                j = fm._loads(objs[0][0])
                if isinstance(j, dict) and (need is None or need in j): return j
            except ValueError: pass
        i = t.find('{', i + 1)
    return None


def _cut_off_shots(reply):
    """📍 V0.9.101 a blocking reply cut off part-way (the token limit): its COMPLETE shots, or None."""
    import studio_film_v0936 as fm
    if not isinstance(reply, str): return None
    t = re.sub(r'(?s)<think>.*?</think>', '', reply); t = re.sub(r'```(?:json|JSON)?', '', t)
    m = re.search(r'"shots"\s*:\s*\[', t)
    if not m: return None
    shots = []
    for s, _end in fm._objects_in(t, m.end()):
        try: shots.append(fm._loads(s))
        except ValueError: continue
    return shots or None


def _word(v, allowed, aliases=None, default=None):
    v = str(v or '').strip().lower().replace('-', '_')
    v = (aliases or {}).get(v, (aliases or {}).get(v.replace('_', ' '), v))
    return v if v in allowed else default


def read_set(reply):
    """A room description (Qwen's reply, the 'sets' entry of a blocking reply, or 📋 V0.9.104 frame facts you paste, also
    DeepSeek's card with the room under "set") -> checked facts, or None."""
    j = _json_in(reply) if not isinstance(reply, dict) else reply
    if not isinstance(j, dict): return None
    if isinstance(j.get('set'), dict): j = {**j['set'], **{k: v for k, v in j.items() if k in ('camera', 'negative_space', 'open')}}
    out = {'openings': [], 'furniture': []}
    for o in (j.get('openings') or [])[:6]:
        if not isinstance(o, dict): continue
        side = _word(o.get('side'), ('left', 'right', 'back'), {'rear': 'back', 'far': 'back', 'behind': 'back'})
        kind = re.sub(r'[^a-z ]', '', str(o.get('type') or 'door').lower())[:20] or 'door'
        dep = _word(o.get('depth'), DEPTHS, DEPTH_ALIASES, 'back' if side == 'back' else None)     # 🚪 V0.9.101 near or far
        if side: out['openings'].append({'type': kind, 'side': side, **({'depth': dep} if dep else {})})
    for f in (j.get('furniture') or [])[:8]:
        if not isinstance(f, dict): continue
        what = ' '.join(re.sub(r'[^A-Za-z \-]', '', str(f.get('what') or '')).split())[:30]
        if not what: continue
        out['furniture'].append({'what': what.lower(), 'side': _word(f.get('side'), SIDES, SIDE_ALIASES, 'center'),
                                 'depth': _word(f.get('depth'), DEPTHS, DEPTH_ALIASES, 'middle')})
    op = _word(j.get('open'), ('left', 'right', 'center', 'none'), {'centre': 'center', 'middle': 'center'})
    if not op and isinstance(j.get('negative_space'), list):           # 📋 "negative_space": ["centre", "bottom_right"]
        for x in j['negative_space']:
            m = re.search(r'left|right|cent(?:er|re)|middle', str(x).lower())
            if m: op = {'centre': 'center', 'middle': 'center'}.get(m.group(0), m.group(0)); break
    if op: out['open'] = op
    cam = j.get('camera') if isinstance(j.get('camera'), dict) else {}
    h = _word(cam.get('height'), ('low', 'eye', 'high'), {'eye_level': 'eye', 'eye level': 'eye'})
    if h: out['camera'] = {'height': h}
    return out if (out['openings'] or out['furniture'] or out.get('open')) else None


def set_text(name, facts):
    """'Hallway (read from its photo): a door at the back; a bench on the right, front; open floor on the left.'"""
    if not facts: return f'{name}: no room notes (where the doors and furniture are is not known; enter only from the left or right edge).'
    far = {'back': 'far from the camera', 'middle': 'halfway back', 'front': 'close to the camera'}
    bits = [f"a {o['type']} {'at the back' if o['side'] == 'back' else 'on the ' + o['side']}" + (f" ({far[o['depth']]})" if o.get('depth') in far else '')
            for o in facts.get('openings') or []]
    bits += [f"a {f['what']} {f['side'].replace('_', ' ')}, {f['depth']}" for f in facts.get('furniture') or []]
    if facts.get('open') and facts['open'] != 'none': bits.append(f"open floor {'in the center' if facts['open'] == 'center' else 'on the ' + facts['open']}")
    if not facts.get('openings'): bits.append('no way in at the back')
    return f"{name} (read from its photo): " + '; '.join(bits) + '.'


# ---- the request -----------------------------------------------------------------------------------------------------
def _where(r):
    side = min(SIDES, key=lambda k: abs(SIDES[k] - r['x'])); depth = min(DEPTHS, key=lambda k: abs(DEPTHS[k] - r['y']))
    return side, depth


def measured_text(measured):
    if not measured or not (measured.get('at') or measured.get('missing')): return ''
    at = measured.get('at') or {}
    parts = [f"{n} {_where(v)[0].replace('_', ' ')} ({_where(v)[1]})" for n, v in sorted(at.items(), key=lambda kv: kv[1]['x'])]
    t = "The director's OPENING PICTURE was measured (faces matched to the people's own photos): "
    t += ('; '.join(parts) if parts else 'nobody of the cast is recognisable in it') + '.'
    if measured.get('missing'): t += ' Not in the picture: ' + ', '.join(measured['missing']) + ' (they come in, if they are in shot 1).'
    return t


def block_request(outline, *, cast, sets=None, measured=None, pictures=None, unread=(), pin_all=False, model=None, opening_room=None, opening_all=False):
    """The whole film's blocking in one request. outline: the checked outline (fm.check_outline). sets: {place: facts}.
    measured: {'at': {name: {x, y}}, 'missing': [...]} of the opening picture. pictures: [[label, path]] the brain may look
    at (the place photos and the opening picture; the online brain gets a note instead). unread: places whose photo is among
    the pictures and has no room notes yet (Qwen describes them in 'sets')."""
    who = '\n'.join(f"- {c['name']} ({c.get('pronoun') or 'they'})" for c in cast)
    places = sorted({s.get('place') for s in outline['shots'] if s.get('place')})
    rooms = '\n'.join('- ' + set_text(p, (sets or {}).get(p)) for p in places) or "- (no place photo: the people's own backgrounds)"
    if opening_room:                                         # 📋 V0.9.104 the opening picture's own room (frame facts you pasted)
        rooms += '\n- ' + set_text("The OPENING PICTURE's room" + (' (every shot is in it)' if opening_all else ' (shot 1)'), opening_room)
    rows = []
    for i, s in enumerate(outline['shots']):
        jn = (s.get('join') or 'cut') if i else 'first shot'
        head = f"Shot {i + 1} [{jn}; {s['framing'].replace('_', ' ')}; {s.get('place') or 'no place'}; people: {', '.join(s['people']) or 'nobody'}]"
        lines = ' '.join(f'{l["speaker"]} says "{l["text"]}".' for l in s.get('lines') or [])
        rows.append(f"{head}: {s['beat']}" + (f' {lines}' if lines else '') + (f" (By the end: {s['after']})" if s.get('after') else ''))
    m = measured_text(measured)
    user = (f"PEOPLE:\n{who}\nROOMS:\n{rooms}\n\n" + (m + (' Every shot opens on that same picture.' if pin_all else '') + '\n\n' if m else '') +
            'THE FILM, shot by shot:\n' + '\n'.join(rows) + f"\n\nWrite the blocking of all {len(rows)} shots now, as JSON.")
    system = BLOCK_RULES + (SETS_RULE if unread else '')
    if unread: user += ' Also describe these rooms in "sets": ' + ', '.join(unread) + '.'
    return {'mode': 'film_blocking', 'system': system, 'user': user, 'images': [[str(l), str(p)] for l, p in (pictures or [])],
            'max_new_tokens': BLOCK_TOKENS, **({'model_id': model} if model else {})}


# ---- the checks -------------------------------------------------------------------------------------------------------
def _row(r, names):
    if not isinstance(r, dict): return None
    who = _match(r.get('who'), names)
    if not who: return None
    side = _word(r.get('side'), SIDES, SIDE_ALIASES, 'center'); depth = _word(r.get('depth'), DEPTHS, DEPTH_ALIASES, 'middle')
    out = {'who': who, 'x': SIDES[side], 'y': DEPTHS[depth],
           'posture': _word(r.get('posture'), pm.POSTURES, POSTURE_ALIASES, 'standing'),
           'facing': _word(r.get('facing'), pm.FACINGS, FACING_ALIASES, '')}
    on = pm.short_on(r.get('on'))                     # 📍 V0.9.105 up to 120 characters, never cut mid-word
    if on and re.search(r'[A-Za-z]', on) and out['posture'] in ('sitting', 'leaning', 'lying_back', 'lying_front', 'lying_side', 'kneeling'): out['on'] = on
    return out


def _match(raw, names):
    k = ' '.join(str(raw or '').split()).lower()
    if not k: return None
    for n in names:
        if n.lower() == k: return n
    hits = [n for n in names if n.split()[0].lower() == k.split()[0]]
    return hits[0] if len(hits) == 1 else None


def _spread(rows):
    """Two people on (nearly) the same spot -> moved apart across the frame, keeping who is on the left."""
    if len(rows) != 2: return False
    a, b = sorted(rows, key=lambda r: r['x'])
    if abs(a['x'] - b['x']) < SAME_SPOT[0] and abs(a['y'] - b['y']) < SAME_SPOT[1]:
        mid = min(0.8, max(0.2, (a['x'] + b['x']) / 2))
        a['x'], b['x'] = round(mid - SPREAD, 3), round(mid + SPREAD, 3)
        return True
    return False


def _room_side(present):
    """The side with room for someone coming in: away from the person already there."""
    if not present: return 'left'
    return 'right' if sum(r['x'] for r in present) / len(present) < 0.5 else 'left'


def check_blocking(reply, outline, *, sets=None, measured=None, pin_all=False, opening_room=None, opening_all=False):
    """The brain's blocking -> {'positions': {shot n: positions for the 📍 dots}, 'warnings': [...], 'sets': {place: facts}}.
    Never raises on a bad reply: a shot it can't use simply gets no positions (and a note)."""
    j = _json_in(reply, need='shots'); cut = False
    if not isinstance(j, dict):
        part = _cut_off_shots(reply)
        if part: j, cut = {'shots': part}, True
    out = {'positions': {}, 'warnings': [], 'sets': {}, 'corrections': []}
    fixes_rows = out['corrections']
    places = {s.get('place') for s in outline['shots'] if s.get('place')}
    for p, f in ((j or {}).get('sets') or {}).items() if isinstance((j or {}).get('sets'), dict) else []:
        name = next((x for x in places if x and x.lower() == str(p).strip().lower()), None)
        facts = read_set(f) if name else None
        if facts: out['sets'][name] = facts
    rooms = {**out['sets'], **(sets or {})}
    if not isinstance(j, dict) or not isinstance(j.get('shots'), list):
        out['warnings'].append("📍 The brain's positions could not be read, so no shot got automatic positions: place them yourself, or write the film again.")
        return out
    by_n = {}
    for k, x in enumerate(j['shots']):
        if not isinstance(x, dict): continue
        try: n = int(x.get('n') or k + 1)
        except (TypeError, ValueError): n = k + 1
        by_n.setdefault(n, x)
    at = (measured or {}).get('at') or {}; missing = set((measured or {}).get('missing') or [])
    spare = max(0, int((measured or {}).get('faces', len(at)) or 0) - len(at))      # faces in the picture that matched nobody
    prev_end = {}; fixes = []
    for i, s in enumerate(outline['shots']):
        n = i + 1; names = list(s['people']); got = by_n.get(n) or {}; jn = (s.get('join') or 'cut') if i else None
        if not names: continue
        start = []
        for r in (got.get('start') or [])[:2]:
            r = _row(r, names)
            if r and r['who'] not in {x['who'] for x in start}: start.append(r)
        enters = []
        for e in (got.get('enters') or [])[:2]:
            if not isinstance(e, dict): continue
            who = _match(e.get('who'), names); side = _word(e.get('from'), ('left', 'right', 'back'), {'door': 'back', 'doorway': 'back', 'rear': 'back'})
            if who and who not in {x['who'] for x in enters}: enters.append({'who': who, 'from': side or 'auto'})
        end = []
        for r in (got.get('end') or [])[:2]:
            r = _row(r, names)
            if r and r['who'] not in {x['who'] for x in end}: end.append(r)
        said = []
        def fix(who, field, was, now, why):                 # 📍 V0.9.101 every correction, countable
            fixes_rows.append({'shot': n, 'who': who, 'field': field, 'was': was, 'now': now, 'why': why}); said.append(why)
        reverse = bool(got.get('reverse')) if isinstance(got, dict) else False
        # the opening picture is measured: it wins
        if (i == 0 or pin_all) and (at or missing):
            for nm in names:
                if nm in at:
                    mine = next((r for r in start if r['who'] == nm), None) or {'who': nm, 'posture': 'standing', 'facing': ''}
                    was = (mine.get('x'), mine.get('y'))
                    mine.update(x=round(at[nm]['x'], 3), y=round(at[nm]['y'], 3))
                    start = [r for r in start if r['who'] != nm] + [mine]
                    if any(e['who'] == nm for e in enters): fix(nm, 'enters', 'comes in', 'starts in frame', f'{nm} is already in the opening picture, so starts there instead of coming in')
                    elif was[0] is not None and (abs(was[0] - mine['x']) > 0.12 or abs(was[1] - mine['y']) > 0.15):
                        fix(nm, 'start', _spot(was), _spot((mine['x'], mine['y'])), f'{nm} starts where the opening picture has them')
                    enters = [e for e in enters if e['who'] != nm]
                elif nm in missing and any(r['who'] == nm for r in start):
                    mine = next(r for r in start if r['who'] == nm)
                    # 📍 V0.9.101 not recognised is not absent: turned away, side-on or too far keeps the brain's spot. They only come
                    # in when they'd be facing the camera (so their face would be found) and no unknown face is in the picture.
                    if mine['facing'] in ('away', 'left', 'right') or spare > 0:
                        said.append(f"{nm} isn't recognisable in the opening picture ({'turned away or side-on' if mine['facing'] in ('away', 'left', 'right') else 'a face there matched nobody'}), so keeps the brain's spot")
                    else:
                        start = [r for r in start if r['who'] != nm]
                        if not any(e['who'] == nm for e in enters): enters.append({'who': nm, 'from': 'auto'})
                        fix(nm, 'start', _spot((mine['x'], mine['y'])), 'comes in', f"{nm} isn't in the opening picture, so comes in")
        # 🔗 carry: everyone starts where the shot before ends
        elif jn == 'carry':
            for nm in names:
                if nm not in prev_end: continue
                p0 = prev_end[nm]; mine = next((r for r in start if r['who'] == nm), None)
                if mine is None or abs(mine['x'] - p0['x']) > 0.05 or abs(mine['y'] - p0['y']) > 0.05 or mine['posture'] != p0['posture']:
                    if mine is not None: fix(nm, 'start', _spot((mine['x'], mine['y'])), _spot((p0['x'], p0['y'])), f'{nm} starts where shot {n - 1} ends (it carries straight on)')
                    start = [r for r in start if r['who'] != nm] + [dict(p0)]
                if any(e['who'] == nm for e in enters):
                    enters = [e for e in enters if e['who'] != nm]; fix(nm, 'enters', 'comes in', 'already there', f'{nm} is already there from shot {n - 1}, so doesn\'t come in')
        # ✂ cut: the sides stay
        elif jn == 'cut':
            both = [r for r in start if r['who'] in prev_end]
            if len(both) == 2:
                a, b = both
                if (a['x'] - b['x']) * (prev_end[a['who']]['x'] - prev_end[b['who']]['x']) < 0:
                    if reverse: said.append(f"{a['who']} and {b['who']} swap sides on purpose (the brain marked it a reverse)")
                    else:
                        a['x'], b['x'] = b['x'], a['x']
                        fix(f"{a['who']}+{b['who']}", 'sides', 'swapped', 'kept', f"{a['who']} and {b['who']} keep their sides from shot {n - 1} (a swap would break screen direction)")
        # everyone in the shot has a place
        placed = {r['who'] for r in start} | {e['who'] for e in enters}
        for nm in names:
            if nm in placed: continue
            if nm in prev_end and jn != 'skip': start.append(dict(prev_end[nm]))
            else:
                free = 0.3 if not start else (0.7 if start[0]['x'] < 0.5 else 0.3)
                start.append({'who': nm, 'x': free if len(names) > 1 else 0.5, 'y': 0.5, 'posture': 'standing', 'facing': 'other' if len(names) > 1 else ''})
            fix(nm, 'start', 'none', 'placed', f'{nm} had no place, so got one')
        start = start[:2]
        # 🚪 entrances that can happen in this room
        room = rooms.get(s.get('place')) if s.get('place') else None
        if opening_room and (i == 0 or opening_all): room = opening_room          # 📋 V0.9.104 the opening picture's room
        for e in enters:
            if e['from'] == 'back' and room is not None and not room.get('openings'):
                e['from'] = _room_side(start); fix(e['who'], 'enters', 'back', e['from'], f"{e['who']} comes in from the {e['from']} (the room has no way in at the back)")
            if e['from'] == 'auto': e['from'] = _room_side(start)
        if _spread(start): fix('both', 'start', 'same spot', 'apart', 'two people were on the same spot at the start, so they were moved apart')
        if _spread(end): fix('both', 'end', 'same spot', 'apart', 'two people were on the same spot at the end, so they were moved apart')
        for r in end:                                        # 🚶 V0.9.101 one movement per shot, from where they REALLY start
            s0 = next((x for x in start if x['who'] == r['who']), None)
            if not s0: continue
            dx, dy = r['x'] - s0['x'], r['y'] - s0['y']
            if abs(dx) > MAX_WALK or abs(dy) > MAX_STEP_BACK:
                was = (r['x'], r['y'])
                r['x'] = round(s0['x'] + max(-MAX_WALK, min(MAX_WALK, dx)), 3); r['y'] = round(s0['y'] + max(-MAX_STEP_BACK, min(MAX_STEP_BACK, dy)), 3)
                fix(r['who'], 'end', _spot(was), _spot((r['x'], r['y'])), f"{r['who']}'s walk was longer than one movement in one shot, so it ends nearer its start")
        pos = {'start': start, **({'end': end} if end else {}), **({'enters': enters} if enters else {})}
        try: clean = pm.clean(pos, names)
        except pm.PositionsError as ex:
            out['warnings'].append(f'📍 Shot {n}: the automatic positions were not usable ({str(ex)[:80]}); place them yourself'); continue
        if not clean: continue
        out['positions'][n] = clean
        for r in clean.get('start') or []: prev_end[r['who']] = {k: r[k] for k in r}
        for e in clean.get('enters') or []: prev_end.pop(e['who'], None)
        for r in clean.get('end') or []: prev_end[r['who']] = {k: r[k] for k in r}
        if said: fixes.append(f"shot {n}: " + '; '.join(said))
        if not got: fixes.append(f'shot {n}: the brain left it out, so everyone was placed by the rules')
    if cut: out['warnings'].append(f"📍 The brain's positions were cut off after {len(by_n)} shot(s); those are kept, the rest were placed by the rules or have no automatic dots.")
    if fixes: out['warnings'].append('📍 Automatic positions, corrected by the Director: ' + ' | '.join(fixes[:12]))
    n_shots = len(outline['shots'])
    if len(fixes_rows) > max(3, n_shots):                     # 📍 V0.9.101 a flag, not a scroll
        out['warnings'].insert(0, f"⚠ The brain's positions needed {len(fixes_rows)} corrections over {n_shots} shot(s): look at the 📍 dots before planning "
                                  "(or write the film again).")
    return out


def _spot(xy):
    """(x, y) -> 'left, middle' (how corrections are listed)."""
    x, y = xy
    if x is None or y is None: return 'unknown'
    side, depth = _where({'x': x, 'y': y})
    return f"{side.replace('_', ' ')}, {depth}"


def apply(outline, positions):
    """Put the checked positions into the outline's shots (the shot writer then writes each shot from them)."""
    for i, s in enumerate(outline['shots']):
        p = positions.get(i + 1) or positions.get(str(i + 1))
        if p: s['positions'] = p
    return outline


def sig(positions):
    """A fingerprint of positions: a film shot whose dots still have it was placed automatically (not by you)."""
    if not positions: return None
    return hashlib.sha256(json.dumps(positions, sort_keys=True).encode()).hexdigest()[:12]


def is_auto(shot):
    return bool(shot.get('positions') and shot.get('positions_auto') and shot['positions_auto'] == sig(shot['positions']))


# ---- 📋 V0.9.104 positions you paste (from another tool, or another AI) ---------------------------------------------------
REGION_X = {'left': 0.3, 'centre': 0.5, 'center': 0.5, 'middle': 0.5, 'right': 0.7, 'far_left': 0.12, 'far_right': 0.88}


def pick_shot(j, n=None):
    """A pasted JSON with "shots": [...] -> the one for shot n (by "n", "shot" or the number in "shot_id"), else the JSON itself."""
    if not isinstance(j, dict) or not isinstance(j.get('shots'), list): return j
    for k, x in enumerate(j['shots']):
        if not isinstance(x, dict): continue
        m = x.get('n', x.get('shot'))
        if m is None: m = re.search(r'\d+', str(x.get('shot_id') or '')); m = int(m.group(0)) if m else k + 1
        try:
            if n is None or int(m) == int(n): return x
        except (TypeError, ValueError): continue
    return None


def _paste_row(r, names, errors):
    if not isinstance(r, dict): return None
    raw = r.get('who') or r.get('name') or r.get('id')
    who = _match(raw, names)
    if not who:
        errors.append(f'"{raw}" is not one of {", ".join(names) or "the people of this shot"} (use their names)'); return None
    if isinstance(r.get('x'), (int, float)) and isinstance(r.get('y'), (int, float)): x, y = float(r['x']), float(r['y'])
    else:
        side = str(r.get('side') or r.get('region') or 'center').lower().replace('-', '_').replace(' ', '_')
        x = REGION_X.get(side, SIDES.get(_word(side, SIDES, SIDE_ALIASES, 'center'), 0.5))
        y = DEPTHS[_word(r.get('depth'), DEPTHS, {**DEPTH_ALIASES, 'mid': 'middle'}, 'middle')]
    out = {'who': who, 'x': round(min(1.0, max(0.0, x)), 3), 'y': round(min(1.0, max(0.0, y)), 3),
           'posture': _word(r.get('posture'), pm.POSTURES, POSTURE_ALIASES, 'standing'),
           'facing': _word(r.get('facing'), pm.FACINGS, {**FACING_ALIASES, 'other_person': 'other'}, '')}
    on = pm.short_on(r.get('on'))                     # 📍 V0.9.105 up to 120 characters, never cut mid-word
    if on: out['on'] = on
    return out


def from_paste(text, names, n=None):
    """📋 Positions you paste -> the Director's 📍 dots (checked like dots you drag), or ValueError saying what's wrong.
    Takes the Director's own format (x, y from 0 to 1) or coarse places ("side"/"region": far_left..far_right / left|centre|
    right, "depth": back|middle|front / foreground|mid|background), names in "who" (or "name"), someone coming in as
    "enters": [{"who", "from"}] or a start row with "state": "entering" and "entry_side"; a whole film's "shots": [...]
    gives shot n's."""
    j = _json_in(text) if not isinstance(text, dict) else text
    if not isinstance(j, dict): raise ValueError('PASTE_NOT_JSON: paste one JSON object, e.g. {"start": [{"who": "Maya", "x": 0.3, "y": 0.6}]}')
    j = pick_shot(j, n)
    if j is None: raise ValueError(f'PASTE_NO_SHOT_{n}: the pasted "shots" has no shot {n}')
    errors, pos = [], {}
    for m in ('start', 'end'):
        rows = []
        for r in j.get(m) or []:
            if isinstance(r, dict) and str(r.get('state') or '').lower() in ('entering', 'enters', 'offscreen', 'off_screen', 'gone', 'exited'):
                if m == 'start' and str(r.get('state')).lower().startswith('enter'):
                    who = _match(r.get('who') or r.get('name') or r.get('id'), names)
                    side = _word(r.get('entry_side') or r.get('from'), ('left', 'right', 'back'), {'rear': 'back', 'door': 'back'})
                    if who: pos.setdefault('enters', []).append({'who': who, 'from': side or 'auto'})
                continue
            x = _paste_row(r, names, errors)
            if x: rows.append(x)
        if rows: pos[m] = rows
    for e in j.get('enters') or []:
        if not isinstance(e, dict): continue
        who = _match(e.get('who') or e.get('name') or e.get('id'), names)
        side = _word(e.get('from') or e.get('entry_side'), ('left', 'right', 'back'), {'rear': 'back', 'door': 'back'})
        if who and who not in {x['who'] for x in pos.get('enters', [])}: pos.setdefault('enters', []).append({'who': who, 'from': side or 'auto'})
        elif not who: errors.append(f'"{e.get("who") or e.get("id")}" is not one of {", ".join(names)}')
    if errors: raise ValueError('PASTE_NAMES: ' + '; '.join(dict.fromkeys(errors)))
    if not pos: raise ValueError('PASTE_EMPTY: no "start", "end" or "enters" in what you pasted')
    try: return pm.clean(pos, names)
    except pm.PositionsError as e: raise ValueError(f'PASTE_NOT_USABLE: {e}')
