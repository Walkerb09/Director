"""📍 V0.9.100 golden staging: fixed positions -> the exact words H3 and Qwen get, and the automatic positions' checks.

The 🛠 Workshop runs this file after every Python change it applies: a change that alters how people are placed in the
prompt (even by one word) fails here, and the Workshop rolls it back. If a change to the wording is MEANT, regenerate
golden_staging.json on purpose (see the bottom of this file) and say so in the README. Pure Python, a second or two."""
import json, sys, unittest
from pathlib import Path
PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG))
import studio_positions_v0945 as pm  # noqa: E402
import studio_layout_v0973 as ly  # noqa: E402
import studio_entrance_v0971 as ent  # noqa: E402
import studio_autoblock_v09100 as ab  # noqa: E402

GOLD = json.loads((Path(__file__).with_name('golden_staging.json')).read_text())
PRO = {'Maya': 'she', 'Grandpa': 'he'}.get
TEXT = 'Maya sits on the bed on the left. Grandpa walks in from the right.'


def produce():
    pm.RELATIONAL = True
    out = {}
    for k, pos in GOLD['cases'].items():
        c = pm.clean(pos, ['Maya', 'Grandpa'])
        out[k] = {'h3': list(pm.for_h3(c, pronoun=PRO)), 'qwen': pm.for_qwen(c, pronoun=PRO), 'rel': ly.words(c['start'], pronoun=PRO)}
    out['enter'] = ent.words([{'who': 'Grandpa', 'from': 'right'}], [{'who': 'Maya', 'x': 0.3, 'y': 0.6}], pronoun=PRO)
    out['from_text'] = pm.from_text(TEXT, ['Maya', 'Grandpa'])
    out['enters_text'] = ent.from_text(TEXT, ['Maya', 'Grandpa'])
    return json.loads(json.dumps(out))


OUTLINE = {'title': 'T', 'shots': [
    {'framing': 'wide', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'beat': 'Maya rushes in waving a letter.', 'lines': []},
    {'framing': 'medium', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'beat': 'She hands it over.', 'lines': [], 'join': 'carry'},
    {'framing': 'two_shot', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'beat': 'They hug.', 'lines': [], 'join': 'cut'}]}


