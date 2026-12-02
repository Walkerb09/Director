"""📐 V0.9.73 Relational placement: two people described by how they stand to each other, not each on their own.

Why: each person was put in a bucket on their own (left / center / right; foreground / middle / background). Two people close
together both came out "in the center of the frame, in the foreground": H3 was never told who is on the left, and picked a
different answer from take to take. Someone standing behind another was "center ... foreground" and "center ... middle":
nothing said "behind". The check matched it: sides were only judged when the dots were far apart, depth only by bucket.

Now, for two people:
  - the order across the frame is always said, left to right, even when both are near the middle (finer sides:
    "just left of center", "just right of center");
  - the same distance from the camera (same plane) is said as such: side by side, the same size in the frame, and how far
    apart; nearly touching = one slightly in front, so their faces don't merge;
  - different distances are said as a relation: who is closer to the camera and bigger, who is further back and smaller,
    and "partly behind" when one is behind the other;
  - the picture binding (who is who in the first frame) says it the same way;
  - takes are checked the same way: swapped order even when close, and who came out in front or behind (by face size).

And for one or two people:
  - someone placed well off-center is anchored to that edge, and the open side of the frame is named ("the left part of the
    frame is open"): H3 drifts people back to the middle when only "on the right" is said;
  - facing to the side is said as a profile ("turned to the side, in profile, looking toward the left of the frame, so we see
    the side of her face"): "facing the left of the frame" was easy for H3 to ignore;
  - every take is checked for which way faces point (from the eyes and nose the face finder marks): facing the camera when
    asked to be in profile, looking the other way, or turned away from the camera when asked to face it.
"""
from __future__ import annotations

SAME_PLANE = 0.08          # feet within this of each other (share of the frame's height) = the same distance from the camera
BEHIND = 0.12              # this much further up the frame = clearly further back
CLOSE = 0.12               # this close across the frame and at the same distance = shoulders nearly touching
OVERLAP = 0.16             # this close across, one behind the other = partly behind
SIZE_SAME = 1.45           # faces within this ratio = about the same distance from the camera in a take
EDGE = 0.65                # this far toward a side = anchored to that side, the other side named open
YAW_SIDE = 0.16            # the nose this far from between the eyes (in eye widths) = turned to the side
YAW_FRONT = 0.07           # within this = facing the camera
SIZE_FLIP = 0.9            # the one asked to be further back came out with a face this much (or more) of the other's = not behind

THEIR = {'he': 'his', 'she': 'her', 'they': 'their'}
OBJ = {'he': 'him', 'she': 'her', 'they': 'them'}


def side_fine(x):
    if x < 0.15: return 'on the far left of the frame'
    if x < 0.36: return 'on the left of the frame'
    if x < 0.47: return 'just left of the center of the frame'
    if x <= 0.53: return 'in the center of the frame'
    if x <= 0.64: return 'just right of the center of the frame'
    if x <= 0.85: return 'on the right of the frame'
    return 'on the far right of the frame'


def relation(a, b):
    """How two rows ({'who', 'x', 'y'}) stand to each other. -> dict."""
    l, r = sorted((a, b), key=lambda q: q['x'])
    near, far = sorted((a, b), key=lambda q: -q['y'])                  # lower in the frame = closer to the camera
    dx, dy = r['x'] - l['x'], near['y'] - far['y']
    plane = dy < SAME_PLANE
    return {'left': l['who'], 'right': r['who'], 'near': near['who'], 'far': far['who'], 'dx': round(dx, 3), 'dy': round(dy, 3),
            'same_plane': plane, 'behind': dy >= BEHIND, 'touching': plane and dx < CLOSE, 'overlap': (not plane) and dx < OVERLAP}


def words(rows, label=lambda n: n, pronoun=lambda n: 'they'):
    """The relation sentences for two people (after each person's own words). '' for one person."""
    if len(rows or []) != 2: return ''
    R = relation(*rows); L, Rr, N, F = (label(R[k]) for k in ('left', 'right', 'near', 'far'))
    out = [f"From left to right across the frame: {L}, then {Rr}."]
    if R['same_plane']:
        if R['touching']:
            out.append(f"They are side by side at the same distance from the camera, the same size in the frame, so close their shoulders nearly "
                       f"touch: {L} on the left and {Rr} on the right, each face clearly separate.")
        else:
            gap = 'a few steps' if R['dx'] >= 0.3 else 'about an arm\'s length'
            out.append(f"They are side by side at the same distance from the camera, the same size in the frame, {gap} apart.")
    else:
        fp = pronoun(R['far']); np_ = pronoun(R['near'])
        rel = ('partly behind ' + label(R['near']) + ', still clearly visible beside ' + OBJ.get(np_, 'them') if R['overlap']
               else ('further back, behind and to the ' + ('right' if R['far'] == R['right'] else 'left') + ' of ' + label(R['near'])))
        if R['behind']:
            out.append(f"{N} is closer to the camera and bigger in the frame; {F} is {rel}, and smaller in the frame.")
        else:
            out.append(f"{N} is a little closer to the camera than {F}.")
    return ' '.join(out)


