"""V0.9.43."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE.parent))
import studio_rewrite_v0913 as rw
import studio_film_v0936 as fm


class LyingDown(unittest.TestCase):
    """Qwen mixed up 'on her back' and 'on her stomach' when it read the director's pictures."""
    def test_every_picture_reading_step_is_told_how_to_tell_face_up_from_face_down(self):
        self.assertIn(rw.LYING_RULE, rw.PICTURE_RULES)
        for k in ('ON THEIR BACK, FACE UP', 'ON THEIR STOMACH, FACE DOWN', 'ON THEIR SIDE', 'Never write only "lying"', "director's words"):
            self.assertIn(k, rw.LYING_RULE)
        with_pic = rw.build_request('Maya rests on the bench.', mode='shot', cast=[{'name': 'Maya', 'pronoun': 'she'}],
                                    pictures=[('START PICTURE (an ORIGINAL photo)', '/x/p.jpg')])
        self.assertIn(rw.LYING_RULE, with_pic['system'])
        no_pic = rw.build_request('Maya rests on the bench.', mode='shot', cast=[{'name': 'Maya', 'pronoun': 'she'}])
        self.assertNotIn(rw.LYING_RULE, no_pic['system'])
        o = {'title': 'T', 'logline': '', 'shots': [{'beat': 'Maya rests.', 'people': ['Maya'], 'place': '', 'framing': 'wide',
                                                   'seconds_planned': 5, 'lines': [], 'direction': 'Maya rests.'}]}
        rs = fm.shot_requests(o, cast=[{'name': 'Maya'}], opens_on={0: ['START PICTURE (an ORIGINAL photo)', '/x/p.jpg']})
        self.assertIn(rw.LYING_RULE, rs[0]['system'])


if __name__ == '__main__':
    unittest.main()


# ---------------------------------------------------------------- 🧠✋ watch Qwen write the film and step in
import json, os, tempfile, types, importlib.util, contextlib, asyncio
import studio_thinking_v0939 as th

END = 7
def enc(t): return [END if t.strip() == '</think>' else 1000 + ord(c) for c in t] if '</think>' not in t else \
    [x for part in t.split('</think>') for x in ([1000 + ord(c) for c in part] + [END])][:-1]

