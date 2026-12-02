"""V0.9.110 a plan refused for being too long no longer just says so: the Director keeps the prompt it built and what fills it
(your direction, 📍 positions, references, continuity, review notes, the look and rules), the page shows both under the error,
for a single shot and for a film shot that stops."""
import sys, time, json, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import studio_v080 as sv  # noqa: E402

POS = {'start': [{'who': 'Maya', 'x': 0.3, 'y': 0.7, 'posture': 'sitting', 'facing': 'camera', 'on': 'the chair'},
                 {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'standing', 'facing': 'left'}],
       'end': [{'who': 'Maya', 'x': 0.4, 'y': 0.7, 'posture': 'standing', 'facing': 'other'},
               {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'standing', 'facing': 'left'}]}
TEXT = 'Maya stands up and smiles at Grandpa.'


class RefusedShowsWhy(v90.Base):
    def test_refusal_keeps_the_prompt_and_its_parts(self):
        self.assertIsNone(self.s.last_refused())
        old = sv.MAX_PROMPT; sv.MAX_PROMPT = 1500
        try:
            with self.assertRaisesRegex(sv.StudioError, 'TOO_LONG_FOR_ONE_SHOT.*🔎'):
                self.s.plan(TEXT, people=['Maya', 'Grandpa'], positions=POS, mode='next')
        finally: sv.MAX_PROMPT = old
        r = self.s.last_refused()
        self.assertEqual(r['limit'], 1500); self.assertGreater(r['size'], 1500); self.assertEqual(len(r['prompt']), r['size'])
        labels = dict(r['parts'])
        for want in ('your direction', '📍 positions (start / end / who comes in)', 'references and the people in them', 'the look, camera and rules'):
            self.assertIn(want, labels)
        self.assertEqual(labels['your direction'], len(TEXT))
        self.assertLessEqual(sum(labels.values()), r['size'])
        self.assertEqual([n for _, n in r['parts']], sorted((n for _, n in r['parts']), reverse=True), 'biggest first')

    def test_old_refusals_are_not_shown(self):
        (self.s.root / 'last_refused.json').write_text(json.dumps({'at': time.time() - 3600, 'size': 9, 'limit': 1, 'parts': [], 'prompt': 'x'}))
        self.assertIsNone(self.s.last_refused())

    def test_a_plan_that_fits_keeps_nothing(self):
        self.s.plan(TEXT, people=['Maya', 'Grandpa'], positions=POS, mode='next')
        self.assertFalse((self.s.root / 'last_refused.json').exists())

    def test_parts_of_lessons_and_continuity(self):
        prompt = 'Look words here. ' * 20 + 'The light stays warm from the last shot. Maya never looks at the lens. ' + TEXT
        parts = dict(sv.Studio.prompt_parts(prompt, TEXT, None, 'The light stays warm from the last shot.', {'avoid': ['Maya never looks at the lens.']}))
        self.assertEqual(parts['continuity from the shots before'], len('The light stays warm from the last shot.'))
        self.assertEqual(parts['your review notes (lessons)'], len('Maya never looks at the lens.'))
        self.assertEqual(parts['your direction'], len(TEXT))


class RewordedShotIsBuiltOnce(v90.Base):
    """✎ a shot re-planned from new wording (an edited film shot, ✎ Edit) carries the scene ONCE: no old action, line or emotion."""
    OLD = 'Maya looks at Grandpa and says "I need to go."'
    NEW = 'Maya leaves the room without a word.'

    def _first(self):
        return self.s.plan(self.OLD, mode='next', people=['Maya', 'Grandpa'], emotions={'Maya': ('smile', 'normal')})

    def test_new_words_replace_the_old_take(self):
        a = self._first(); self.assertIn('I need to go', a['prompt'])
        b = self.s.plan(self.NEW, mode='retake', target_shot=a['shot'], people=['Maya', 'Grandpa'], new_words=True)
        self.assertEqual(b['shot'], a['shot'], 'the same shot, a new take')
        self.assertNotIn('I need to go', b['prompt']); self.assertNotIn('looks at Grandpa', b['prompt'])
        self.assertIn('leaves the room', b['prompt'])
        spec = self.s.plan_record(self.s.state(), b['shot'], b['take'])['spec']
        self.assertFalse(spec.get('emotion')); self.assertEqual(spec.get('dialogue'), [])
        self.assertLess(len(b['prompt']), len(a['prompt']) + 200)

    def test_a_plain_retake_still_adds(self):
        a = self._first()
        b = self.s.plan('She smiles a little more.', mode='retake', target_shot=a['shot'], people=['Maya', 'Grandpa'])
        self.assertIn('I need to go', b['prompt'], 'a small addition keeps the shot it adds to')

    def test_film_and_page_send_it(self):
        self.assertIn("mode='retake' if again else 'next', target_shot=again, new_words=bool(again)", (ROOT / 'studio_v080.py').read_text())
        self.assertIn("body.new_words=true", (ROOT / 'web' / 'index.html').read_text())
        self.assertIn("{'new_words': True} if b.get('new_words')", (ROOT / 'studio_routes_v080.py').read_text())


class OnDetails(unittest.TestCase):
    def test_describing_words_keep_their_own_preposition(self):
        import studio_positions_v0945 as pm
        self.assertEqual(pm._on("pressed against the chair's right side", 'standing'), "pressed against the chair's right side")
        self.assertEqual(pm._on('crouched by the door', 'crouching'), 'crouched by the door')
        self.assertEqual(pm._on('pressed hard against the wall', 'standing'), 'pressed hard against the wall')
        self.assertEqual(pm._on('the bed', 'sitting'), 'on the bed')
        self.assertEqual(pm._on('living room couch', 'sitting'), 'on living room couch')
        self.assertEqual(pm._on('folding chair by the window', 'sitting'), 'on folding chair by the window')
        self.assertEqual(pm._on('the door', 'leaning'), 'against the door')


class PageAndRoute(unittest.TestCase):
    def test_route(self):
        t = (ROOT / 'studio_routes_v080.py').read_text()
        self.assertIn("@routes.get('/director/api/p/{slug}/last_refused')", t)

    def test_page_shows_it_for_shots_and_films(self):
        h = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('async function showRefused(box)', h)
        self.assertIn("if(/TOO_LONG/.test(e.message)) showRefused($('#planOut'))", h)
        self.assertIn("if(/TOO_LONG/.test(r.stopped.why||'')) showRefused($('#filmOut'))", h)
        self.assertIn('The full prompt it built', h)


if __name__ == '__main__':
    unittest.main()
