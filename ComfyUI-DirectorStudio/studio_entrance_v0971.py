"""🚪 V0.9.71 Entrances and framing-true positions.

Why: someone who isn't in the frame when a shot starts (they walk in during it) had no place in the Director. Every person
got a start spot, and the opening picture was described with only the people in it, so H3 had to guess who comes in, from
which side and how big, and in a close shot it popped them in, shrank them, or blended them with the person already there.
Positions were also worded the same whatever the framing ("on the right, in the foreground"), which says nothing about how
tight a close shot is.

Now:
  - who comes in: from your 📍 dots ("comes in from the left / right / back"), or from the shot's words ("Grandpa walks in
    from the right"), or, when a shot opens on your picture, someone the text brings in who isn't in that picture.
  - from where: what you or the text said; otherwise the Director picks the side with room (away from the person on
    screen, or where the fitted picture has more free space) and keeps it, so every take of the prompt does the same.
  - framing: how tight the frame is, measured from the face sizes in the frame H3 starts on (or the shot's framing): who is
    seen from the shoulders, chest, waist or knees up, and whether two people that size fit side by side in a 9:16 frame.
  - words for H3: the person is off-screen at the start, comes in from that edge while the camera stays, at the same size
    as whoever is there in a close frame, and where they stop; in a tight frame the person on screen makes room, and in a
    frame too tight for two side by side they end up close together, one a little behind the other's shoulder.
  - check: every take is measured for the entrance: already in the frame at the start, came in on the other side, never
    came in, or came in much smaller than the person on screen in a close frame.

Pure Python; the Studio supplies faces."""
from __future__ import annotations
import re

SIDES = ('left', 'right', 'back')
ENTER = (r'(?:enters?|entering|walks?\s+in(?:to)?|walking\s+in(?:to)?|comes?\s+in(?:to)?|coming\s+in(?:to)?|steps?\s+in(?:to)?|'
         r'stepping\s+in(?:to)?|runs?\s+in(?:to)?|rushes\s+in|bursts?\s+in(?:to)?|arrives?|arriving|appears?\s+(?:from|at|in\s+the\s+door)|'
         r'(?:walks?|comes?|steps?|leans?|slides?|moves?)\s+into\s+(?:the\s+)?(?:frame|shot|view|picture)|from\s+off[- ]?screen|'
         r'pops?\s+in(?:to)?|peeks?\s+in(?:to)?|leans?\s+in\s+from)')
ENTER_RE = re.compile(r'\b' + ENTER + r'\b', re.I)
FROM_SIDE = re.compile(r'\bfrom\s+(?:the\s+)?(?:far\s+)?(?:frame\s+|off[- ]?screen\s+|screen\s+)?(left|right)\b|\bfrom\s+(?:the\s+)?(left|right)\s+(?:side|edge)\b|'
                       r'\b(?:on|at)\s+the\s+(left|right)\s+(?:side|edge)\s+of\s+the\s+frame\b', re.I)
FROM_BACK = re.compile(r'\b(?:from\s+(?:the\s+)?(?:back|behind|background|hallway|hall|other\s+room|kitchen|doorway|distance)|through\s+(?:the\s+)?(?:door|doorway|gate|archway)|'
                       r'in\s+the\s+doorway|behind\s+(?:him|her|them))\b', re.I)
WHEN = [(re.compile(r'\bafter\s+(?:about\s+)?(\d+(?:\.\d+)?)\s*(?:s|sec|secs|seconds?)\b', re.I), lambda m: f"about {float(m.group(1)):g} seconds into the shot"),
        (re.compile(r'\b(\d+(?:\.\d+)?)\s*(?:s|sec|secs|seconds?)\s+in\b', re.I), lambda m: f"about {float(m.group(1)):g} seconds into the shot"),
        (re.compile(r'\b(?:halfway|half\s*way|midway|in\s+the\s+middle\s+of\s+the\s+shot)\b', re.I), lambda m: 'halfway through the shot'),
        (re.compile(r'\b(?:near|towards?|at)\s+the\s+end\b|\blate\s+in\s+the\s+shot\b', re.I), lambda m: 'near the end of the shot'),
        (re.compile(r'\bright\s+away\b|\bimmediately\b|\bat\s+once\b', re.I), lambda m: 'right after the shot begins')]

