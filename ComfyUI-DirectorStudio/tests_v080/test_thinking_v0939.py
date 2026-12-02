"""V0.9.39 🧠 the 32B Thinking film writer: thinking while the film is written (the GPU is free then), never during generation.
The real model needs a GPU; here a fake torch / transformers / Qwen stands in so the worker's own code runs end to end."""
import contextlib, importlib.util, json, os, sys, tempfile, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
Base, sv = v90.Base, v90.sv

PKG = Path(__file__).resolve().parents[1]
THINK_END, EOS = 7, 2

def enc(text):
    out, t = [], str(text)
    while t:
        if t.startswith('</think>'): out.append(THINK_END); t = t[8:]
        else: out.append(1000 + ord(t[0])); t = t[1:]
    return out

def dec(ids, skip=True):
    s = ''
    for i in ids:
        if i == THINK_END: s += '' if skip else '</think>'          # like a tokenizer that drops it as a special token
        elif i >= 1000: s += chr(i - 1000)
    return s

class Row(list):
    def __getitem__(self, k):
        r = list.__getitem__(self, k); return Row(r) if isinstance(k, slice) else r
    def tolist(self): return list(self)

class T:
    def __init__(self, rows, dtype='long'): self.rows = [Row(r) for r in rows]; self.dtype = dtype; self.device = 'cuda:0'
    @property
    def shape(self): return (len(self.rows), len(self.rows[0]))
    def dim(self): return 2
    def __getitem__(self, i): return self.rows[i]
    def to(self, *_a, **_k): return self

class Batch(dict):
    def to(self, *_a, **_k): return self

def fake_torch():
    t = types.ModuleType('torch'); t.bfloat16 = 'bf16'; t.seeds = []
    t.cuda = types.SimpleNamespace(is_available=lambda: True)
    t.inference_mode = contextlib.nullcontext
    t.tensor = lambda rows, device=None: T(rows)
    t.ones_like = lambda x: T([[1] * len(r) for r in x.rows])
    t.zeros = lambda shape, dtype=None, device=None: T([[0] * shape[1]], dtype)
    t.cat = lambda xs, dim=-1: T([sum((list(x.rows[0]) for x in xs), [])])
    t.manual_seed = lambda s: t.seeds.append(s)
    return t

class FakeQwen:
    """Thinks THOUGHT tokens (then '</think>' if it fits), then answers: the shot list for the plan, else one shot."""
    THOUGHT = 120
    calls = []
    def __init__(self): self.generation_config = types.SimpleNamespace(eos_token_id=[EOS]); self.device = 'cuda:0'
    @classmethod
    def from_pretrained(cls, *_a, **_k): return cls()
    def eval(self): return self
    def generate(self, **x):
        ids = list(x['input_ids'].rows[0])
        for k, v in x.items():
            if isinstance(v, T) and k != 'input_ids': assert len(v.rows[0]) == len(ids), f'{k} is as long as the input'
        stop = set(x.get('eos_token_id') or [EOS]); text = dec(ids, skip=False)
        FakeQwen.calls.append({'sample': x.get('do_sample'), 'max': x['max_new_tokens'], 'thinking': THINK_END in stop, 'text': text})
        if THINK_END in stop:                                         # thinking: the reasoning, then '</think>'
            new = enc(('Who is where? ' * 100)[:self.THOUGHT]) + [THINK_END]
        elif 'Plan the film now' in text:
            new = enc('\n\n' + json.dumps(v90.MakeAFilm.OUTLINE)) + [EOS]
        else:
            new = enc(json.dumps({'direction': v90.MakeAFilm.SHOT2})) + [EOS]
        out = []
        for tkn in new[:x['max_new_tokens']]:
            out.append(tkn)
            if tkn in stop: break
        return T([ids + out])

class FakeProcessor:
    def __init__(self): self.tokenizer = types.SimpleNamespace(convert_tokens_to_ids=lambda t: THINK_END, encode=lambda t, add_special_tokens=False: enc(t))
    @classmethod
    def from_pretrained(cls, *_a, **_k): return cls()
    kw = []
    def apply_chat_template(self, msgs, **_k):
        FakeProcessor.kw.append(dict(_k))
        txt = msgs[0]['content'][0]['text'] + ' '.join(c.get('text', '') for c in msgs[1]['content']) + '<|im_start|>assistant\n<think>\n'
        ids = enc(txt)
        return Batch(input_ids=T([ids]), attention_mask=T([[1] * len(ids)]), mm_token_type_ids=T([[0] * len(ids)]), token_type_ids=T([[0] * len(ids)]))
    def decode(self, ids, skip_special_tokens=True, **_k): return dec(ids, skip_special_tokens)


