"""V0.9.41 🎬 a person the shot's beat names is IN the shot: Qwen's plan often lists only the focus person ("people": ["Maya"])
for "Maya hands Grandpa the letter", which left Grandpa out of the shot writer, H3's references and the 🔍 check."""
import json, sys, unittest
from pathlib import Path
PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG))
import studio_film_v0936 as fm

NAMES = ['Maya', 'Grandpa Joe', 'Bob']
def plan(*shots): return json.dumps({'title': 'T', 'shots': [{'seconds': 5, 'place': '', 'lines': [], **s} for s in shots]})

class PeopleTheBeatNames(unittest.TestCase):
    def test_who_the_beat_names(self):
        self.assertEqual(fm.named_in('Maya hands Grandpa the letter.', NAMES), ['Maya', 'Grandpa Joe'], 'a first name only one person has')
        self.assertEqual(fm.named_in('Grandpa Joe smiles at maya', NAMES), ['Grandpa Joe', 'Maya'], 'in the order they appear, any case')
        self.assertEqual(fm.named_in('Maya says, "Bob called."', NAMES), ['Maya'], 'a name inside a spoken line is not on screen')
        self.assertEqual(fm.named_in('Mayan ruins; Bobby waves', NAMES), [], 'whole words only')
        self.assertEqual(fm.named_in('Grandpa smiles', ['Grandpa Joe', 'Grandpa Al']), [], 'a first name two people share is not guessed')

    def test_the_plan_gets_the_person_it_left_out(self):
        o = fm.check_outline(plan(dict(framing='medium', people=['Maya'], beat='Maya hands Grandpa the letter and watches him read it.'),
                                  dict(framing='over_shoulder', people=['Grandpa Joe'], beat='Over Maya, Grandpa Joe unfolds the letter.'),
                                  dict(framing='wide', people=['Maya', 'Grandpa Joe'], beat='Maya and Grandpa Joe hug while Bob watches from the door.'),
                                  dict(framing='close_up', people=['Maya'], beat='Maya waits in front of Grandpa, biting her lip.')),
                             names=NAMES, places=[], total=20)
        p = [s['people'] for s in o['shots']]
        self.assertEqual(p[0], ['Maya', 'Grandpa Joe']); self.assertEqual(p[1], ['Grandpa Joe', 'Maya'], 'the listed person stays the focus')
        self.assertEqual(p[2], ['Maya', 'Grandpa Joe'], 'H3 handles two people: a third named one is not added')
        self.assertEqual(p[3], ['Maya'], 'a close-up is one face: the other person is not pulled in')
        w = [x for x in o['warnings'] if 'were added' in x]
        self.assertEqual(len(w), 1); self.assertIn('shot 1 (Grandpa Joe)', w[0]); self.assertIn('shot 2 (Maya)', w[0])

    def test_the_shot_writer_is_given_both(self):
        o = fm.check_outline(plan(dict(framing='medium', people=['Maya'], beat='Maya hands Grandpa the letter.')), names=NAMES, places=[], total=5)
        reqs = fm.shot_requests(o, cast=[{'name': n} for n in NAMES])
        self.assertIn('Grandpa Joe', reqs[0]['user'] + reqs[0]['system'])

    def test_whoever_is_in_the_room_stays_in_the_shot(self):
        """Qwen lists who ACTS ("Maya paces"): whoever else is in the room stays in the shot until a beat has them walk out."""
        o = fm.check_outline(plan(dict(framing='wide', people=['Maya', 'Grandpa Joe'], place='Kitchen', beat='Maya and Grandpa Joe sit at the table.'),
                                  dict(framing='medium', people=['Maya'], place='Kitchen', beat='Maya paces by the window.'),
                                  dict(framing='close_up', people=['Maya'], place='Kitchen', beat='Maya bites her lip.'),
                                  dict(framing='medium', people=['Grandpa Joe'], place='Kitchen', beat='Grandpa Joe stands up and walks out of the room.'),
                                  dict(framing='medium', people=['Maya'], place='Kitchen', beat='Maya sighs and sits down again.'),
                                  dict(framing='medium', people=['Bob'], place='Hallway', beat='Bob waits by the door.')),
                             names=NAMES, places=['Kitchen', 'Hallway'], total=30)
        p = [s['people'] for s in o['shots']]
        self.assertEqual(p[1], ['Maya', 'Grandpa Joe'], 'Grandpa is still at the table while Maya paces')
        self.assertEqual(p[2], ['Maya'], 'a close-up is one face')
        self.assertEqual(p[3], ['Grandpa Joe', 'Maya'], 'Maya is still in the room as he gets up')
        self.assertEqual(p[4], ['Maya'], 'he walked out in the shot before: he is gone')
        self.assertEqual(p[5], ['Bob'], 'a new place is a new scene')
        self.assertEqual(fm.leaves_in('Grandpa Joe smiles. Then Maya storms out, "Bye Bob!"', NAMES), ['Maya'])

    def test_the_planner_is_told_reactions_stay_in_the_shot(self):
        r = fm.outline_request('Maya tells Grandpa she got into college.', 30, cast=[{'name': n} for n in NAMES], places=[])
        self.assertIn('A REACTION PLAYS IN THE SAME SHOT', r['system']); self.assertIn('Never plan a shot that is only someone reacting', r['system'])
        self.assertNotIn('a shot of the listener reacting often follows', r['system'])
        self.assertIn('"people" lists EVERYONE on screen, including whoever watches', r['system'])
        import studio_thinking_v0939 as th
        self.assertIn('no shot that is only someone reacting', th.check_for('outline'))

    def test_a_plan_that_already_lists_everyone_is_unchanged(self):
        o = fm.check_outline(plan(dict(framing='two_shot', people=['Maya', 'Grandpa Joe'], beat='Maya and Grandpa Joe laugh.')), names=NAMES, places=[], total=5)
        self.assertEqual(o['shots'][0]['people'], ['Maya', 'Grandpa Joe']); self.assertNotIn('people_added', o['shots'][0])
        self.assertFalse([x for x in o['warnings'] if 'were added' in x])

if __name__ == '__main__': unittest.main()