# how tight the frame is: the face's height as a share of the frame's height (9:16, 768 x 1344)
TIERS = [(0.20, 'close', 'seen from the shoulders up'), (0.11, 'chest', 'seen from the chest up'), (0.06, 'waist', 'seen from the waist up'),
         (0.035, 'knees', 'seen from the knees up'), (0.0, 'full', 'seen head to toe')]
FRAMING_TIER = {'close_up': 'close', 'medium': 'waist', 'two_shot': 'waist', 'over_shoulder': 'chest', 'wide': 'full', 'selfie': 'chest'}
TIER_FACE = {'close': 0.24, 'chest': 0.14, 'waist': 0.08, 'knees': 0.045, 'full': 0.025}
BODY_W = 3.8                 # a person's shoulder width across a 9:16 frame, in face heights (face width ~1.4 face heights there)
WRONG_SIDE = 0.38            # first seen this far onto the other half = came in from the other side
SMALL = 0.6                  # came in at less than this of the on-screen person's face size, in a close frame = far behind them
PRON = {'he': ('he', 'him', 'his'), 'she': ('she', 'her', 'her'), 'they': ('they', 'them', 'their')}


def _p(pronoun, n):
    return PRON.get(pronoun(n) if pronoun else 'they', PRON['they'])


def _segment(text, n, names):
    """The words about one person: from the first sentence that names them, from their name to the next person's name.
    Quoted dialogue is left out. -> '' when the text never names them."""
    sents = [x for x in re.split(r'(?<=[.!?])\s+', re.sub(r'"[^"]*"|“[^”]*”', ' ', str(text or ''))) if x.strip()]
    for s in sents:
        k = re.search(r'\b' + re.escape(n) + r'\b', s)
        if not k: continue
        seg = s[k.start():]
        for o in names:
            if o == n: continue
            j = re.search(r'\b' + re.escape(o) + r'\b', seg[len(n):])
            if j: seg = seg[:len(n) + j.start()]
        if ENTER_RE.search(seg): return seg
    return ''


def from_text(text, names):
    """Who the shot's words bring into the frame during the shot. -> [{'who', 'from': left|right|back|None, 'when': words|None}].
    A person counts when, in a sentence that names them, the words right after their name say they come in."""
    out = []
    for n in [x for x in (names or []) if x][:2]:
        seg = _segment(text, n, names)
        if not seg: continue
        m = FROM_SIDE.search(seg)
        side = (m.group(1) or m.group(2) or m.group(3)).lower() if m else ('back' if FROM_BACK.search(seg) else None)
        when = None
        for rx, say in WHEN:
            w = rx.search(seg)
            if w: when = say(w); break
        out.append({'who': n, 'from': side, 'when': when})
    return out


def clean(raw, names):
    """The page's 'enters' -> [{'who', 'from'}] for people in the shot (side left / right / back). Bad values are errors."""
    if not raw: return []
    if isinstance(raw, dict): raw = [{'who': k, 'from': v} for k, v in raw.items()]
    if not isinstance(raw, list): raise ValueError('ENTRANCES_BAD')
    out, seen = [], set()
    for r in raw[:2]:
        if not isinstance(r, dict): raise ValueError('ENTRANCES_BAD')
        who, side = str(r.get('who') or '').strip(), str(r.get('from') or '').strip().lower()
        if not side: continue                                          # "in the frame at the start"
        if who not in names: raise ValueError(f'ENTRANCE_FOR_SOMEONE_NOT_IN_THE_SHOT: {who[:40]}')
        if side not in SIDES + ('auto',): raise ValueError('ENTRANCE_BAD_SIDE')
        if who in seen: continue
        seen.add(who); out.append({'who': who, 'from': None if side == 'auto' else side})      # auto: the Director picks the side
    return out


