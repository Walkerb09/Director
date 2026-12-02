"""V0.9.106 🔗 automatic 📍 dots (V0.9.100) no longer switch off the continuity line: a shot keeps "Everyone keeps the same
side of the screen…" / where the shot before really ended, as before. Only dots YOU set still mean "start here, not from
the shot before"."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
from studio_fixture import deliver_take  # noqa: E402
Base = v90.Base
POS = {'start': [{'who': 'Maya', 'x': 0.3, 'y': 0.6, 'posture': 'standing', 'facing': 'other'},
                 {'who': 'Grandpa', 'x': 0.7, 'y': 0.6, 'posture': 'standing', 'facing': 'other'}]}


class AutoDotsKeepContinuity(Base):
    def setUp(self):
        super().setUp()
        p = self.s.plan('Maya and Grandpa stand together talking', people=['Maya', 'Grandpa'])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.cut = (self.s.story(self.s.state(), before=2) or [{}])[-1].get('at_cut') or {}

    def plan2(self, auto, join):
        return self.s.plan('Maya keeps talking to Grandpa', people=['Maya', 'Grandpa'], positions=POS,
                           _extra={'film_join': join, **({'auto_positions': True} if auto else {})})

    def test_cut_keeps_the_sides_line(self):
        if len(self.cut.get('left_to_right') or []) < 2: self.skipTest('the fixture take was not measured with two people')
        self.assertIn('same side of the screen', self.plan2(True, 'cut')['continuity'])
        self.assertNotIn('same side of the screen', self.plan2(False, 'cut')['continuity'], 'your own dots: as before')

    def test_carry_keeps_where_it_ended(self):
        if len(self.cut.get('left_to_right') or []) < 2: self.skipTest('the fixture take was not measured with two people')
        c = self.plan2(True, 'carry')['continuity']
        self.assertIn(' on the left and ', c)


if __name__ == '__main__':
    unittest.main()