class ThinkLive(unittest.TestCase):
    def run_it(self, controls, budget=50, at=None):
        """controls: {call number: item} put in the queue when that generate call starts (gen stops at once when one waits)."""
        q = []; calls = []
        def poll(): return q.pop(0) if q else None
        def gen(ids, n, stops, sample, seed):
            k = len(calls); calls.append({'sample': sample, 'n': n, 'ids': list(ids)})
            if k in controls: q.append(controls[k]); return [1000 + ord('x')] * 3        # stopped early: a note came in
            return ([1000 + ord('t')] * min(n, 10) + [END]) if sample else [1000 + ord('A')] * 4
        r = th.think_live(gen, [1, 2, 3], think_end_id=END, encode=enc, budget=budget, answer_tokens=20, poll=poll)
        return r, calls

    def test_a_note_goes_into_the_thinking_and_qwen_carries_on(self):
        r, calls = self.run_it({0: {'kind': 'note', 'text': 'Grandpa is sitting the whole scene'}})
        self.assertEqual(r['notes'], ['Grandpa is sitting the whole scene'])
        txt = ''.join(chr(x - 1000) for x in calls[1]['ids'] if x >= 1000)
        self.assertIn('The director has just added a note while I am thinking: "Grandpa is sitting the whole scene"', txt)
        self.assertTrue(calls[1]['sample'], 'it goes on THINKING after the note'); self.assertFalse(calls[2]['sample'])
        self.assertGreaterEqual(calls[1]['n'], th.NOTE_BUDGET); self.assertFalse(r['cut'])

    def test_write_it_now_closes_the_thinking(self):
        r, calls = self.run_it({0: {'kind': 'finish'}})
        self.assertTrue(r['cut']); self.assertEqual(len(calls), 2); self.assertFalse(calls[1]['sample'])
        self.assertIn('give the solution based on the thinking', ''.join(chr(x - 1000) for x in calls[1]['ids'] if x >= 1000))

    def test_a_note_while_it_writes_sends_it_back_to_think(self):
        r, calls = self.run_it({1: {'kind': 'note', 'text': 'one angle only'}})
        self.assertEqual([c['sample'] for c in calls], [True, False, True, False])
        self.assertEqual(r['notes'], ['one angle only'])
        last = ''.join(chr(x - 1000) for x in calls[3]['ids'] if x >= 1000)
        self.assertIn('one angle only', last); self.assertNotIn('AAAA', last, 'the first answer is thrown away')

    def test_write_it_now_while_it_already_writes_does_not_cut_the_answer(self):
        r, calls = self.run_it({1: {'kind': 'finish'}})
        self.assertEqual([c['sample'] for c in calls], [True, False, False], 'the answer is simply continued')
        self.assertEqual(r['ids'][-4:], [1000 + ord('A')] * 4); self.assertFalse(r['cut'])

    def test_a_step_without_thinking_thinks_about_your_note(self):
        r, calls = self.run_it({0: {'kind': 'note', 'text': 'she lies on her back'}}, budget=0)
        self.assertEqual([c['sample'] for c in calls], [False, True, False]); self.assertEqual(r['notes'], ['she lies on her back'])

    def test_notes_reach_every_shot_and_stay_with_the_film(self):
        f = {'shots': [{'beat': 'a'}, {'beat': 'b'}]}
        fm.keep_notes(f, [{'step': 'outline', 'text': 'one angle'}, {'step': 2, 'text': 'he sits'}, {'step': 9, 'text': 'x'}, {'text': ''}])
        self.assertEqual(f['notes'], ['one angle']); self.assertEqual(f['shots'][1]['notes'], ['he sits']); self.assertNotIn('notes', f['shots'][0])
        r = fm.with_notes({'user': 'Write it.'}, ['one angle', 'he sits'])
        self.assertTrue(r['user'].endswith(fm.NOTES_HEAD + '(1) one angle (2) he sits'))
        self.assertEqual(fm.with_notes({'user': 'x'}, []), {'user': 'x'})


sys.path.insert(0, str(HERE))
import test_thinking_v0939 as t39   # noqa: E402
import test_studio_v090 as v90      # noqa: E402

class LiveQwen(t39.FakeQwen):
    """The fake Qwen, streaming its tokens and stopping when the director's note waits (as transformers does)."""
    def generate(self, **x):
        out = super().generate(**x); ids = list(x['input_ids'].rows[0]); new = list(out.rows[0])[len(ids):]
        s = x.get('streamer'); crit = list(x.get('stopping_criteria') or [])
        if s: s.put([ids])
        kept = []
        for tkn in new:
            kept.append(tkn)
            if s: s.put([[tkn]])
            if any(bool(c(t39.T([ids + kept]), None)) for c in crit): break
        if s: s.end()
        return t39.T([ids + kept])