# ---- framing ------------------------------------------------------------------------------------------------------------
def tier(face):
    for lim, key, _ in TIERS:
        if face >= lim: return key
    return 'full'

def tier_words(key):
    return next(w for _, k, w in TIERS if k == key)

def squeeze(faces, n):
    """How n people of these face sizes fit side by side across a 9:16 frame. -> roomy | tight | too_tight.
    tight = shoulder to shoulder fills the frame; too_tight = they can't stand side by side, one ends up behind the other."""
    f = max(faces) if faces else 0.0
    need = n * BODY_W * f
    return 'roomy' if need <= 0.72 else 'tight' if need <= 1.05 else 'too_tight'


def framing(rows, picture_framing=None, shot_framing=None):
    """How tight this shot is. rows: the people in the opening frame with 'face' (face height / frame height). Without a
    picture: the shot's chosen framing. -> {'tier', 'face', 'words', 'from'} or None."""
    faces = [r['face'] for r in rows or [] if r.get('face')]
    if faces:
        f = max(faces); return {'tier': tier(f), 'face': round(f, 3), 'words': tier_words(tier(f)), 'from': 'picture'}
    if picture_framing in FRAMING_TIER:
        t = FRAMING_TIER[picture_framing]; return {'tier': t, 'face': TIER_FACE[t], 'words': tier_words(t), 'from': 'picture'}
    if shot_framing in FRAMING_TIER:
        t = FRAMING_TIER[shot_framing]; return {'tier': t, 'face': TIER_FACE[t], 'words': tier_words(t), 'from': 'shot'}
    return None


# ---- the side ---------------------------------------------------------------------------------------------------------
def pick_side(present, free=None):
    """Where someone comes in when nobody said: away from the person on screen (the side with room), or, with nobody there,
    the side the fitted picture has more free space on; else the right. -> (side, why)."""
    xs = [r['x'] for r in present or [] if r.get('x') is not None]
    if free and abs(free.get('left', 0) - free.get('right', 0)) > 0.08:
        s = 'left' if free['left'] > free['right'] else 'right'
        return s, f'the picture has more room on the {s}'
    if xs:
        mx = sum(xs) / len(xs)
        if mx > 0.55: return 'left', 'the side away from who is on screen'
        if mx < 0.45: return 'right', 'the side away from who is on screen'
    return 'right', 'nothing to go by, so the right'


def resolve(mine, said, present, names, free=None, missing=()):
    """Your 'comes in from' (mine) first, then the text (said), then anyone the opening picture doesn't show (missing: they
    can only come in); the side is picked where nothing says it. -> list of
    {'who', 'from', 'when', 'how': 'yours' | 'text' | 'picture', 'picked': bool, 'why'}."""
    out, seen = [], set()
    by_said = {e['who']: e for e in said or []}
    for how, group in (('yours', mine or []), ('text', said or []), ('picture', [{'who': n} for n in missing or []])):
        for e in group:
            n = e['who']
            if n in seen or n not in names: continue
            seen.add(n)
            s = by_said.get(n) or {}
            side, why = e.get('from') or s.get('from'), ''
            if not side: side, why = pick_side(present, free)
            out.append({'who': n, 'from': side, 'when': s.get('when'), 'how': how, 'picked': bool(why), **({'why': why} if why else {})})
    return out


# ---- words for H3 -----------------------------------------------------------------------------------------------------
EDGE = {'left': 'the left edge of the frame', 'right': 'the right edge of the frame'}
OFF = {'left': 'off-screen, to the left of the frame', 'right': 'off-screen, to the right of the frame', 'back': 'out of sight, in the background'}

