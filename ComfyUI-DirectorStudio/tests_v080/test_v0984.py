"""V0.9.84 🧵 the continuity supervisor: after Qwen writes each film shot, a second Qwen pass with only the film's facts in
mind reads it and says what it drops or contradicts; the writer then writes that shot again with those notes (once), before
anything is rendered. Words only between them (Clean Chain)."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_film_v0936 as fm

OUTLINE = {'title': 'The Letter', 'logline': 'Maya tells Grandpa she got in.', 'keep': ['it is raining outside', 'Maya wears a red coat'],
           'shots': [
               {'seconds': 5, 'framing': 'wide', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'beat': 'Maya rushes in waving an envelope.',
                'after': 'Maya holds the envelope in her right hand'},
               {'seconds': 6, 'framing': 'close up', 'people': ['Maya'], 'place': 'Hallway', 'beat': 'Maya stops in front of Grandpa, breathless.',
                'after': 'Maya has handed Grandpa the envelope'},
               {'seconds': 4, 'framing': 'close up', 'people': ['Grandpa'], 'place': 'Hallway', 'beat': 'Grandpa reads the letter and cries.',
                'after': 'Grandpa holds the open letter'}]}
CAST = [{'name': 'Maya', 'pronoun': 'she'}, {'name': 'Grandpa', 'pronoun': 'he'}]


def requests():
    o = fm.check_outline(json.dumps(OUTLINE), names=['Maya', 'Grandpa'], places=['Hallway'], total=15)
    return fm.shot_requests(o, cast=CAST, model='m')


class TheFacts(unittest.TestCase):
    def test_every_shot_carries_the_facts_it_must_keep(self):
        rs = requests()
        f3 = rs[2]['facts']
        self.assertEqual(f3['keep'][:2], ['it is raining outside', 'Maya wears a red coat'])
        self.assertTrue(any('holds the envelope in her right hand' in x for x in f3['ledger']))      # set up two shots before
        self.assertIn('handed Grandpa the envelope', f3['now'])                                     # how the shot before ends
        self.assertIn('open letter', f3['ends']); self.assertEqual(f3['people'], ['Grandpa'])
        self.assertTrue(fm.has_facts(rs[0]['facts']))                     # the first shot still has the lasting facts

    def test_the_supervisor_sees_the_facts_and_the_text_but_no_pictures(self):
        r = requests()[2]
        q = fm.supervise_request(r, 'Grandpa smiles in the sunshine, holding a phone.')
        self.assertIn('it is raining outside', q['user']); self.assertIn('handed Grandpa the envelope', q['user'])
        self.assertIn('holding a phone', q['user']); self.assertIn('continuity supervisor', q['system'])
        self.assertNotIn('images', q); self.assertLessEqual(q['max_new_tokens'], 600)

    def test_reading_its_answer(self):
        self.assertEqual(fm.check_supervision('{"ok": true, "problems": []}'), {'ok': True, 'problems': []})
        got = fm.check_supervision('Sure. {"ok": false, "problems": ["It says sunshine, but it is raining: write rain on the window."]}')
        self.assertFalse(got['ok']); self.assertIn('raining', got['problems'][0])
        self.assertTrue(fm.check_supervision('no json here')['ok'])          # unreadable: the shot is kept as written


class TheLoop(unittest.TestCase):
    def run_it(self, answers):
        asked = []
        def ask(req):
            asked.append(req)
            return answers.pop(0)
        result = {}
        r = {**requests()[2], '_step': 3}
        out = fm.supervise(ask, r, 'Grandpa smiles in the sunshine, holding a phone.', result)
        return out, asked, result

    def test_a_dropped_fact_goes_back_to_the_writer_once(self):
        out, asked, result = self.run_it(['{"ok": false, "problems": ["It says sunshine but it is raining", "He should hold the letter, not a phone"]}',
                                          'Rain streaks the window. Grandpa unfolds the letter and his eyes fill with tears.'])
        self.assertEqual(len(asked), 2)
        self.assertIn('🧵 Continuity supervisor: It says sunshine but it is raining', asked[1]['user'])   # the writer's own request + the notes
        self.assertEqual(asked[1]['system'], requests()[2]['system'])
        self.assertIn('Rain streaks', out)
        self.assertEqual(result['supervisor'], [{'step': 3, 'ok': False, 'problems': ['It says sunshine but it is raining',
                                                 'He should hold the letter, not a phone'], 'rewritten': True}])

    def test_a_clean_shot_is_kept_as_written(self):
        out, asked, result = self.run_it(['{"ok": true, "problems": []}'])
        self.assertEqual(len(asked), 1); self.assertIn('holding a phone', out); self.assertEqual(result['supervisor'], [{'step': 3, 'ok': True}])

    def test_a_failing_supervisor_never_loses_the_shot(self):
        def ask(req): raise RuntimeError('CUDA out of memory')
        result = {}
        out = fm.supervise(ask, {**requests()[2], '_step': 3}, 'as written', result)
        self.assertEqual(out, 'as written'); self.assertIn('error', result['supervisor'][0])

    def test_an_empty_rewrite_keeps_the_first_text(self):
        out, asked, result = self.run_it(['{"ok": false, "problems": ["x"]}', ''])
        self.assertEqual(out, 'Grandpa smiles in the sunshine, holding a phone.'); self.assertFalse(result['supervisor'][0]['rewritten'])

    def test_what_it_caught_is_said_on_the_film(self):
        w = fm.supervisor_warnings([{'step': 3, 'ok': False, 'problems': ['It says sunshine but it is raining'], 'rewritten': True}, {'step': 1, 'ok': True}])
        self.assertEqual(len(w), 1); self.assertIn('caught shot 3', w[0]); self.assertIn('wrote it again', w[0])
        self.assertIn('nothing dropped', fm.supervisor_warnings([{'step': 1, 'ok': True}, {'step': 2, 'ok': True}])[0])


class InTheStudio(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE
    def test_on_by_default_and_a_setting_turns_it_off(self):
        req = self.s.film_request('Maya tells Grandpa she got into college.', 20)
        self.assertTrue(req['supervisor'])
        self.s.setting(film_supervisor=False)
        self.assertFalse(self.s.film_request('Maya tells Grandpa she got into college.', 20)['supervisor'])

    def test_the_film_card_says_what_it_caught(self):
        req = self.s.film_request('Maya tells Grandpa she got into college.', 20)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'm',
                                         'shot_replies': [json.dumps({'direction': v90.MakeAFilm.SHOT2})] * 3,
                                         'supervisor': [{'step': 2, 'ok': False, 'problems': ['the envelope vanished'], 'rewritten': True}]})
        self.assertTrue(any('caught shot 2' in w and 'envelope vanished' in w for w in f['warnings']))

    def test_a_rewrite_asks_for_it_too_and_marks_the_shot(self):
        req = self.s.film_request('Maya tells Grandpa she got into college.', 20)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'm',
                                         'shot_replies': [json.dumps({'direction': v90.MakeAFilm.SHOT2})] * 3})
        rq = self.s.film_rewrite_request(f, [2])
        self.assertTrue(rq['supervisor']); self.assertIn('facts', rq['shots_only'][0])
        g = self.s.film_rewrite_apply(f, rq, {'shot_replies': [json.dumps({'direction': v90.MakeAFilm.SHOT2})],
                                              'supervisor': [{'step': 2, 'ok': False, 'problems': ['the envelope vanished'], 'rewritten': True}]})
        self.assertTrue(any('caught shot 2' in w for w in g['shots'][1].get('warnings') or []))


if __name__ == '__main__':
    unittest.main()