class ThinkingFilmWriter(Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    BRIEF = 'Maya tells Grandpa she got into college; he is speechless, then proud.'

    def setUp(self):                                       # V0.9.100: these check the plan + shot steps (📍 the blocking step: test_v09100)
        super().setUp(); self.s.setting(auto_block=False)

    def run_worker(self, req, new_gen=False):
        """The real film worker, in this process, on the fake Qwen (new_gen: transformers 5 has only the Auto class)."""
        torch = fake_torch(); tf = types.ModuleType('transformers')
        tf.AutoProcessor = FakeProcessor
        if new_gen: tf.AutoModelForImageTextToText = FakeQwen
        else: tf.Qwen3VLForConditionalGeneration = FakeQwen
        FakeQwen.calls = []; FakeProcessor.kw = []
        d = Path(tempfile.mkdtemp(dir=self.t))
        req = {**req, 'package_dir': str(PKG), 'progress': str(d / 'p.json'), 'partial': str(d / 'part.json'), 'think_log': str(d / 'thinking.txt')}
        (d / 'req.json').write_text(json.dumps(req))
        spec = importlib.util.spec_from_file_location('fw_test', str(PKG / 'studio_film_worker_v0936.py')); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
        old = sys.modules.get('torch'), sys.modules.get('transformers'), sys.argv
        sys.modules['torch'] = torch; sys.modules['transformers'] = tf; sys.argv = ['w', str(d / 'req.json'), str(d / 'out.json')]
        try:
            with contextlib.redirect_stdout(open(os.devnull, 'w')): w.main()
        finally:
            for k, v in (('torch', old[0]), ('transformers', old[1])):
                if v is None: sys.modules.pop(k, None)
                else: sys.modules[k] = v
            sys.argv = old[2]
        log = (d / 'thinking.txt').read_text() if (d / 'thinking.txt').is_file() else ''
        return json.loads((d / 'out.json').read_text()), log, torch, json.loads((d / 'p.json').read_text())

    def test_the_setting_picks_who_writes_the_film_and_nothing_else(self):
        import studio_qwenmodel_v0916 as qm
        with self.assertRaisesRegex(sv.StudioError, 'FILM_WRITER_SAME_THINK_PLAN_OR_THINK_ALL'): self.s.setting(film_writer='think')
        r = self.s.film_request(self.BRIEF, 20)
        self.assertEqual(r['model_id'], qm.MODELS['8b']); self.assertIsNone(r['think'], 'default: the Qwen model, no thinking')
        self.s.setting(qwen_model='32b', film_writer='same')
        self.assertEqual(self.s.film_request(self.BRIEF, 20)['model_id'], qm.MODELS['32b'])
        self.s.setting(film_writer='think_plan')
        r = self.s.film_request(self.BRIEF, 20)
        self.assertEqual(r['model_id'], 'huihui-ai/Huihui-Qwen3-VL-32B-Thinking-abliterated'); self.assertEqual(r['think'], {'outline': 8000, 'shots': 0})
        self.s.setting(film_writer='think_all')
        self.assertEqual(self.s.film_request(self.BRIEF, 20)['think'], {'outline': 8000, 'shots': 2000})
        f = v90.MakeAFilm.film(self)
        rq = self.s.film_rewrite_request(f, [2])
        self.assertEqual((rq['model_id'], rq['think']['shots']), (qm.MODELS['32b-think'], 2000), '✍ rewriting a film shot uses the film writer')
        self.assertEqual(self.s.rewrite_request('Maya waves', people=['Maya'])[0]['model_id'], qm.MODELS['32b'],
                         'rewrites during generation keep the Qwen model: no thinking there')
        self.assertGreater(qm.need_mib(qm.MODELS['32b-think']), qm.need_mib(qm.MODELS['32b']))
        from unittest import mock
        with mock.patch.dict(os.environ, {'DIRECTOR_FILM_MODEL': 'Qwen/Qwen3-VL-8B-Instruct'}):
            self.assertEqual(self.s.film_request(self.BRIEF, 20)['think'], None, 'an Instruct model never gets thinking')

    def test_budget_closes_thinking_and_leaves_room_for_the_answer(self):
        import studio_thinking_v0939 as th
        calls = []
        def gen(ids, max_new, stop, sample, seed):
            calls.append((max_new, list(stop), sample))
            if stop: return enc('hmm ' * 50)[:max_new] + ([THINK_END] if max_new > 200 else [])
            return enc('{"direction": "x"}')
        g = th.think_then_answer(gen, [1, 2], think_end_id=THINK_END, encode=enc, budget=500, answer_tokens=900)
        self.assertFalse(g['cut']); self.assertEqual(calls[-1][0], 900, 'the answer has its own limit')
        self.assertEqual(dec(g['ids'][th.after_think(g['ids'], THINK_END):]), '{"direction": "x"}')
        calls.clear(); g = th.think_then_answer(gen, [1], think_end_id=THINK_END, encode=enc, budget=40, answer_tokens=900)
        self.assertTrue(g['cut']); self.assertIn('directly now', dec(g['ids'], skip=False).split('</think>')[0])
        self.assertEqual([c[2] for c in calls], [True, False], 'thinking samples, the answer is greedy')
        calls.clear(); g = th.think_then_answer(gen, [1], think_end_id=THINK_END, encode=enc, budget=0, answer_tokens=900)
        self.assertTrue(g['skipped']); self.assertEqual(len(calls), 1); self.assertEqual(g['thought_tokens'], 0)
        g = th.think_then_answer(lambda ids, m, stop, smp, sd: (enc('hmm') + [EOS]) if stop else enc('{}'), [1], think_end_id=THINK_END,
                                 encode=enc, budget=40, answer_tokens=9, end_of_turn=(EOS,))
        self.assertTrue(g['cut']); self.assertNotIn(EOS, g['ids'], 'an end of turn inside the thinking is dropped before the answer')
        self.assertEqual(th.split_reply('a lot of thinking</think>\n\n{"x": 1}'), ('a lot of thinking', '{"x": 1}'))
        self.assertEqual(th.split_reply('{"x": 1}'), ('', '{"x": 1}'))
        self.assertIsNone(th.budgets(None))

    def test_the_worker_thinks_about_the_plan_then_writes_plain_answers(self):
        self.s.setting(film_writer='think_plan')
        req = self.s.film_request(self.BRIEF, 20)
        req['think'] = {'outline': 50, 'shots': 0}                    # a small budget: the fake thinks 120 tokens, so it is cut short
        out, log, torch, prog = self.run_worker(req)
        self.assertEqual(json.loads(out['outline_reply'])['title'], 'The Letter', 'only the answer: no reasoning in the plan')
        self.assertEqual(len(out['shot_replies']), 3)
        self.assertTrue(all(json.loads(r)['direction'] == self.SHOT2 for r in out['shot_replies']))
        st = out['thinking']; self.assertEqual(st[0]['step'], 'outline'); self.assertTrue(st[0]['cut'])
        self.assertTrue(all(s['skipped'] for s in st[1:]), "'thinks about the plan': the shots are written without thinking")
        thinking_calls = [c for c in FakeQwen.calls if c['thinking']]
        self.assertEqual(len(thinking_calls), 1); self.assertEqual(thinking_calls[0]['max'], 50)
        self.assertTrue(all(c['sample'] for c in thinking_calls)); self.assertTrue(all(c['sample'] is False for c in FakeQwen.calls if not c['thinking']))
        self.assertEqual(torch.seeds, [__import__('studio_thinking_v0939').SEED], 'a fixed seed: the same request thinks the same way')
        self.assertIn('===== outline', log); self.assertIn('Who is where?', log); self.assertIn('cut short', log)
        self.assertTrue(prog.get('think'))
        f = self.s.film_from_reply(req, out)
        self.assertIn('Thinking-abliterated, which thought about the plan first', f['note'])
        self.assertTrue(any('thinking room on the plan' in w for w in f['warnings']))
        self.assertEqual(len(f['shots']), 3); self.assertEqual(f['shots'][1]['direction'], self.SHOT2)

    def test_every_shot_thinks_with_think_all_and_rewrites_too(self):
        self.s.setting(film_writer='think_all')
        req = self.s.film_request(self.BRIEF, 20)
        out, log, _t, _p = self.run_worker(req)                     # 120 tokens of thinking fits every budget
        self.assertEqual([s['step'] for s in out['thinking']], ['outline', 1, 2, 3])
        self.assertFalse(any(s['cut'] or s['skipped'] for s in out['thinking']))
        self.assertEqual(len(log.split('=====')) - 1, 4)
        f = self.s.film_from_reply(req, out)
        self.assertIn('and before each of 3 shot(s)', f['note']); self.assertFalse(any('thinking room' in w for w in f['warnings']))
        rq = self.s.film_rewrite_request(f, [3]); rq['think'] = {'outline': 0, 'shots': 30}
        out2, log2, _t, _p = self.run_worker(rq)
        self.assertEqual(out2['thinking'][0]['step'], 3); self.assertTrue(out2['thinking'][0]['cut'])
        g = self.s.film_rewrite_apply(f, rq, out2)
        self.assertEqual(g['shots'][2]['direction'], self.SHOT2)
        self.assertTrue(any('thinking room on this shot' in w for w in g['shots'][2]['warnings']))

    def test_v0940_the_thinking_checks_against_h3(self):
        """🎯 A step that thinks is given the H3 checklist to think through; a step that doesn't think, and a film without
        thinking, get exactly the prompt they had before. The checklist is in the prompt, never in the answer."""
        th = __import__('studio_thinking_v0939')
        for k in ('MiniMax H3', 'divided by 2.5', 'Joins:', 'Then answer with the JSON only'): self.assertIn(k, th.OUTLINE_CHECK)
        for k in ('MiniMax H3', 'ALL of the shot', 'at most ONE move', 'Positive wording', 'Looks', 'continuous path', 'Then answer with the JSON only'):
            self.assertIn(k, th.SHOT_CHECK)
        self.assertIs(th.check_for('outline'), th.OUTLINE_CHECK); self.assertIs(th.check_for(2), th.SHOT_CHECK)
        PLAN, SHOT = 'check your plan against what MiniMax H3', 'check your direction against what MiniMax H3'
        self.s.setting(film_writer='think_plan')
        out, _l, _t, _p = self.run_worker(self.s.film_request(self.BRIEF, 20))
        firsts = [c['text'] for c in FakeQwen.calls if c['thinking']] + [c['text'] for c in FakeQwen.calls if not c['thinking'] and 'Plan the film now' not in c['text']]
        self.assertIn(PLAN, firsts[0]); self.assertNotIn(SHOT, firsts[0])
        self.assertTrue(all(PLAN not in t and SHOT not in t for t in firsts[1:]), "'think about the plan': the shots (no thinking) keep their old prompt")
        self.assertTrue(all('BEFORE YOU ANSWER' not in r for r in [out['outline_reply']] + out['shot_replies']))
        self.s.setting(film_writer='think_all')
        self.run_worker(self.s.film_request(self.BRIEF, 20))
        thinking = [c['text'] for c in FakeQwen.calls if c['thinking']]
        self.assertEqual(len(thinking), 4); self.assertIn(PLAN, thinking[0]); self.assertTrue(all(SHOT in t and PLAN not in t for t in thinking[1:]))
        self.s.setting(film_writer='same')
        self.run_worker(self.s.film_request(self.BRIEF, 20))
        self.assertTrue(all('BEFORE YOU ANSWER' not in c['text'] for c in FakeQwen.calls), 'without thinking: unchanged')

    def test_without_thinking_the_worker_is_unchanged(self):
        req = self.s.film_request(self.BRIEF, 20)
        out, log, torch, prog = self.run_worker(req)
        self.assertNotIn('thinking', out); self.assertEqual(log, ''); self.assertEqual(torch.seeds, [])
        self.assertEqual(len(FakeQwen.calls), 4); self.assertTrue(all(c['sample'] is False and not c['thinking'] for c in FakeQwen.calls))
        self.assertNotIn('think', prog)

    def test_run_gives_thinking_more_time_and_a_log(self):
        import studio_film_v0936 as fm, stat
        from unittest import mock
        fake = self.t / 'echo.sh'
        fake.write_text('#!/bin/sh\ncp "$3" "$4"\n'); fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        with mock.patch.dict(os.environ, {'DIRECTOR_FILM_FAKE': ''}):
            os.environ.pop('DIRECTOR_FILM_FAKE', None)
            got = fm.run({'model_id': 'm', 'outline': {}, 'think': {'outline': 8000, 'shots': 0}}, qwen_python=str(fake), timeout=40)
            self.assertTrue(got['think_log'].endswith('qwen_logs/film_thinking_last.txt'))
            got = fm.run({'model_id': 'm', 'outline': {}}, qwen_python=str(fake), timeout=40)
            self.assertNotIn('think_log', got)

    def test_the_page_has_the_film_writer(self):
        html = (PKG / 'web' / 'index.html').read_text()
        for v in ('same', 'think_plan', 'think_all'): self.assertIn(f'<option value="{v}"', html)
        self.assertIn("setv('film_writer'", html); self.assertIn("model:'32b-think'", html)
        self.assertIn('thinking about the plan first', html)



class Qwen36(Base):
    """V0.9.55 Qwen3.6 27B: its own environment, the same model thinks for the 🧠 film writer, thinking switched by the
    chat template (enable_thinking). The fake stands in for the model: this does not prove the real one loads."""
    BRIEF = ThinkingFilmWriter.BRIEF; run_worker = ThinkingFilmWriter.run_worker
    def setUp(self):                                       # V0.9.100: these check the plan + shot steps (📍 the blocking step: test_v09100)
        super().setUp(); self.s.setting(auto_block=False)
    def test_settings_pick_the_new_model_and_its_environment(self):
        import studio_qwenmodel_v0916 as qm
        from unittest import mock
        self.s.setting(qwen_model='27b', film_writer='same')
        r = self.s.film_request(self.BRIEF, 20)
        self.assertEqual((r['model_id'], r['think']), (qm.MODELS['27b'], None))
        self.s.setting(film_writer='think_all')
        r = self.s.film_request(self.BRIEF, 20)
        self.assertEqual(r['model_id'], qm.MODELS['27b'], 'the same model thinks: no 32B Thinking download')
        self.assertEqual(r['think'], {'outline': 8000, 'shots': 2000})
        self.assertEqual(self.s.rewrite_request('Maya waves', people=['Maya'])[0]['model_id'], qm.MODELS['27b'])
        self.assertGreater(qm.need_mib(qm.MODELS['27b'], think=True), qm.need_mib(qm.MODELS['27b']))
        self.assertLess(qm.need_mib(qm.MODELS['27b'], think=True), 96 * 1024 - 8 * 1024, 'fits next to nothing else on the 96 GB card')
        py = self.t / 'py36'; py.write_text('')
        with mock.patch.dict(os.environ, {'DIRECTOR_QWEN36_PYTHON': str(py)}):
            self.assertEqual(qm.python_for(qm.MODELS['27b'], '/old/python'), str(py))
            self.assertEqual(qm.python_for(qm.MODELS['32b'], '/old/python'), '/old/python', 'the other models keep their environment')
        with mock.patch.dict(os.environ, {'DIRECTOR_QWEN36_PYTHON': str(self.t / 'missing')}):
            self.assertEqual(qm.python_for(qm.MODELS['27b'], '/old/python'), '/old/python')
            self.assertFalse(qm.downloaded('27b'), 'not ready without its own environment')
        with self.assertRaisesRegex(sv.StudioError, 'QWEN_MODEL_8B_32B_OR_27B'): self.s.setting(qwen_model='235b')

    def test_the_worker_loads_it_and_switches_thinking_in_the_template(self):
        self.s.setting(qwen_model='27b', film_writer='think_plan')
        req = self.s.film_request(self.BRIEF, 20); req['think'] = {'outline': 50, 'shots': 0}
        out, log, torch, prog = self.run_worker(req, new_gen=True)
        self.assertEqual(json.loads(out['outline_reply'])['title'], 'The Letter')
        self.assertEqual(len(out['shot_replies']), 3)
        flags = [k.get('enable_thinking') for k in FakeProcessor.kw]
        self.assertEqual(flags[0], True, 'the plan: thinking on'); self.assertTrue(all(f is False for f in flags[1:]), flags)
        self.s.setting(film_writer='same')
        self.run_worker(self.s.film_request(self.BRIEF, 20), new_gen=True)
        self.assertTrue(FakeProcessor.kw and all(k.get('enable_thinking') is False for k in FakeProcessor.kw), 'no thinking asked: none')

if __name__ == '__main__':
    unittest.main()