def words(ents, present, label=lambda n: n, pronoun=None, frame=None, lead=None, end_set=()):
    """The prompt's sentences for everyone who comes in. present: rows of the people in the frame at the start ('who', 'x'),
    frame: framing() of the shot. end_set: names whose end spot you set (their end comes from the 📍 dots)."""
    if not ents: return ''
    out = []
    t = (frame or {}).get('tier'); n_end = len(present or []) + len(ents)
    fit = squeeze([(frame or {}).get('face') or 0], n_end) if t and n_end >= 2 else 'roomy'
    if not present:
        out.append('When the shot begins, nobody is in the frame yet: it opens on the empty place, and the camera stays where it is.')
    for e in ents:
        n, side = e['who'], e['from']
        sub, obj, pos = _p(pronoun, n); Sub = sub.capitalize()
        when = (f"After the first {float(lead):g} seconds" if lead else
                (e['when'][0].upper() + e['when'][1:]) if e.get('when') else 'Shortly after the shot begins')
        bits = [f"{label(n)} is not in the frame when the shot begins: {sub} {'are' if sub == 'they' else 'is'} {OFF[side]}."]
        others = [r for r in present or [] if r['who'] != n]
        o = others[0]['who'] if others else None
        if side == 'back':
            bits.append(f"{when}, {sub} {'come' if sub == 'they' else 'comes'} into view in the background, far from the camera, and "
                        f"{'walk' if sub == 'they' else 'walks'} forward" + (f" toward {label(o)}" if o else '') + ', while the camera stays where it is.')
        else:
            bits.append(f"{when}, {sub} {'walk' if sub == 'they' else 'walks'} into the frame from {EDGE[side]}, while the camera stays where it is.")
        if o:
            osub, oobj, _ = _p(pronoun, o)
            bits.append(f"{Sub} {'are' if sub == 'they' else 'is'} a different person from {label(o)}, who stays in the frame.")
            if t in ('close', 'chest', 'waist', 'knees'):
                bits.append(f"{label(o)} is {tier_words(t)}, so {sub} {'come' if sub == 'they' else 'comes'} in just as close to the camera, "
                            f"{tier_words(t)} too, as large in the frame as {oobj}.")
            if n not in end_set:
                stop = side if side in ('left', 'right') else ('right' if (others[0].get('x') or 0.5) < 0.5 else 'left')
                away = 'left' if stop == 'right' else 'right'
                if fit == 'too_tight':
                    bits.append(f"The frame is too tight for two people side by side, so {sub} {'end' if sub == 'they' else 'ends'} up close beside {label(o)}, "
                                f"a little behind {oobj} shoulder on the {stop} of the frame, partly overlapping, with both faces fully in view.")
                elif fit == 'tight':
                    bits.append(f"The frame is tight, so {label(o)} shifts a little toward the {away} to make room, and {sub} {'stop' if sub == 'they' else 'stops'} "
                                f"on the {stop} of the frame, shoulder to shoulder with {oobj}: the two of them fill the frame together, both fully in it.")
                else:
                    bits.append(f"{Sub} {'stop' if sub == 'they' else 'stops'} on the {stop} of the frame, beside {label(o)}, so both of them are fully in the frame.")
        out.append(' '.join(bits))
    return ' '.join(out)


def present_words(rows, label=lambda n: n, frame=None):
    """Two people already in a tight frame (nobody coming in): how they fit, so H3 doesn't drift them apart or off the edge."""
    if not frame or len(rows or []) != 2 or frame['tier'] in ('full', 'knees'): return ''
    fit = squeeze([frame['face']], 2)
    a, b = sorted(rows, key=lambda r: r.get('x', 0.5))
    if fit == 'too_tight':
        return (f"The frame is tight: {label(a['who'])} and {label(b['who'])} are close together, {tier_words(frame['tier'])}, one a little behind the "
                "other's shoulder, and both stay fully in the frame.")
    if fit == 'tight':
        return (f"The frame is tight: {label(a['who'])} on the left and {label(b['who'])} on the right are shoulder to shoulder, {tier_words(frame['tier'])}, "
                "filling the frame together, and both stay fully in it.")
    return ''