class GoldenStaging(unittest.TestCase):
    def test_words_are_unchanged(self):
        got = produce()
        for k, v in GOLD['expect'].items():
            self.assertEqual(got[k], v, f'the staging words for "{k}" changed')

    def test_automatic_positions_rules(self):
        reply = {'shots': [
            {'n': 1, 'start': [{'who': 'Grandpa', 'side': 'right', 'depth': 'middle', 'posture': 'sitting', 'facing': 'camera', 'on': 'the bench'}],
             'enters': [{'who': 'Maya', 'from': 'back'}],
             'end': [{'who': 'Maya', 'side': 'left', 'depth': 'middle'}, {'who': 'Grandpa', 'side': 'right', 'depth': 'middle', 'posture': 'sitting'}]},
            {'n': 2, 'start': [{'who': 'Maya', 'side': 'center', 'depth': 'front'}, {'who': 'Grandpa', 'side': 'center', 'depth': 'front'}],
             'end': [{'who': 'Maya', 'side': 'center', 'depth': 'middle'}, {'who': 'Grandpa', 'side': 'center', 'depth': 'middle', 'posture': 'standing'}]},
            {'n': 3, 'start': [{'who': 'Maya', 'side': 'right', 'depth': 'middle'}, {'who': 'Grandpa', 'side': 'left', 'depth': 'middle'}]}]}
        no_door = {'Hallway': {'openings': [], 'furniture': [{'what': 'bench', 'side': 'right', 'depth': 'middle'}]}}
        r = ab.check_blocking(json.dumps(reply), OUTLINE, sets=no_door)
        p1, p2, p3 = r['positions'][1], r['positions'][2], r['positions'][3]
        self.assertEqual(p1['enters'], [{'who': 'Maya', 'from': 'left'}], 'no door at the back: in from the side with room')
        g1 = next(x for x in p1['start'] if x['who'] == 'Grandpa'); self.assertEqual((g1['posture'], g1.get('on')), ('sitting', 'the bench'))
        s2 = {x['who']: x for x in p2['start']}
        self.assertEqual((s2['Maya']['x'], s2['Grandpa']['x'], s2['Grandpa']['posture']), (0.3, 0.7, 'sitting'), 'carry: starts where shot 1 ends')
        e2 = sorted(p2['end'], key=lambda x: x['x']); self.assertGreater(e2[1]['x'] - e2[0]['x'], 0.2, 'same spot: moved apart')
        s3 = {x['who']: x for x in p3['start']}
        self.assertLess(s3['Maya']['x'], s3['Grandpa']['x'], 'cut: the sides stay (Maya ends shot 2 on the left)')
        self.assertTrue(any('corrected by the Director' in w for w in r['warnings']))

    def test_measured_opening_picture_wins(self):
        reply = {'shots': [{'n': 1, 'start': [{'who': 'Maya', 'side': 'right', 'depth': 'front'}, {'who': 'Grandpa', 'side': 'left', 'depth': 'back'}]}]}
        out = {'title': 'T', 'shots': [dict(OUTLINE['shots'][0])]}
        r = ab.check_blocking(json.dumps(reply), out, measured={'at': {'Maya': {'x': 0.22, 'y': 0.7}}, 'missing': ['Grandpa']})
        p = r['positions'][1]
        self.assertEqual([(x['who'], x['x'], x['y']) for x in p['start']], [('Maya', 0.22, 0.7)])
        self.assertEqual(p['enters'][0]['who'], 'Grandpa'); self.assertEqual(p['enters'][0]['from'], 'right')

    def test_v09101_not_recognised_is_not_absent(self):
        one = {'title': 'T', 'shots': [dict(OUTLINE['shots'][0])]}
        def run(facing, faces):
            reply = {'shots': [{'n': 1, 'start': [{'who': 'Maya', 'side': 'left', 'depth': 'middle', 'facing': 'camera'},
                                                  {'who': 'Grandpa', 'side': 'right', 'depth': 'back', 'facing': facing}]}]}
            return ab.check_blocking(json.dumps(reply), one, measured={'at': {'Maya': {'x': 0.3, 'y': 0.6}}, 'missing': ['Grandpa'], 'faces': faces})['positions'][1]
        p = run('away', 1)
        self.assertIn('Grandpa', [r['who'] for r in p['start']], 'turned away: not found, still there'); self.assertNotIn('enters', p)
        p = run('camera', 2)
        self.assertIn('Grandpa', [r['who'] for r in p['start']], 'a face matched nobody: maybe him, he stays')
        p = run('camera', 1)
        self.assertEqual(p['enters'][0]['who'], 'Grandpa', 'facing the camera, no unknown face: he really is not there')

    def test_v09101_a_cut_off_reply_keeps_its_complete_shots(self):
        full = json.dumps({'shots': [{'n': 1, 'start': [{'who': 'Maya', 'side': 'left'}, {'who': 'Grandpa', 'side': 'right'}]},
                                     {'n': 2, 'start': [{'who': 'Maya', 'side': 'left'}, {'who': 'Grandpa', 'side': 'right'}]},
                                     {'n': 3, 'start': [{'who': 'Maya', 'side': 'left'}, {'who': 'Grandpa', 'side': 'ri'}]}]})
        r = ab.check_blocking('```json\n' + full[:full.rindex('"ri"')], OUTLINE)
        self.assertEqual(sorted(r['positions']), [1, 2, 3]); self.assertTrue(any('cut off after 2 shot' in w for w in r['warnings']))
        self.assertTrue(any(c['shot'] == 3 for c in r['corrections']) or any('shot 3: the brain left it out' in w for w in r['warnings']))

    def test_v09101_one_movement_from_the_real_start(self):
        one = {'title': 'T', 'shots': [dict(OUTLINE['shots'][0], people=['Maya'])]}
        reply = {'shots': [{'n': 1, 'start': [{'who': 'Maya', 'side': 'far_left'}], 'end': [{'who': 'Maya', 'side': 'far_right'}]}]}
        p = ab.check_blocking(json.dumps(reply), one)['positions'][1]
        self.assertAlmostEqual(p['end'][0]['x'] - p['start'][0]['x'], ab.MAX_WALK, places=3)
        reply = {'shots': [{'n': 1, 'start': [{'who': 'Maya', 'side': 'left'}], 'end': [{'who': 'Maya', 'side': 'center'}]}]}
        r = ab.check_blocking(json.dumps(reply), one, measured={'at': {'Maya': {'x': 0.9, 'y': 0.6}}, 'missing': [], 'faces': 1})
        p = r['positions'][1]
        self.assertEqual(p['start'][0]['x'], 0.9); self.assertGreaterEqual(p['end'][0]['x'], 0.9 - ab.MAX_WALK - 1e-9, 'the end follows the measured start')
        fields = {(c['who'], c['field']) for c in r['corrections']}
        self.assertIn(('Maya', 'start'), fields); self.assertTrue({'shot', 'who', 'field', 'was', 'now', 'why'} <= set(r['corrections'][0]))

    def test_v09101_a_meant_reverse_is_kept_and_many_corrections_raise_a_flag(self):
        reply = {'shots': [{'n': 1, 'start': [{'who': 'Maya', 'side': 'left'}, {'who': 'Grandpa', 'side': 'right'}]},
                           {'n': 2, 'start': [{'who': 'Maya', 'side': 'left'}, {'who': 'Grandpa', 'side': 'right'}]},
                           {'n': 3, 'reverse': True, 'start': [{'who': 'Maya', 'side': 'right'}, {'who': 'Grandpa', 'side': 'left'}]}]}
        p3 = ab.check_blocking(json.dumps(reply), OUTLINE)['positions'][3]
        s3 = {x['who']: x['x'] for x in p3['start']}; self.assertGreater(s3['Maya'], s3['Grandpa'])
        bad = {'shots': [{'n': k, 'start': [{'who': 'Maya', 'side': 'center'}, {'who': 'Grandpa', 'side': 'center'}],
                          'end': [{'who': 'Maya', 'side': 'far_left'}, {'who': 'Grandpa', 'side': 'far_left'}]} for k in (1, 2, 3)]}
        r = ab.check_blocking(json.dumps(bad), OUTLINE)
        self.assertTrue(r['warnings'][0].startswith('⚠ The brain\'s positions needed'))

    def test_v09101_doors_have_a_depth(self):
        f = ab.read_set({'openings': [{'type': 'door', 'side': 'left', 'depth': 'front'}, {'type': 'arch', 'side': 'back'}]})
        self.assertEqual(f['openings'], [{'type': 'door', 'side': 'left', 'depth': 'front'}, {'type': 'arch', 'side': 'back', 'depth': 'back'}])
        self.assertIn('a door on the left (close to the camera)', ab.set_text('Hall', f))

    def test_a_bad_reply_never_breaks_the_film(self):
        for bad in (None, '', 'not json', '{"shots": "x"}', json.dumps({'shots': [{'n': 1, 'start': [{'who': 'Nobody'}]}]})):
            r = ab.check_blocking(bad, OUTLINE)
            self.assertIsInstance(r['positions'], dict)
        r = ab.check_blocking(json.dumps({'shots': [{'n': 1, 'start': [{'who': 'Nobody'}]}]}), OUTLINE)
        self.assertEqual({x['who'] for x in r['positions'][1]['start']}, {'Maya', 'Grandpa'}, 'everyone gets a place')


if __name__ == '__main__':
    if sys.argv[1:] == ['--regenerate']:          # only when a wording change is MEANT
        GOLD['expect'] = produce(); (Path(__file__).with_name('golden_staging.json')).write_text(json.dumps(GOLD, indent=1, ensure_ascii=False))
        print('golden_staging.json regenerated'); sys.exit(0)
    unittest.main()
