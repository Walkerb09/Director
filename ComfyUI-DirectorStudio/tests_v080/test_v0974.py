"""V0.9.74 🧵 film continuity that lasts the whole film: a long film slowly forgot its own details, because each shot heard only
the last 8 shots (110 characters each) and the "after" of the shot just before. Now every shot hears the film's lasting facts
("keep"), every fact set up so far in order, and the whole story so far; a continued part carries the earlier part's facts;
a plan that thins out toward the end is pointed out."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import studio_film_v0936 as fm

CAST = [{'name': 'Maya', 'pronoun': 'she'}, {'name': 'Grandpa', 'pronoun': 'he'}]


def outline(n=12, keep=None, thin_from=None):
    shots = []
    for i in range(n):
        thin = thin_from is not None and i >= thin_from
        shots.append({'seconds': 5, 'framing': ['wide', 'medium', 'close_up'][i % 3], 'people': ['Maya', 'Grandpa'], 'place': '',
                      'beat': ('Maya talks.' if thin else f'Shot {i + 1}: Maya and Grandpa talk about the old photo album while the rain keeps falling outside, beat {i + 1}.'),
                      'lines': [], **({'join': 'cut'} if i else {}),
                      **({} if thin else {'after': ('Maya holds the red letter; the window is open' if i == 1 else f'they are by the table after beat {i + 1}')})})
    return json.dumps({'title': 'Rain', 'logline': 'Maya finds a letter.', **({'keep': keep} if keep is not None else {}), 'shots': shots})


class Plan(unittest.TestCase):
    def test_the_plan_asks_for_lasting_facts(self):
        r = fm.outline_request('Maya finds an old letter from her grandmother on a rainy evening.', 60, cast=CAST, places=[])
        self.assertIn('"keep" (once, for the whole film)', r['system']); self.assertIn('"keep": ["<a fact true throughout the film>"]', r['system'])
        self.assertIn('The last shots of the film get as much', r['system']); self.assertIn('never how anyone looks', r['system'])

    def test_keep_is_read_and_cleaned(self):
        o = fm.check_outline(outline(keep=['It is raining outside', ' "the window is open" ', 'it is raining outside', 'x']), names=['Maya', 'Grandpa'], places=[], total=60)
        self.assertEqual(o['keep'], ['It is raining outside', 'the window is open'])
        self.assertEqual(fm.keep_of('evening light; a red letter'), ['evening light', 'a red letter'])
        self.assertNotIn('keep', fm.check_outline(outline(), names=['Maya', 'Grandpa'], places=[], total=60), 'an old-style plan works as before')
        film = fm.assemble(o, [], names=['Maya', 'Grandpa']); self.assertEqual(film['keep'], o['keep'])


class EveryShotRemembers(unittest.TestCase):
    def setUp(self):
        self.o = fm.check_outline(outline(12, keep=['It is raining outside']), names=['Maya', 'Grandpa'], places=[], total=60)
        self.reqs = fm.shot_requests(self.o, cast=CAST)

    def test_a_late_shot_still_hears_what_was_set_up_early(self):
        late = json.dumps(self.reqs[11])
        self.assertIn('TRUE THROUGHOUT THE FILM', late); self.assertIn('It is raining outside', late)
        self.assertIn('(after shot 2) Maya holds the red letter; the window is open', late, 'a fact from shot 2 reaches shot 12')
        self.assertIn('(1) Shot 1:', late, 'the story so far starts at shot 1, not 8 shots back')
        self.assertIn('a later line replaces an earlier one', late)

    def test_no_ledger_where_there_is_nothing_yet(self):
        first, second = json.dumps(self.reqs[0]), json.dumps(self.reqs[1])
        self.assertNotIn('SET UP SO FAR', first); self.assertNotIn('SET UP SO FAR', second, "shot 2 has the shot before's facts as WHERE THINGS STAND")
        self.assertIn('TRUE THROUGHOUT THE FILM', first)

    def test_long_films_stay_within_bounds(self):
        o = fm.check_outline(outline(48), names=['Maya', 'Grandpa'], places=[], total=300)
        led = fm.ledger(o['shots'], 47); story = fm.story_so_far(o['shots'], 46)
        self.assertLessEqual(len(led), fm.LEDGER_CHARS + 200); self.assertIn('earliest are folded away', led)
        self.assertLessEqual(len(story), fm.STORY_CHARS + 60); self.assertIn('earlier)', story)

    def test_rewrites_hear_it_too(self):
        film = fm.assemble(self.o, [], names=['Maya', 'Grandpa'])
        nums, reqs = fm.rewrite_requests(film, [12], cast=CAST)
        t = json.dumps(reqs[0]); self.assertIn('It is raining outside', t); self.assertIn('(after shot 2)', t)


class PartsAndThinPlans(unittest.TestCase):
    def test_a_continued_part_carries_the_facts(self):
        base = fm.assemble(fm.check_outline(outline(6, keep=['It is raining outside']), names=['Maya', 'Grandpa'], places=[], total=30), [], names=['Maya', 'Grandpa'])
        c = fm.carried_of(base)
        self.assertEqual(c['keep'], ['It is raining outside']); self.assertEqual(c['facts'][0]['after'], 'they are by the table after beat 1')
        part = fm.check_outline(outline(3), names=['Maya', 'Grandpa'], places=[], total=15)
        t = json.dumps(fm.shot_requests(part, cast=CAST, carried=c)[0])
        self.assertIn('(after part 1, shot 2) Maya holds the red letter', t); self.assertIn('It is raining outside', t)
        so = fm.so_far_text(base)
        self.assertIn('TRUE THROUGHOUT SO FAR: It is raining outside.', so); self.assertIn('TRUE AT THE END SO FAR:', so)

    def test_a_plan_that_thins_out_is_pointed_out(self):
        film = fm.assemble(fm.check_outline(outline(10, thin_from=7), names=['Maya', 'Grandpa'], places=[], total=50), [], names=['Maya', 'Grandpa'])
        w = fm.thin_warnings(film); self.assertEqual(len(w), 1); self.assertIn('shots 8, 9, 10', w[0])
        full = fm.assemble(fm.check_outline(outline(10), names=['Maya', 'Grandpa'], places=[], total=50), [], names=['Maya', 'Grandpa'])
        self.assertEqual(fm.thin_warnings(full), [])


if __name__ == '__main__':
    unittest.main()