def for_qwen(ents, pronoun=None):
    """The entrances as facts for Qwen's writing."""
    if not ents: return ''
    bits = []
    for e in ents:
        bits.append(f"{e['who']} is NOT in the frame at the start and comes in during the shot " +
                    ('from the background' if e['from'] == 'back' else f"from the {e['from']} edge of the frame") +
                    (f", {e['when']}" if e.get('when') else '') + f"; write {e['who']} coming in, never already there when the shot opens")
    return 'WHO COMES IN: ' + '; '.join(bits) + '.'


def card(ents, frame=None, n_present=0):
    """The plan card's lines."""
    out = []
    for e in ents or []:
        whence = 'the background' if e['from'] == 'back' else f"the {e['from']}"
        what = {'yours': ' (your 📍 setting)', 'text': ' (as the text says)', 'picture': ''}[e['how']]
        head = (f"🚪 {e['who']} isn't in the opening picture, so {e['who']} comes in during the shot" if e['how'] == 'picture' else
                f"🚪 {e['who']} isn't in the frame at the start and comes in during the shot")
        if e.get('picked'):
            out.append(f"{head}, from {whence}: nothing said which side, so the Director picked it ({e.get('why')}) and keeps it for every take. "
                       "Set it in 📍 positions (comes in from…) to change it")
        else: out.append(f"{head}, from {whence}{what}")
    if frame and ents and n_present:
        fit = squeeze([frame['face']], n_present + len(ents))
        if fit == 'too_tight':
            out.append(f"⚠ 📐 the opening frame is close ({frame['words']}, the face {100 * frame['face']:.0f}% of the frame's height): two people that close "
                       "don't fit side by side in a 9:16 frame, so expect a squeeze, the newcomer partly behind the shoulder. For a clean two-shot, open on a wider picture")
        elif fit == 'tight':
            out.append(f"📐 the opening frame is tight ({frame['words']}): the person on screen makes room and they end up shoulder to shoulder")
    return out


# ---- a take against the entrances -------------------------------------------------------------------------------------
def judge(ents, track, present_names=(), close=False):
    """track: [(frame index, {name: (x, y, face height)})] sampled from just after the lead-in to the end. -> problems."""
    out = []
    if not track: return out
    for e in ents or []:
        n = e['who']
        seen = [(k, d[n]) for k, (_, d) in enumerate(track) if n in d]
        if not seen:
            out.append(f"{n} never clearly comes into the frame (asked: comes in from {'the background' if e['from'] == 'back' else 'the ' + e['from']})"); continue
        early = sum(1 for k, _ in seen if k < 3)
        if early >= 2 and len(track) >= 5:
            out.append(f"{n} is already in the frame when the shot starts (asked: comes in during the shot)"); continue
        if e['from'] in ('left', 'right'):
            x0 = sum(v[0] for _, v in seen[:2]) / len(seen[:2])
            if (e['from'] == 'left' and x0 > 1 - WRONG_SIDE) or (e['from'] == 'right' and x0 < WRONG_SIDE):
                out.append(f"{n} came in on the {'right' if e['from'] == 'left' else 'left'} (asked: from the {e['from']})")
        if close:
            others = [o for o in present_names if o != n]
            for o in others:
                both = [(d[n][2], d[o][2]) for _, d in track if n in d and o in d]
                if len(both) >= 2:
                    r = sorted(a / max(1e-6, b) for a, b in both)[len(both) // 2]
                    if r < SMALL: out.append(f"{n} came in much smaller than {o}, further from the camera (asked: as close to the camera as {o})")
    return out
