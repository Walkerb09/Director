"""Stress test: hundreds of random UI actions in random order on one project. After every step the page's data
(summary, timeline, story) must still load, and a fresh Studio replaying the ledger must agree with the live one.
StudioError = a refused action (fine). Anything else = a bug. Usage: python3 fuzz_studio_v094.py [steps] [seed]"""
import json, os, random, sys, tempfile, time, traceback
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
import studio_v080 as sv
from studio_fixture import new_studio, deliver_take, person_video
from test_studio_v090 import speech_wav

TEXTS = ['The woman walks towards the camera', 'Grandpa answers her: "Not today."', 'they both laugh', 'Maya sits down and looks at Grandpa',
         'close-up, Maya smiles', 'Grandpa turns around and leaves', 'she says "We should go." then he nods', 'wide shot of the hallway, nobody talks',
         'Maya runs, then stops and looks back', 'cinematic, moody: Grandpa thinks', 'ünïcødé tëxt — “quotes” and emoji 🎬', '']
SOURCES = ['Duo01_take.mp4', 'Shot02_take.mp4']

def main(steps=300, seed=1):
    rng = random.Random(seed)
    tmp = Path(tempfile.mkdtemp(prefix='fuzz_')); s, comfy = new_studio(tmp)
    ids = {c['name']: c['id'] for c in s.state()['characters'].values()}
    speech_wav(tmp / 'voice.wav')
    counter = [1]; refused = {}; bugs = []; done = {}

    def plans(st):
        return [(n, p['take']) for n, sh in st['shots'].items() for p in sh['plans']]
    def takes(st):
        return [(n, t['take']) for n, sh in st['shots'].items() for t in sh['takes']]
    def pick(xs): return rng.choice(xs) if xs else None

    def a_plan(st):
        kw = {}
        if rng.random() < 0.4: kw['people'] = rng.sample(list(ids.values()), rng.randint(1, 2))
        if rng.random() < 0.3 and kw.get('people'): kw['emotions'] = {c: rng.choice(['happy', 'sad', 'angry', 'calm', 'surprised']) for c in kw['people']}
        if rng.random() < 0.2 and st['shots']: kw['target_shot'] = rng.choice(list(st['shots']))
        s.plan(rng.choice(TEXTS), **kw)
    def a_deliver(st):
        open_ = [(n, t) for n, t in plans(st) if (n, t) not in set(takes(st))]
        x = pick(open_)
        if not x: return 'nothing'
        p = s.plan_record(st, *x); counter[0] += 1
        deliver_take(s, p, rng.choice(SOURCES), counter=counter[0]); s.sync()
    def a_review(st):
        x = pick(takes(st))
        if x: s.review(*x, rng.choice(['ACCEPTED', 'REJECTED']), rng.choice([None, 'nice', 'too fast']))
    def a_undo(st): s.undo()
    def a_trim(st):
        x = pick(takes(st))
        if x: a = rng.randint(0, 60); s.set_trim(*x, a, a + rng.randint(-5, 120))
    def a_exclude(st):
        if st['shots']: s.exclude(rng.choice(list(st['shots'])), rng.random() < 0.6)
    def a_reorder(st):
        o = list(st['shots']); rng.shuffle(o)
        if rng.random() < 0.2 and o: o = o[:-1]
        s.reorder(o)
    def a_more(st):
        x = pick(takes(st))
        if x: s.more_takes(*x, rng.randint(1, 3))
    def a_ab(st):
        if st['shots']: s.ab_test(rng.choice(list(st['shots'])), rng.choice(list(s.AB_SETTINGS) + ['nonsense']))
    def a_ab_result(st):
        ab = st.get('ab_tests') or st.get('ab') or {}
        if ab: s.ab_result(rng.choice(list(ab)), rng.choice(['A', 'B', 'tie', 'x']))
    def a_angles(st):
        x = pick(takes(st))
        if x: s.angles(*x)
    def a_retry(st):
        x = pick(plans(st))
        if x: s.retry_plan(*x, rng.choice(['same', 'fewer_refs', 'no_clips', 'bad']))
    def a_edit(st):
        x = pick(plans(st))
        if x: s.edit_prompt(*x, rng.choice(['A new prompt that is long enough to be accepted by the checks. ' * 3, '', 'x']))
    def a_story(st): s.storyboard(rng.sample(TEXTS, rng.randint(1, 4)))
    def a_remember(st):
        x = pick(takes(st))
        if x: s.remember(*x, rng.choice(['she keeps the red scarf on', '', 'x' * 500]))
    def a_retire(st):
        o = pick(list(st['characters']) + list(st['locations'])); s.retire(o, rng.random() < 0.5)
    def a_voice(st):
        c = pick(list(ids.values())); r = s.add_voice(c, tmp / 'voice.wav', attest_permission=rng.random() < 0.85)
    def a_set_voice(st):
        v = [r for r, x in st['refs'].items() if x['kind'] == 'voice']
        c = pick(list(ids.values()))
        s.set_voice(c, pick(v + [None]))
    def a_remove_ref(st):
        r = pick(list(st['refs']))
        if r and rng.random() < 0.3: s.remove_ref(r)
    def a_extend(st):
        o = s.originals(st)
        srcs = [x['source_sha256'] for xs in (o.values() if isinstance(o, dict) else [o]) for x in (xs if isinstance(xs, list) else [xs])] if o else []
        if srcs: s.extend(rng.choice(srcs), rng.choice(TEXTS))
    def a_setting(st):
        k = rng.choice(['enhance', 'match_refs', 'voice_audio', 'prompt_format', 'extend_with', 'fresh_models', 'direction_check', 'gen_length'])
        v = {'prompt_format': rng.choice(['classic', 'official']), 'extend_with': rng.choice(['anchor', 'anchor_clip', 'clip', 'bad']),
             'gen_length': rng.choice([124, 175, 73, 99])}.get(k, rng.random() < 0.5)
        s.setting(**{k: v})
    def a_add_person(st):
        n = rng.choice(['Leo', 'Maya', 'Zoë', 'Leo 2', '  ', 'Grandpa'])
        c = s.add_character(n); ids.setdefault(n, c)
    from test_studio_v081 import fake_comfy
    SENT = []
    def a_chain(st):
        r = rng.random()
        if r < 0.3: s.start_chain(review=rng.random() < 0.5)
        elif r < 0.45: s.start_chain([n for n in st['shots']][-3:], review=True)
        elif r < 0.6: s.stop_chain()
        elif r < 0.8: s.start_chain(preview=True)
        else: s.chain_step('http://x', opener=fake_comfy(sent=SENT))
    def a_cover(st):
        s.cover(rng.choice(['Maya walks in, then Maya tells Grandpa "I got the job!", then they hug', 'Grandpa asks Maya "How was it?" Maya says "Long."',
                            'Maya smiles', 'Maya sits down, then she puts on the red hat', '']), people=rng.sample(['Maya', 'Grandpa'], rng.randint(1, 2)))
    def a_generate(st):
        x = [(n, p['take']) for n, sh in st['shots'].items() if not sh['takes'] for p in sh['plans'][-1:]]
        if x: s.generate(*rng.choice(x), url='http://x', opener=fake_comfy(sent=SENT))
    def a_frames(st):                                  # start / end on YOUR original stills (or a bad id)
        ids_ = [x['id'] for x in s.start_frames(st)] + ['ref_nope']
        s.plan(rng.choice(TEXTS), mode=rng.choice(['next', 'auto', 'retake']), target_shot=pick(list(st['shots'])) if st['shots'] and rng.random() < 0.3 else None,
               start_frame=pick(ids_ + [None, None]), end_frame=pick(ids_ + [None, None]))
    def a_long(st): s.plan(rng.choice(['Maya walks slowly down the hallway, about 8 seconds', 'Grandpa waits, 10 seconds', 'Maya ' + 'walks and looks around, ' * 90]))
    def a_rewrite(st):
        mode = rng.choice(['shot', 'scene'])
        reply = rng.choice(['{"direction": "Maya stands on the left and waves."}', 'garbage', '{"shots": []}',
                            '{"shots": [{"framing": "wide", "people": ["Maya"], "direction": "Maya walks in slowly."}, {"framing": "nonsense", "people": ["Grandpa"], "direction": "Grandpa says \\"hello\\" and smiles."}]}',
                            '{"shots": [{"framing": "wide", "people": ["Nobody"], "direction": "Nobody walks in."}]}', '{"direction": "From the last frame of the previous video she waves."}'])
        r = s.rewrite(rng.choice(TEXTS[:-1]), people=rng.sample(['Maya', 'Grandpa'], rng.randint(1, 2)), mode=mode, reply=reply)
        if r.get('shots') and rng.random() < 0.7: s.plan_written_scene('x', r['shots'], start_frame=pick([x['id'] for x in s.start_frames()] + [None]))
    def a_check(st):
        import tempfile as tf
        todo = s.pending_checks(st)
        if not todo: return 'nothing'
        with tf.TemporaryDirectory() as d:
            jobs = s.check_requests(todo[:3], d)
            s.record_checks(jobs, {j['key']: rng.choice(['{"answers": [{"n": 1, "seen": "yes", "at": 1}]}', 'junk', '{"answers": [{"n": "x"}]}']) for j in jobs})
    def a_night(st):
        r = rng.random()
        if r < 0.3: s.start_chain(takes=rng.randint(0, 5), overnight=True)
        elif r < 0.4: s.stop_chain()
        else: s.chain_step('http://x', opener=fake_comfy(sent=SENT))
    def a_black(st):                                   # H3 sends back a black (NaN) take
        open_ = [(n, t) for n, t in plans(st) if (n, t) not in set(takes(st))]
        x = pick(open_)
        if not x: return 'nothing'
        import subprocess as sp, comfy_graph_v0739 as cg
        p = s.plan_record(st, *x)
        if not p.get('workflow_file'): return 'nothing'
        api = cg.to_api_prompt(json.loads((s.root / 'plans' / p['workflow_file']).read_text()))
        out = s.output_dir / f"{p['prefix']}_00001-audio.mp4"
        sp.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(ROOT / 'reference' / 'studio_media' / 'Duo01_take.mp4'), '-map_metadata', '-1', '-vf', 'lutrgb=r=0:g=0:b=0',
                '-c:v', 'libx264', '-c:a', 'copy', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        time.sleep(1.2); s.sync()
    # ---- V0.9.20 / V0.9.21 ----
    import studio_routes_v080 as R
    def a_lines(st):                                   # a dialogue box per person, with how each line is said
        who = rng.sample(['Maya', 'Grandpa'], rng.randint(1, 2))
        lines = [{'who': rng.choice(who + ['Leo']), 'line': rng.choice(['hi', 'you look tired', '', 'long "day" at work', 'x' * 300]),
                  'how': rng.choice([None, 'angry', 'whisper', 'laugh', 'cry', 'bored']), 'strength': rng.choice(['subtle', 'normal', 'strong', None])}
                 for _ in range(rng.randint(0, 4))]
        try: text = R.compose_direction({'text': rng.choice(TEXTS), 'who': who, 'lines': lines}, ['Maya', 'Grandpa'])
        except ValueError: return 'refused'
        s.plan(text, people=who, mode=rng.choice(['next', 'auto']))
    def a_discard(st):
        if not st['shots']: return 'nothing'
        n = rng.choice(list(st['shots'])); sh = st['shots'][n]
        s.discard(n, rng.choice([None] + [q['take'] for q in sh['plans']] + [99]))
    def a_pose(st):                                    # 🎭 movement from YOUR video (or nonsense)
        src = [x['id'] for x in s.pose_sources(st)] + ['orig:nope', 'mot:nope']
        pose = rng.choice([{'source': rng.choice(src), 'strength': rng.choice([0.6, 0.3, 1.0, 2.0, 0.0]), 'start': rng.choice([0, 1.5, 300])}, 'none', None])
        if rng.random() < 0.25:
            s.cover('Maya walks in, then Maya tells Grandpa "I got the job!", then they hug', people=['Maya', 'Grandpa'], pose=pose if isinstance(pose, dict) else None)
        else:
            s.plan(rng.choice(TEXTS), mode=rng.choice(['next', 'auto', 'retake', 'revise']), pose=pose,
                   target_shot=pick(list(st['shots'])) if st['shots'] and rng.random() < 0.3 else None)
    def a_motion(st):
        r = rng.random()
        if r < 0.5: s.add_motion(tmp / 'maya_phone.mp4', name=rng.choice(['me walking', '', 'ünï 🎬']), attest=rng.random() < 0.8)
        elif r < 0.7:
            m = pick([k for k, v in st['motions'].items() if not v.get('removed')] + ['nope'])
            s.remove_motion(m)
        else:                                          # a generated take as a movement video: always refused
            t = pick([t for sh in st['shots'].values() for t in sh['takes'] if not t.get('source')])
            if t: s.add_motion(s.take_path(t), name='a take', attest=True)
    def a_lines_take(st):                              # a take with stick-figure lines in it arrives
        open_ = [(n, t) for n, t in plans(st) if (n, t) not in set(takes(st))]
        x = pick(open_)
        if not x: return 'nothing'
        import subprocess as sp
        out = tmp / 'with_lines.mp4'
        if not out.exists():
            sp.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(ROOT / 'reference' / 'studio_media' / 'Duo01_take.mp4'), '-vf',
                    ','.join(f"drawbox=x={a}:y={b}:w=4:h=230:color={c}:t=fill" for a, b, c in ((300, 420, 'red'), (340, 420, 'lime'), (380, 650, 'blue'))),
                    '-c:a', 'copy', str(out)], check=True)
        p = s.plan_record(st, *x); counter[0] += 1
        deliver_take(s, p, out, counter=counter[0]); s.sync()
    def a_nightcheck(st):
        os.environ['DIRECTOR_CHECK_FAKE'] = str(tmp / 'ck.json'); (tmp / 'ck.json').write_text('{}')
        try:
            r = rng.random()
            if r < 0.3: s.setting(night_check_retry=rng.random() < 0.7)
            elif r < 0.5: s.start_chain(overnight=True)
            elif r < 0.7: a_check(s.state())
            else: s.chain_step('http://x', opener=fake_comfy(sent=SENT))
        finally: os.environ.pop('DIRECTOR_CHECK_FAKE', None)
    def a_action(st):                                  # 📷 action photo / a take's moment for the rewrite
        r = rng.random()
        if r < 0.3: s.add_action_photo(ROOT / 'originals' / rng.choice(['grandpa_original_full.png', 'grandpa_original_upper.png']), attest=rng.random() < 0.8)
        elif r < 0.4:
            a = pick([k for k, v in st['action_photos'].items() if not v.get('removed')] + ['nope']); s.remove_action_photo(a)
        else:
            t = pick([(n, x['take'], x.get('frames') or 124) for n, sh in st['shots'].items() for x in sh['takes']])
            ap = pick([k for k, v in st['action_photos'].items() if not v.get('removed')] +
                      ([f'take:{t[0]}:{t[1]}:{rng.randint(-5, t[2] + 5)}'] if t else []) + ['take:1:1:x', None])
            s.rewrite(rng.choice(TEXTS[:-1]), people=['Maya'], mode=rng.choice(['shot', 'scene']), reply='{"direction": "Maya kneels on her left knee, right arm forward."}',
                      **({'action_photo': ap} if ap else {}))
    def a_render(st): s.render()
    def a_main_source(st):
        o = s.originals(st)
        flat = [x for xs in (o.values() if isinstance(o, dict) else []) for x in (xs if isinstance(xs, list) else [xs])]
        x = pick(flat)
        if x: s.set_main_source(x['owner'], rng.choice([x['source_sha256'], None]))

    acts = [(a_plan, 14), (a_deliver, 12), (a_review, 9), (a_undo, 6), (a_trim, 4), (a_exclude, 4), (a_reorder, 3), (a_more, 3), (a_ab, 3),
            (a_ab_result, 2), (a_angles, 2), (a_retry, 2), (a_edit, 2), (a_story, 2), (a_remember, 3), (a_retire, 2), (a_voice, 1),
            (a_set_voice, 2), (a_remove_ref, 1), (a_extend, 2), (a_setting, 3), (a_add_person, 2), (a_chain, 5), (a_render, 1), (a_main_source, 1),
            (a_cover, 4), (a_generate, 3), (a_frames, 4), (a_long, 2), (a_rewrite, 3), (a_check, 3), (a_night, 4), (a_black, 2),
            (a_lines, 4), (a_discard, 4), (a_pose, 6), (a_motion, 3), (a_lines_take, 2), (a_nightcheck, 4), (a_action, 4)]
    pool = [f for f, w in acts for _ in range(w)]
    t0 = time.time()
    for i in range(steps):
        f = rng.choice(pool); name = f.__name__[2:]
        try:
            f(s.state()); done[name] = done.get(name, 0) + 1
        except sv.StudioError as e:
            refused[name] = refused.get(name, 0) + 1
        except Exception:
            bugs.append((i, name, traceback.format_exc()[-1800:]))
        try:
            st = s.state(); s.summary(); s.timeline(); s.story(st)
            fresh = sv.Studio(s.root, comfy).state()
            if fresh['tail'] != st['tail'] or json.dumps(fresh['shots'], sort_keys=True, default=str) != json.dumps(st['shots'], sort_keys=True, default=str):
                bugs.append((i, name, 'REPLAY_DIFFERS'))
        except Exception:
            bugs.append((i, name + ' -> page', traceback.format_exc()[-1800:]))
        print(f'step {i} {name} {"BUG" if bugs and bugs[-1][0] == i else "ok"} {time.time() - t0:.0f}s', flush=True)
        if bugs and bugs[-1][0] == i: print(bugs[-1][2][-1200:], flush=True)
        if len(bugs) >= 8: break
    print(f'steps {i + 1}  {time.time() - t0:.0f}s  shots {len(s.state()["shots"])}  events {len(s.events())}')
    print('done   ', dict(sorted(done.items()))); print('refused', dict(sorted(refused.items())))
    seen = set()
    for i, n, tb in bugs:
        key = (n, tb.strip().splitlines()[-1] if tb else '')
        if key in seen: continue
        seen.add(key); print(f'\n### BUG at step {i} ({n})\n{tb}')
    print('BUGS', len(bugs)); return len(bugs)

if __name__ == '__main__':
    sys.exit(1 if main(int(sys.argv[1]) if len(sys.argv) > 1 else 300, int(sys.argv[2]) if len(sys.argv) > 2 else 1) else 0)