class LiveWorker(v90.Base):
    BRIEF = t39.ThinkingFilmWriter.BRIEF
    run_worker = t39.ThinkingFilmWriter.run_worker
    def run_live(self, req, notes):
        d = Path(tempfile.mkdtemp(dir=self.t)); ctl = d / 'control.json'
        ctl.write_text(json.dumps([{'id': str(k), 'kind': 'note', 'text': n} for k, n in enumerate(notes)]))
        old = t39.FakeQwen
        t39.FakeQwen = LiveQwen
        try: return self.run_worker({**req, 'control': str(ctl), '_poll_s': 0})
        finally: t39.FakeQwen = old

    def test_the_real_worker_takes_your_note_on_the_plan_to_every_shot(self):
        self.s.setting(qwen_model='32b', film_writer='think_all')
        req = self.s.film_request(self.BRIEF, 20)
        LiveQwen.calls = []
        out, log, _t, prog = self.run_live(req, ['Grandpa is sitting the whole scene'])
        self.assertEqual(out['notes'], [{'step': 'outline', 'text': 'Grandpa is sitting the whole scene'}])
        texts = [c['text'] for c in t39.FakeQwen.calls] or [c['text'] for c in LiveQwen.calls]
        shot_calls = [t for t in texts if fm.NOTES_HEAD in t]
        self.assertGreaterEqual(len(shot_calls), 3, 'every shot is written knowing the note on the plan')
        self.assertTrue(prog.get('can_interject')); self.assertTrue(prog.get('live'), 'the page gets the text as it is written')
        self.assertIn('The director has just added a note while I am thinking: "Grandpa is sitting the whole scene"', log.split('===== 1')[0],
                      'the note went into the thinking on the plan, and Qwen thought on after it')
        film = self.s.film_from_reply(req, out)
        self.assertEqual(film['notes'], ['Grandpa is sitting the whole scene'])

    def test_without_thinking_a_note_starts_the_step_again_with_it(self):
        self.s.setting(qwen_model='32b', film_writer='same')
        req = self.s.film_request(self.BRIEF, 20)
        out, _log, _t, prog = self.run_live(req, ['one angle only'])
        self.assertEqual(out['notes'][0], {'step': 'outline', 'text': 'one angle only'})
        self.assertTrue(prog.get('can_interject'))

    def test_the_page_can_send_a_note_to_a_running_film(self):
        from aiohttp import web
        from aiohttp.test_utils import TestServer, TestClient
        import studio_routes_v080 as R
        got = {}
        def fake_run(req, *, control=None, **_k):
            import time
            for _ in range(200):
                if control and Path(control).is_file() and json.loads(Path(control).read_text()): break
                time.sleep(0.05)
            items = json.loads(Path(control).read_text()); got['items'] = items
            return {'model_id': 'Qwen/Qwen3-VL-8B-Instruct', 'outline_reply': json.dumps(v90.MakeAFilm.OUTLINE),
                    'shot_replies': [json.dumps({'direction': v90.MakeAFilm.SHOT2})] * 3,
                    'notes': [{'step': 'outline', 'text': items[0]['text']}]}
        old = fm.run; fm.run = fake_run; os.environ['DIRECTOR_FILM_FAKE'] = '1'
        async def go():
            routes = web.RouteTableDef(); R.register(routes, projects_root=self.s.root.parent, comfy_root=self.t / 'ComfyUI', port_fn=lambda: 1)
            app = web.Application(); app.add_routes(routes)
            async with TestClient(TestServer(app)) as c:
                p = f'/director/api/p/{self.s.root.name}'
                r = await c.post(p + '/film/write', json={'brief': self.BRIEF, 'seconds': 20}); job = (await r.json())['job']
                bad = await c.post(p + '/film/interject', json={'job': 'nope', 'text': 'x'})
                empty = await c.post(p + '/film/interject', json={'job': job, 'text': '  '})
                r2 = await c.post(p + '/film/interject', json={'job': job, 'text': 'Grandpa   is sitting'})
                for _ in range(200):
                    j = await (await c.get(f'/director/api/jobs/{job}')).json()
                    if j['state'] != 'RUNNING': break
                    await asyncio.sleep(0.05)
                late = await c.post(p + '/film/interject', json={'job': job, 'text': 'too late'})
                return bad.status, empty.status, r2.status, j, late.status
        try: bad, empty, sent, j, late = asyncio.run(go())
        finally: fm.run = old; os.environ.pop('DIRECTOR_FILM_FAKE', None)
        self.assertEqual((bad, empty, sent, late), (404, 400, 200, 409))
        self.assertEqual(j['state'], 'DONE', j.get('error')); self.assertEqual(got['items'][0]['text'], 'Grandpa is sitting')
        self.assertEqual(j['result']['notes'], ['Grandpa is sitting'])
