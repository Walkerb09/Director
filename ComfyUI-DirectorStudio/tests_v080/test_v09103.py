"""V0.9.103 📝 notes for the film writer written BEFORE it starts: they go with the plan, the 📍 positions and every shot
(and later ✍ rewrites), on Qwen and on the online writer alike. The real film worker runs against the fake online brain."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_v09100 as t100  # noqa: E402
sv = t100.sv
PKG = Path(__file__).resolve().parents[1]
import studio_film_v0936 as fm  # noqa: E402
import director_intent_v0739 as di  # noqa: E402

NOTES = '- Maya faces the camera the whole time\n\n2) Keep every shot in the hallway\n• End on a laugh, not a hug'


class UpfrontNotes(t100.AutoPositions):
    def test_the_box_becomes_clean_notes(self):
        self.assertEqual(fm.clean_upfront(NOTES), ['Maya faces the camera the whole time', 'Keep every shot in the hallway', 'End on a laugh, not a hug'])
        self.assertEqual(len(fm.clean_upfront('\n'.join(f'note {k}' for k in range(30)))), fm.MAX_UPFRONT)
        with self.assertRaisesRegex(ValueError, 'FILM_NOTE_REFUSED_CLEAN_CHAIN'):
            fm.clean_upfront('use the last frame of the previous video as the start', forbidden=di.FORBIDDEN_VISUAL_SIMPLE)
        with self.assertRaisesRegex(sv.StudioError, 'FILM_NOTE_REFUSED_CLEAN_CHAIN'):
            self.s.film_request('Maya tells Grandpa she got into college.', 24, notes='match the last frame of the previous video exactly')
        self.assertNotIn('upfront_notes', self.s.film_request('Maya tells Grandpa she got into college.', 24, notes='  \n '))

    def test_every_step_gets_them_from_the_start(self):
        self.s.setting(film_brain='deepseek')
        req = self.s.film_request('Maya tells Grandpa she got into college; he hugs her.', 24, pictures_dir=tempfile.mkdtemp(dir=self.t), notes=NOTES)
        self.assertIn(fm.UPFRONT_HEAD, req['outline']['user']); self.assertIn('(1) Maya faces the camera the whole time', req['outline']['user'])
        out = self.run_worker(req)
        sent = t100.SEEN
        plan = next(u for u in sent if 'Plan the film now' in u); blk = next(u for u in sent if 'Write the blocking' in u)
        shots = [u for u in sent[sent.index(blk) + 1:]]
        for u in [plan, blk] + shots: self.assertIn('Keep every shot in the hallway', u)
        film = self.s.film_from_reply(req, out)
        self.assertEqual(film['notes'][:3], fm.clean_upfront(NOTES))
        _, reqs = fm.rewrite_requests(film, [2], cast=[{'name': 'Maya'}, {'name': 'Grandpa'}])
        self.assertIn('End on a laugh, not a hug', reqs[0]['user'], '✍ a rewrite follows them too')

    def test_page_and_route(self):
        html = (PKG / 'web' / 'index.html').read_text()
        for x in ('id="filmNotes"', "notes:(($('#filmNotes')", 'director:filmNotes:'): self.assertIn(x, html)
        routes = (PKG / 'studio_routes_v080.py').read_text()
        self.assertEqual(routes.count('notes=notes'), 3)          # the check now, and both requests in the job

    # the inherited V0.9.100 tests are not run again here
    test_the_whole_film_is_placed_and_checked_before_shots_are_written = None
    test_the_blocking_thinks_with_the_plan = None
    test_planned_shots_know_their_dots_are_automatic_until_you_move_one = None
    test_off_in_settings_and_a_bad_answer_never_breaks_the_film = None
    test_rooms_are_read_once_by_qwen_and_kept = None
    test_online_brain_gets_rooms_read_by_qwen_first = None
    test_pause_after_the_first_shot = None
    test_page_and_workshop = None


if __name__ == '__main__':
    unittest.main()