def bind(rows, label=lambda n: n, moment='first', where=None):
    """Who is who in the pinned picture, for two people: by order and relation, never both 'in the center'."""
    rows = [r for r in rows or [] if r.get('who')]
    if len(rows) != 2: return None
    lead = 'In that first frame, ' if moment == 'first' else 'In that last frame, '
    R = relation(*rows); by = {r['who']: r for r in rows}
    extra = (lambda r: (', ' + where(r)) if where else '')
    t = (f"{lead}{label(R['left'])} is the person on the left{extra(by[R['left']])}, and {label(R['right'])} is the person on the right"
         f"{extra(by[R['right']])}.")
    if R['same_plane']: t += ' They are side by side, at the same distance from the camera.'
    elif R['behind']: t += f" {label(R['far'])} is further back than {label(R['near'])}."
    return t


def judge(asked, seen, when):
    """Two people in a take (seen: {who: {'x', 'y', 'h'}}) against how they were asked to stand to each other. -> problems.
    Only what the old check misses: order when they were asked close together, and who is in front / behind."""
    rows = [r for r in asked or [] if r['who'] in seen]
    if len(rows) != 2: return []
    out = []; R = relation(*rows); s = {n: seen[n] for n in (R['left'], R['right'])}
    if R['dx'] < 0.12 and R['dx'] >= 0.04 and abs(s[R['left']]['x'] - s[R['right']]['x']) >= 0.05 and s[R['left']]['x'] > s[R['right']]['x']:
        out.append(f"{when} {R['left']} and {R['right']} are on swapped sides (asked: {R['left']} left of {R['right']}, close together)")
    hn, hf = (seen[R['near']].get('h'), seen[R['far']].get('h'))
    if hn and hf:
        if R['behind'] and hf >= hn * SIZE_FLIP:
            out.append(f"{when} {R['far']} isn't behind {R['near']} (asked: {R['far']} further back); they came out "
                       + ('side by side' if hf < hn * SIZE_SAME else f"with {R['far']} in front"))
        elif R['same_plane'] and max(hn, hf) > SIZE_SAME * min(hn, hf):
            back = R['near'] if hn < hf else R['far']
            out.append(f"{when} {back} is much further back than the other (asked: side by side, the same distance from the camera)")
    return out


# ---- off-center and facing ---------------------------------------------------------------------------------------------
def profile(direction, their='their'):
    """'left' / 'right' -> words H3 follows for someone facing that side of the frame."""
    return f"turned to the side, in profile, looking toward the {direction} of the frame, so we see the side of {their} face"


def anchor(rows, label=lambda n: n):
    """Everyone well toward one side: say that side's edge and that the other side is open. '' otherwise."""
    rows = [r for r in rows or [] if r.get('x') is not None]
    if not rows: return ''
    for s, other, inside in (('right', 'left', lambda x: x >= EDGE), ('left', 'right', lambda x: x <= 1 - EDGE)):
        if all(inside(r['x']) for r in rows):
            edge = 'close to its ' + s + ' edge' if all((r['x'] >= 0.8) if s == 'right' else (r['x'] <= 0.2) for r in rows) else 'toward its ' + s + ' edge'
            who = 'Both of them are' if len(rows) == 2 else f"{label(rows[0]['who'])} is"
            return f"{who} on the {s} side of the frame, {edge}, not in the middle; the {other} part of the frame is open, showing only the room."
    return ''


def yaw(px):
    """How far a face is turned, from the face finder's points (box + eyes, nose, mouth): the nose's offset from between the
    eyes, in eye widths. < 0 = looking toward the left of the frame, > 0 = toward the right, about 0 = at the camera. None if unsure."""
    try:
        rx, ry, lx, ly, nx = px[4], px[5], px[6], px[7], px[8]
    except (TypeError, IndexError): return None
    w = abs(lx - rx)
    if w < 2: return None
    return round((nx - (rx + lx) / 2) / w, 3)


def judge_facing(asked, seen, when):
    """Which way faces point in a take (seen[name]['yaw']) against the 📍 facing. -> problems."""
    out = []
    for r in asked or []:
        s = seen.get(r['who']) or {}; y = s.get('yaw'); f = r.get('facing') or ''
        if y is None or f in ('', 'away', 'other'): continue
        if f in ('left', 'right'):
            if abs(y) < YAW_FRONT: out.append(f"{when} {r['who']} faces the camera (asked: in profile, looking to the {f} of the frame)")
            elif abs(y) >= YAW_SIDE and (y < 0) != (f == 'left'):
                out.append(f"{when} {r['who']} looks to the {'left' if y < 0 else 'right'} of the frame (asked: to the {f})")
        elif f == 'camera' and abs(y) >= 2 * YAW_SIDE:
            out.append(f"{when} {r['who']} is turned to the side (asked: facing the camera)")
    return out
