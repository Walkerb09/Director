"""V0.9.108 a shot's direction is never read as an edit of the movie: "She pulls him tighter… After 10 seconds… the cut on his
cheek" came back as "That reads as 'Tighten the cut by 240 frames'" and wasn't planned. Edit instructions are short."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import director_intent_v0739 as di  # noqa: E402

DIRECTIONS = [
    "She pulls him tighter into the hug and the camera holds on them. After 10 seconds she lets go and smiles at the cut on his cheek.",
    "Dyana sits in the director's chair, legs uncrossed. She looks at the camera and says the edit is done, then smiles for 10 seconds.",
    "Maya walks to the window, then turns back toward Grandpa and they both laugh as she shows him the trim on her new jacket.",
]
EDITS = {"tighten the cut by 6 frames": ('NUDGE_ENTRY', 6), "trim shot 2 by half a second": ('NUDGE_ENTRY', 12),
         "loosen the cut on shot 3": ('NUDGE_ENTRY', None), "render the film": ('RENDER', None)}


class DirectionsAreNotEdits(unittest.TestCase):
    def test_directions_are_shots(self):
        for s in DIRECTIONS:
            d = di.interpret(s, {})
            self.assertNotEqual(d.get('action'), 'EDIT', s)

    def test_short_edit_instructions_still_work(self):
        for s, (op, delta) in EDITS.items():
            d = di.interpret(s, {})
            self.assertEqual((d.get('action'), d['edit']['op']), ('EDIT', op), s)
            if delta is not None: self.assertEqual(d['edit']['delta'], delta)


if __name__ == '__main__':
    unittest.main()
