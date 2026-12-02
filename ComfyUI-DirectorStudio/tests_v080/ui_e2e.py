"""Browser end-to-end test of /director against the harness (real aiohttp + real Studio code)."""
import sys, time, json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
URL = sys.argv[1]; MEDIA = Path(sys.argv[2]); SHOTS = Path(sys.argv[3]); ORIG = Path(__file__).resolve().parents[1] / 'originals'
SHOTS.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1440, 'height': 1000}); pg.set_default_timeout(120000)
    preflights = []
    def preflight(go=True):
        """✅ V0.9.49 every Generate opens the PRE-FLIGHT sheet first: read it, then Go (or Back and fix: nothing is sent)."""
        pg.wait_for_selector('.pf-ov', timeout=90000); txt = pg.inner_text('.pf-ov'); preflights.append(txt[:400])
        pg.click('.pf-ov button.primary' if go else '.pf-ov button:has-text("Back and fix")')
        pg.wait_for_selector('.pf-ov', state='detached', timeout=15000); return txt
    pg.on('console', lambda m: print('CONSOLE', m.type, m.text[:200], flush=True))
    pg.on('requestfinished', lambda r: '/render' in r.url and print('REQ_DONE', r.url, flush=True))
    pg.on('requestfailed', lambda r: print('REQ_FAILED', r.url, r.failure, flush=True))
    def _resp(r):
        if r.status >= 400:
            try: body = r.text()[:300]
            except Exception: body = ''
            print('HTTP_ERROR', r.status, r.request.method, r.url, r.request.post_data and r.request.post_data[:300], body, flush=True)
    pg.on('response', _resp)
    errors = []; pg.on('pageerror', lambda e: errors.append(str(e))); pg.on('console', lambda m: m.type == 'error' and errors.append(m.text))
    pg.goto(URL + '/director')
    open_groups = lambda: pg.evaluate("document.querySelectorAll('details.grp, #posBox').forEach(d=>d.open=true)")   # V0.9.50 the shot panel's folding groups
    pg.wait_for_selector('#health.ok, #health.warn', timeout=30000); health = pg.inner_text('#health'); open_groups()
    simple_default = pg.evaluate("document.body.classList.contains('simple')")          # V0.9.7: Full view is the default
    assert not simple_default, 'the page should open in Full view'
    pg.click('#modeBtn'); framing_hidden_in_simple = not pg.is_visible('#frameChips')
    pg.click('#modeBtn'); full_after_click = not pg.evaluate("document.body.classList.contains('simple')")
    pg.once('dialog', lambda d: d.accept('Hallway Walk'))
    pg.click('#newProject'); pg.wait_for_function("document.querySelector('#project').value==='hallway_walk'")
    # people + place
    pg.click('text=+ Add a person'); pg.fill('#pName', 'Maya'); pg.select_option('#pPronoun', 'she'); pg.fill('#pDesc', 'the woman, presenter'); pg.fill('#pLook', 'black NEW YORK 88 jersey'); pg.click('#addPerson')
    pg.wait_for_selector('.card .t:has-text("Maya")')
    pg.fill('#pName', 'Grandpa'); pg.select_option('#pPronoun', 'he'); pg.fill('#pDesc', 'old man'); pg.fill('#pLook', 'gray hoodie'); pg.click('#addPerson')
    pg.wait_for_selector('.card .t:has-text("Grandpa")')
    pg.click('text=+ Add a place'); pg.fill('#lName', 'Hallway'); pg.fill('#lDesc', 'quiet school hallway, soft light'); pg.click('#addPlace')
    pg.wait_for_selector('.card .t:has-text("Hallway")')
    def upload(owner_text, path, attest=True):
        card = pg.locator('#cast .card', has=pg.locator('.t', has_text=owner_text))
        card.locator('input[data-upfile]').set_input_files(str(path))
        if attest: card.get_by_role('checkbox', name='My own original').check()
        time.sleep(0.3)
        btn = card.locator('button[data-upgo]')
        if not attest: btn.click()
        elif btn.inner_text().strip() == 'Add' and btn.is_enabled(): btn.click()    # ticking "My own original" may already have started it
    upload('Maya', MEDIA / 'maya_phone.mp4'); pg.wait_for_selector('#cast .card:has(.t:has-text("Maya")) img', timeout=240000)
    upload('Grandpa', ORIG / 'grandpa_original_face.png'); pg.wait_for_selector('#cast .card:has(.t:has-text("Grandpa")) img', timeout=30000)
    upload('Hallway', ORIG / 'hallway_original_opening_full.png'); pg.wait_for_selector('#cast .card:has(.t:has-text("Hallway")) img', timeout=30000)
    # refusal without attestation
    upload('Grandpa', ORIG / 'grandpa_original_full.png', attest=False)
    try: pg.wait_for_selector('#toast:has-text("confirm"), [data-up]:has-text("Tick")', timeout=30000)
    except Exception:
        pg.screenshot(path=str(SHOTS / 'fail_attest.png'), full_page=True); print('GCARD', pg.inner_text('#cast'), 'TOAST', pg.inner_text('#toast'), flush=True); raise
    # a file chosen before the page redraws itself is still there afterwards (pick, redraw, then tick)
    gcard = lambda: pg.locator('#cast .card', has=pg.locator('.t', has_text='Grandpa'))
    g_before = gcard().locator('.thumbs img').count()
    gcard().locator('input[data-upfile]').set_input_files(str(ORIG / 'grandpa_original_upper.png'))
    pg.evaluate("refresh(false)"); time.sleep(1.0)
    chosen_after_redraw = gcard().locator('[data-up]').inner_text()
    gcard().get_by_role('checkbox', name='My own original').check()
    pg.wait_for_function(f"document.querySelectorAll('#cast .card').length && [...document.querySelectorAll('#cast .card')].find(c=>c.querySelector('.t')?.textContent.includes('Grandpa'))?.querySelectorAll('.thumbs img').length > {g_before}", timeout=120000)
    maya_refs = pg.locator('#cast .card:has(.t:has-text("Maya")) .thumbs img').count()
    pg.screenshot(path=str(SHOTS / '1_cast.png'), full_page=True)
    # shot 1: simple prompt
    pg.fill('#text', 'The woman walks towards the camera'); pg.click('#planNext')
    pg.wait_for_selector('.result:has-text("Shot 1")'); res1 = pg.inner_text('#planOut')
    pg.screenshot(path=str(SHOTS / '2_planned.png'), full_page=True)
    pg.click('button:has-text("Generate")')
    first_preflight = preflight(go=False)                      # Back and fix: nothing went
    time.sleep(1.0); assert pg.locator('#shots .take').count() == 0, 'Back sent nothing'
    assert 'PRE-FLIGHT' in first_preflight and 'MODELS' in first_preflight and 'BF16' in first_preflight, first_preflight[:500]
    pg.click('button:has-text("Generate")'); preflight()
    pg.wait_for_selector('#gen :text("H3 sampling step")', timeout=60000); progress_seen = pg.inner_text('#gen')
    pg.wait_for_selector('#shots .take', timeout=90000)
    # shot 2: chips
    pg.fill('#text', 'he answers her question')
    pg.click('#whoChips .chip:has-text("Grandpa")')
    pg.click('#emoChips .chip:has-text("More emotions")'); n_emotions = pg.locator('#emoChips .chip').count() - 1
    pg.click('#emoChips .chip:has-text("Nervous")')
    pg.fill('#intensity', '2'); pg.click('#frameChips .chip:has-text("Close-up")'); pg.click('#paceChips .chip:has-text("Let it breathe")')
    pg.click('#planNext'); pg.wait_for_selector('.result:has-text("Shot 2")'); res2 = pg.inner_text('#planOut')
    chips_after = pg.locator('#emoChips .chip[aria-pressed=true]').count()
    pg.click('button:has-text("Generate")'); preflight(); pg.wait_for_function("document.querySelectorAll('#timeline .clip').length>=2", timeout=120000)
    # shot 3 -> hidden cut take
    pg.fill('#text', 'they look at each other and laugh'); pg.click('#planNext'); pg.wait_for_selector('.result:has-text("Shot 3")')
    pg.click('button:has-text("Generate")'); preflight(); pg.wait_for_function("document.querySelectorAll('#timeline .clip').length>=3", timeout=120000)
    pg.locator('#shots .card').first.locator('button:has-text("Keep")').first.click()
    time.sleep(1.5)
    tl = pg.inner_text('#timeline')
    pg.screenshot(path=str(SHOTS / '3_movie.png'), full_page=True)
    print('render', flush=True); pg.click('#render', no_wait_after=True)
    try: pg.wait_for_selector('#player video', state='attached', timeout=240000)
    except Exception as e:
        pg.screenshot(path=str(SHOTS / 'fail_render.png'), full_page=True); print('TOAST', pg.inner_text('#toast'), flush=True); raise
    # Playwright's Chromium has no H.264 decoder: fetch the file the <video> points to and probe it.
    src = pg.get_attribute('#player video', 'src'); print('fetching', src, flush=True)
    import subprocess, urllib.request
    data = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(URL + src, timeout=60).read()
    (SHOTS / 'fetched.mp4').write_bytes(data)
    dur = float(subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(SHOTS / 'fetched.mp4')],capture_output=True,text=True).stdout)
    print('nudge', flush=True); pg.locator('#timeline .clip').nth(1).locator('button:has-text("6 ▶")').click()
    pg.wait_for_function("document.querySelectorAll('#timeline .clip')[1].innerText.includes('F36')", timeout=60000)
    tl2 = pg.inner_text('#timeline')
    print('undo', flush=True); pg.click('#undo')
    pg.wait_for_function("document.querySelectorAll('#timeline .clip')[1].innerText.includes('F30')", timeout=60000); tl3 = pg.inner_text('#timeline')
    pg.locator('#timeline .clip').nth(1).locator('button:has-text("6 ▶")').click()
    pg.wait_for_function("document.querySelectorAll('#timeline .clip')[1].innerText.includes('F36')", timeout=60000)
    pg.click('#learnedBox summary'); pg.wait_for_selector('#learned:has-text("Learned from 1")', timeout=30000); learned = pg.inner_text('#learned')
    qwen_badges = pg.locator('#shots :text("Qwen: queued")').count()
    pg.click('#settingsBox summary'); pg.wait_for_selector('#loraName option[value="identity_test.safetensors"]', state='attached', timeout=30000)
    pg.select_option('#loraName', 'identity_test.safetensors'); pg.fill('#loraTrigger', 'testxyz'); pg.click('#loraAdd')
    pg.wait_for_selector('#loraList:has-text("identity_test.safetensors")', timeout=30000); pg.click('#settingsBox summary')
    pg.fill('#text', 'Maya walks in'); pg.click('#planNext'); pg.wait_for_selector('.result:has-text("Shot 4")'); res4 = pg.inner_text('#planOut')
    # closing the page must not lose anything: plan card + typed draft come back
    pg.fill('#text', 'half-typed idea for later'); time.sleep(0.5)
    pg.reload(); pg.wait_for_selector('.result:has-text("Shot 4")', timeout=60000); open_groups()
    restored = {'plan_card': 'Shot 4' in pg.inner_text('#planOut'), 'draft': pg.input_value('#text'),
                'movie_player': pg.locator('#player video').count() > 0}
    pg.fill('#text', '')
    story = pg.inner_text('#story'); import_btn_visible = pg.is_visible('#importHallway')
    numbered_thumbs = pg.locator('#planOut .tag:has-text("#1 ")').count()
    gcard = pg.locator('#cast .card:has(.t:has-text("Grandpa"))'); gcard.locator('button:has-text("Edit")').click()
    gcard.locator('input[placeholder="look, e.g. red hoodie"]').fill('gray hoodie, flat cap'); gcard.locator('button:has-text("Save")').click()
    pg.wait_for_selector('#cast .card:has-text("flat cap")', timeout=30000)
    pg.select_option('#bgSel', 'people'); pg.fill('#text', 'Maya smiles'); pg.click('#planNext')
    pg.wait_for_selector('.result:has-text("background: the place behind")', timeout=60000); bg_people = pg.inner_text('#planOut')
    pg.fill('#text', 'use the last frame of shot 3 as the start, Maya waves'); pg.click('#planNext')
    pg.wait_for_selector('.result :text("Not done")', timeout=60000); refused = pg.inner_text('#planOut')

    # V0.9: storyboard -> generate all; 3 takes ranked; backup + export downloads
    n_clips = pg.locator('#timeline .clip').count()
    pg.click('#boardBox summary'); pg.fill('#boardText', 'Maya walks towards Grandpa\nthey hug')
    pg.click('#boardPlan'); pg.wait_for_selector('#boardOut:has-text("✓ Shot")', timeout=60000); board = pg.inner_text('#boardOut')
    pg.uncheck('#chainReview')                                 # straight through here (with it ticked, each shot waits for your Keep)
    pg.select_option('#chainTakes', '2'); pg.check('#chainNight')                # 🌙 overnight, two takes of each shot
    pg.click('#boardChain'); chain_ask = [preflight()]
    pg.wait_for_selector('#chainOut :text("In order")', timeout=60000); chain_status = pg.inner_text('#chainOut')
    assert chain_ask and 'Overnight' in chain_ask[0] and '2 takes of each shot' in chain_ask[0], chain_ask
    assert 'Overnight' in chain_status, chain_status
    pg.uncheck('#chainNight'); pg.select_option('#chainTakes', '1')
    pg.wait_for_function(f"document.querySelectorAll('#timeline .clip').length>={n_clips + 2}", timeout=300000)
    pg.fill('#text', 'Grandpa smiles'); pg.click('#planNext'); pg.wait_for_selector('.result button:has-text("3 takes")')
    pg.click('.result button:has-text("3 takes")'); preflight()
    try: pg.wait_for_selector('#shots :text("best measured")', timeout=300000)
    except Exception:
        pg.screenshot(path=str(SHOTS / 'fail_3takes.png'), full_page=True); print('TOAST', pg.inner_text('#toast'), flush=True)
        print('SHOTS', pg.inner_text('#shots')[:1500], flush=True); raise
    ranked = pg.locator('#shots :text("best measured")').first.inner_text()
    import zipfile, io
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    bz = zipfile.ZipFile(io.BytesIO(op.open(URL + '/director/api/p/hallway_walk/backup', timeout=120).read()))
    backup_files = len(json.loads(bz.read('manifest.json'))['files'])
    ez = zipfile.ZipFile(io.BytesIO(op.open(URL + '/director/api/p/hallway_walk/export', timeout=120).read()))
    export_names = [n for n in ez.namelist() if not n.endswith('.mp4')]
    health2 = json.loads(op.open(URL + '/director/api/health', timeout=60).read())
    identity_models = [i['ok'] for i in health2.get('items', []) if 'Identity check' in i['item']]
    # V0.9.3: a voice from your own recording, used when that person speaks
    sys.path.insert(0, str(Path(__file__).resolve().parent)); from test_studio_v090 import speech_wav
    vw = speech_wav(SHOTS / 'maya_voice.wav')
    vcard = pg.locator('#cast .card', has=pg.locator('.t', has_text='Maya'))
    vcard.locator('summary:has-text("voice")').click()
    vcard.locator('details:has(summary:has-text("voice")) input[type=file]').set_input_files(str(vw))
    pg.evaluate("refresh(false)"); time.sleep(1.0)                           # the page redraws before you tick: the file must survive it
    vcard.get_by_role('checkbox', name="My voice, or I have permission").check()
    pg.wait_for_selector('#cast .card:has(.t:has-text("Maya")) summary:has-text("Voice:")', timeout=180000)
    voice_summary = pg.inner_text('#cast .card:has(.t:has-text("Maya")) summary:has-text("Voice:")')
    pg.fill('#text', 'Maya says "hello there"'); pg.click('#planNext'); pg.wait_for_selector('#planNext:not([disabled])'); time.sleep(0.5)
    voice_plan = pg.inner_text('#planOut')
    # V0.9.2.5: Extend one of your videos, then the page must still load (it 500'd on Vast)
    pg.fill('#text', 'she keeps walking'); pg.locator('#cast button:has-text("Extend this video")').first.click()
    try: pg.wait_for_selector('#shots :text("Your original video")', timeout=300000)
    except Exception:
        print('EXTEND_WAIT_FAILED toast:', pg.inner_text('#toast'), '| plan:', pg.inner_text('#planOut')[:400], '| shots:', pg.inner_text('#shots')[:400], flush=True); raise
    pg.reload(); pg.wait_for_selector('#shots :text("Your original video")', timeout=60000); open_groups()
    extend_ok = pg.inner_text('#shots')[:300]
    # V0.9.2: adding another person (double click, same name again, photo), and several people in one shot
    if not pg.is_visible('#pName'): pg.click('text=+ Add a person')
    pg.fill('#pName', 'Leo'); pg.select_option('#pPronoun', 'he'); pg.dblclick('#addPerson')
    pg.wait_for_selector('.card .t:has-text("Leo")'); time.sleep(1.0)
    leo_cards = pg.locator('#cast .card:has(.t:text-is("👤 Leo"))').count()
    pg.fill('#pName', 'leo'); pg.click('#addPerson'); pg.wait_for_selector('#toast:has-text("already have someone called Leo")', timeout=30000)
    dup_msg = pg.inner_text('#toast')
    upload('Leo', ORIG / 'grandpa_original_upper.png')
    try: pg.wait_for_selector('#cast .card:has(.t:text-is("👤 Leo")) img', timeout=240000)
    except Exception:
        print('LEO_CARD', pg.inner_text('#cast .card:has(.t:text-is("👤 Leo"))'), 'TOAST', pg.inner_text('#toast'), flush=True); pg.screenshot(path=str(SHOTS / 'fail_leo.png'), full_page=True); raise
    pg.fill('#text', 'they hug'); pg.click('#whoChips .chip:has-text("Maya")'); pg.click('#whoChips .chip:has-text("Grandpa")')
    who_row = pg.inner_text('#whoChips')
    pg.click('#emoChips .chip:has-text("Smile")'); pg.select_option('select[aria-label="Emotion for Grandpa"]', 'moved')
    # V0.9.20: a dialogue box per person, in speaking order (↑ = speaks earlier)
    pg.wait_for_selector('#linesBox input[data-line-for="Grandpa"]', timeout=20000)
    pg.fill('#linesBox input[data-line-for="Maya"]', 'I missed you'); pg.fill('#linesBox input[data-line-for="Grandpa"]', 'come here kiddo')
    pg.select_option('select[data-how-for="Grandpa"]', 'angry'); pg.select_option('select[data-strength-for="Grandpa"]', 'strong')
    pg.click('#linesBox button[title="Grandpa speaks earlier"]'); time.sleep(0.3)
    assert pg.input_value('select[data-how-for="Grandpa"]') == 'angry', 'the choice survives reordering'
    line_order = pg.locator('#linesBox .row span').all_inner_texts()
    assert line_order[0].startswith('1 · Grandpa') and pg.input_value('#linesBox input[data-line-for="Grandpa"]') == 'come here kiddo', line_order
    pg.click('#planNext'); pg.wait_for_selector('#planNext:not([disabled])', timeout=60000); two_people = pg.inner_text('#planOut')
    lines_sent = pg.evaluate(f"fetch('/director/api/p/'+P).then(r=>r.json()).then(d=>{{const s=d.shots[d.shots.length-1]; return s.plans[s.plans.length-1].text;}})")
    assert lines_sent.find('come here kiddo') < lines_sent.find('I missed you') and lines_sent.find('come here kiddo') >= 0, lines_sent
    assert 'Grandpa very angrily says' in lines_sent, lines_sent
    assert pg.locator('#linesBox input').count() == 0, 'the boxes are cleared after planning'
    pg.fill('#text', 'Maya waves HARNESS_FAIL'); pg.click('#planNext'); pg.wait_for_selector('#planNext:not([disabled])'); time.sleep(0.5)
    pg.locator('.result button:has-text("Generate")').first.click(); preflight()
    pg.wait_for_selector('#gen :text("failed in ComfyUI")', timeout=120000); gen_error = pg.inner_text('#gen')
    pg.wait_for_selector('#gen :text("Last ComfyUI error")', timeout=30000)
    assert 'out of memory' in pg.inner_text('#gen').lower(), pg.inner_text('#gen')
    pg.reload()
    try: pg.wait_for_selector('#health.ok, #health.warn', timeout=30000)
    except Exception:
        print('HEALTH_AFTER_RELOAD', pg.evaluate("(()=>{const h=document.querySelector('#health'); return [h&&h.className, h&&h.textContent.slice(0,300), document.readyState]})()"), errors[-6:], flush=True)
        pg.screenshot(path=str(SHOTS / 'fail_health.png'), full_page=False); raise
    open_groups(); pollp = pg.evaluate("typeof pollProgress==='function' && (pollProgress(), true)")
    pg.wait_for_selector('#gen :text("Last ComfyUI error")', timeout=30000)                 # still there after a reload, until dismissed
    pg.click('#gen button:has-text("Dismiss")'); pg.wait_for_timeout(500)
    assert 'Last ComfyUI error' not in (pg.inner_text('#gen') if pg.is_visible('#gen') else '')
    with pg.expect_download(timeout=120000) as dl: pg.click('#reportBtn')
    import zipfile as _zf; rep_names = _zf.ZipFile(dl.value.path()).namelist()
    pg.set_viewport_size({'width': 420, 'height': 900}); pg.screenshot(path=str(SHOTS / '4_mobile.png'), full_page=False)
    # typing in a take's note box survives the page redrawing itself (it used to kick you out and delete the text)
    tidy = {'details_open_before': pg.locator('#shots details.more[open]').count(), 'kept_shots_folded': pg.locator('#shots .sbody[hidden]').count(), 'cards': pg.locator('#shots .card').count()}
    det = pg.locator('#shots details.more:has(input[data-k^="note:"]):visible').first   # V0.9.57 the note box is under Details
    det.locator('summary').click(); nk = det.locator('input[data-k^="note:"]').get_attribute('data-k')
    nb = pg.locator(f'#shots input[data-k="{nk}"]')
    nb.click(); nb.type('she keeps the red scarf', delay=20)
    pg.evaluate("refresh(false)"); time.sleep(1.5)
    typing_kept = {'value_while_typing': pg.locator(f'#shots input[data-k="{nk}"]').input_value(),
                   'still_focused': pg.evaluate("document.activeElement && (document.activeElement.dataset||{}).k || null")}
    pg.evaluate("document.activeElement && document.activeElement.blur()")
    time.sleep(1.2); pg.evaluate("refresh(false)"); time.sleep(1.5)
    typing_kept['value_after_leaving'] = pg.locator(f'#shots input[data-k="{nk}"]').input_value()
    typing_kept['still_open'] = pg.locator(f'#shots details.more:has(input[data-k="{nk}"])').get_attribute('open') is not None
    assert typing_kept['value_while_typing'] == 'she keeps the red scarf' and typing_kept['value_after_leaving'] == 'she keeps the red scarf', typing_kept
    assert typing_kept['still_open'], 'Details you opened stay open while the page redraws'
    print('TIDY', tidy, flush=True)
    # 🎬 Plan as a scene: one direction -> consecutive shots
    pg.set_viewport_size({'width': 1440, 'height': 1000})
    pg.fill('#text', 'Maya walks in, then Maya tells Grandpa "I got the job!", then they hug')
    pg.click('#whoChips .chip:has-text("Maya")'); pg.click('#whoChips .chip:has-text("Grandpa")')
    pg.click('#planCover'); pg.wait_for_selector('#planOut :text("Planned as a scene")', timeout=180000)
    scene = pg.inner_text('#planOut')
    pg.click('#planOut button:has-text("Generate this scene in order")')
    scene_ask = [preflight(go=False)]                      # only look at what it would send
    import re as _re
    scene_nums = [int(x) for x in _re.findall(r'Shot (\d+) ·', scene)]
    asked = [int(x) for x in _re.findall(r'\d+', (scene_ask or [''])[0].split('In order: shot', 1)[-1].split('.')[0])]
    assert scene_ask and asked == scene_nums, (scene_ask, scene_nums)
    # ✨ Rewrite as a scene (Qwen): a suggestion you can edit, then plan (the harness answers for Qwen)
    # start frame + end on a position: two of YOUR original stills pinned at the first and last frame
    opts = pg.eval_on_selector('#startSel', 'e=>[...e.options].map(o=>o.value).filter(Boolean)')
    assert len(opts) >= 2, opts
    pg.select_option('#startSel', opts[0]); pg.select_option('#endSel', opts[1])
    pg.wait_for_selector('#startPrev img', timeout=15000); pg.wait_for_selector('#endPrev img', timeout=15000)   # the pictures you picked are shown
    pg.fill('#text', 'Maya walks slowly to the left')
    if 'Maya' not in (pg.evaluate('sel.who') or []): pg.click('#whoChips .chip:has-text("Maya")')
    try: pg.wait_for_selector('#posSum:has-text("from your picture")', timeout=15000); pic_dots = pg.inner_text('#posSum')   # V0.9.57 📍 dots from the picture
    except Exception: pic_dots = 'NOT_FROM_PICTURE: ' + pg.inner_text('#posSum') + ' | who=' + str(pg.evaluate('sel.who')) + ' | sf=' + pg.input_value('#startSel')
    print('PIC_DOTS', pic_dots, flush=True); assert 'found Maya' in pic_dots, pic_dots
    pg.click('#planNext'); pg.wait_for_selector('#planNext:not([disabled])', timeout=60000)
    pinned_plan = pg.inner_text('#planOut'); assert 'opens exactly on your original still' in pinned_plan and 'ends exactly on your original still' in pinned_plan, pinned_plan[:600]
    assert pg.input_value('#startSel') == '' and pg.input_value('#endSel') == '', 'cleared after planning'
    rewrite_result = 'skipped'; import os as _os_e2e; clip_line = 'skipped'
    check_result = 'skipped'
    if _os_e2e.environ.get('DIRECTOR_CHECK_FAKE'):          # 🔍 did it do what I asked? (the harness answers for Qwen)
        pg.click('#checkNow'); pg.wait_for_selector('#shots :text("Did what you asked?")', timeout=180000)
        check_result = pg.locator('#shots :text("Did what you asked?")').first.locator('xpath=..').inner_text()[:300]
        allc = ' '.join(pg.locator('#shots :text("Did what you asked?")').nth(i).locator('xpath=..').inner_text() for i in range(pg.locator('#shots :text("Did what you asked?")').count()))
        assert '✓' in allc, allc[:600]                                   # the stand-in Qwen answers yes to point 1 (✗/? are covered by the unit tests)
    if _os_e2e.environ.get('DIRECTOR_REWRITE_FAKE'):
        pg.fill('#text', 'Maya on her phone, then Grandpa sneaks up while she fixes her hair')
        pg.click('#rwScene'); pg.wait_for_selector('#planOut :text("rewrite: 2 shot(s)")', timeout=120000)
        pg.locator('#planOut textarea').nth(1).fill('Grandpa walks up behind Maya on the right; Maya fixes her hair and smiles.')
        pg.click('#planOut button:has-text("Plan these shots as a scene")'); pg.wait_for_selector('#planOut :text("Planned as a scene: 2 shots")', timeout=120000)
        rewrite_result = pg.inner_text('#planOut'); assert 'fixes her hair and smiles' in rewrite_result, rewrite_result; rewrite_result = rewrite_result[:400]
        pg.fill('#text', 'Maya waves'); pg.click('#rwShot'); pg.wait_for_selector('#planOut :text("rewrite (one shot)")', timeout=120000)
        pg.click('#planOut button:has-text("Use this wording")'); assert 'stands on the left' in pg.input_value('#text'), pg.input_value('#text')
        # V0.9.27 🎞: the person's reference clip says which seconds of the original it is, and can be moved
        clip_line = pg.locator('#cast summary:has-text("3 s clip")').first.inner_text(timeout=30000)
        assert 'of your' in clip_line and 'change' in clip_line, clip_line
        # V0.9.26: an EDITED earlier rewrite never comes back into a new rewrite's box when the page redraws
        pg.click('#rwShot'); pg.wait_for_selector('#planOut :text("rewrite (one shot)")', timeout=120000)
        pg.locator('#planOut textarea').first.fill('OLD EDITED REWRITE that must not come back'); pg.click('#planOut button:has-text("Discard")')
        pg.click('#rwShot'); pg.wait_for_selector('#planOut :text("rewrite (one shot)")', timeout=120000)
        pg.evaluate("draw()"); pg.wait_for_timeout(6000); pg.evaluate("draw()")
        fresh_rw = pg.input_value('#planOut textarea')
        assert 'OLD EDITED' not in fresh_rw and 'stands on the left' in fresh_rw, fresh_rw
        pg.fill('#text', '')
    # 🎬 V0.9.36 Make a film: brief + length -> Qwen's shots (the harness answers for Qwen) -> edit -> plan them all
    film_result = 'skipped'
    if _os_e2e.environ.get('DIRECTOR_FILM_FAKE'):
        pg.evaluate("document.querySelector('#filmBox').open=true")
        pg.fill('#filmBrief', 'Maya gets a call with good news and celebrates.'); pg.select_option('#filmLen', '30')
        opens = pg.evaluate("[...document.querySelectorAll('#filmOpen option')].map(o=>o.value).filter(Boolean)")   # V0.9.38 🎞 opens on your still
        if opens: pg.select_option('#filmOpen', opens[0])
        pg.click('#filmWrite'); pg.wait_for_selector('#filmOut :text("2 shots, about")', timeout=120000)
        if opens:
            first = pg.evaluate("[...document.querySelectorAll('#filmOut select')].filter(x=>(x.title||'').startsWith('🎞'))[0].value")
            assert first == opens[0], ('shot 1 opens on the picture you chose', first, opens[0])
        card = pg.inner_text('#filmOut'); assert "Maya's Call" in card and 'you asked for 0:30' in card and 'short of 0:30' in card, card[:600]
        pg.wait_for_selector('#filmOut :text("No take has been timed")', timeout=30000)               # V0.9.37 ⏱ estimate line (the card's own ⏱ lead-in label came first)
        assert 'No take has been timed' in pg.inner_text('#filmOut'), 'no timings yet: no number'
        assert pg.is_checked('#filmCont'), '🔗 Qwen continuity is on by default'                    # V0.9.37
        pg.uncheck('#filmCont'); pg.wait_for_function("DATA && DATA.settings.film_continuity===false", timeout=20000); pg.check('#filmCont')
        pg.wait_for_function("DATA && DATA.settings.film_continuity!==false", timeout=20000)
        pg.locator('#filmOut button:has-text("✍ Qwen rewrites")').nth(1).click()                   # V0.9.37 ✍ shot 2 again
        pg.locator('#filmOut textarea').nth(0).fill('Maya waits by the window, phone in hand.')   # V0.9.56 changed WHILE Qwen rewrites shot 2
        pg.wait_for_function("document.querySelectorAll('#filmOut textarea')[1] && document.querySelectorAll('#filmOut textarea')[1].value.includes('punches the air')", timeout=60000)
        assert pg.locator('#filmOut textarea').nth(0).input_value() == 'Maya waits by the window, phone in hand.', 'what you changed while Qwen worked is kept'
        pg.evaluate("FILM.shots[0].positions={end:[{who:'Maya',x:0.6,y:0.7,posture:'standing',facing:'camera',on:''}]}; filmCard()")   # V0.9.56 end-only dots (a shot on your picture)
        assert 'positions set' in pg.locator('#filmOut button:has-text("📍")').nth(0).inner_text(), 'end-only dots show as set'
        pg.locator('#filmOut button:has-text("📍")').nth(1).click()                                    # V0.9.56 set shot 2's dots by dragging...
        mk = pg.locator('#filmOut [data-who]').first; mk.wait_for(timeout=10000); bb = mk.bounding_box(); fr = mk.locator('xpath=..').bounding_box()
        pg.mouse.move(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2); pg.mouse.down()
        pg.mouse.move(fr['x'] + fr['width'] * 0.85, fr['y'] + fr['height'] * 0.5, steps=8); pg.mouse.up()
        assert 'positions set' in pg.locator('#filmOut button:has-text("📍")').nth(1).inner_text(), 'the drag counts as setting them'
        pg.locator('#filmOut button:has-text("✍ Qwen rewrites")').nth(1).click()                         # ... then ✍ rewrite that shot
        try: pg.wait_for_function("CLIENT.toasts.filter(x=>x.msg.startsWith('Qwen rewrote')).length>=2", timeout=60000)
        except Exception: raise AssertionError(('second rewrite', pg.evaluate("CLIENT.toasts.map(x=>x.msg)"), pg.evaluate("CLIENT.errors")))
        pg.wait_for_function("FILM.shots[0].positions && (FILM.shots[0].positions.end||[]).length===1", timeout=60000)
        x2 = pg.evaluate("((FILM.shots[1].positions||{}).start||[]).map(r=>r.x)")
        assert x2 and max(x2) > 0.75, ('your dragged dots survive the rewrite', x2, pg.evaluate("FILM.shots[1].positions"))
        assert 'positions set' in pg.locator('#filmOut button:has-text("📍")').nth(1).inner_text(), 'and show as set after it'
        pg.locator('#filmOut textarea').nth(0).fill('Maya paces across the room with her phone to her ear, then turns back.')
        pg.locator('#filmOut button:has-text("Plan all 2 shots")').click()
        pg.wait_for_selector('#filmOut :text("planned as shot")', timeout=180000)
        pg.wait_for_selector('#filmOut button:has-text("Generate the film in order")', timeout=30000)
        planned = pg.inner_text('#filmOut'); assert planned.count('planned as shot') == 2, planned[:800]
        try: pg.wait_for_function("DATA && DATA.shots.some(s=>((s.plans.slice(-1)[0]||{}).text||'').includes('paces across the room'))", timeout=30000)   # the page redraws after planning
        except Exception: pass
        film_shots = [s_ for s_ in pg.evaluate("DATA.shots.map(s=>[s.shot, (s.plans.slice(-1)[0]||{}).text||''])") if 'paces across the room' in s_[1]]
        assert film_shots, 'your edit is what got planned'
        if opens:
            sf1 = pg.evaluate(f"(DATA.shots.find(s=>s.shot==={film_shots[0][0]}).plans.slice(-1)[0]||{{}}).start_frame")
            assert sf1 == opens[0], ('the planned shot 1 opens on your picture', sf1)
        n2 = pg.evaluate("(FILM.planned||{})['2'] && FILM.planned['2'][0]")                         # V0.9.56 ✎ Edit a planned shot: your dots come back
        if n2:
            pg.evaluate(f"editShot(DATA.shots.find(s=>s.shot==={n2}))")
            xs = pg.evaluate("MAINPOS && MAINPOS_USED ? (MAINPOS.value().start||[]).map(r=>r.x) : null")
            assert xs and max(xs) > 0.75, ('✎ Edit brings back the dots it was planned with', xs); print('EDIT_DOTS_OK', xs)
            pg.evaluate("EDIT_TARGET=null; editBanner(); clearMainPos(); $('#text').value=''")
        pg.locator('#filmOut button:has-text("Check the joins")').click()                           # V0.9.37 📍
        pg.wait_for_selector('#filmOut :text("No joins yet")', timeout=60000)
        pg.evaluate("FILM=null; FILM_FOR=null; document.querySelector('#filmOut').innerHTML=''"); pg.evaluate("loadLastFilm()")
        pg.wait_for_selector('#filmOut :text("planned as shot")', timeout=30000)                    # comes back after a reload, still planned
        film_result = planned[:300]
    # ⬆ Update in place (only on a throwaway copy of the package: it really swaps the folder and restarts the server)
    update_result = 'skipped'
    import os as _os
    # V0.9.24: 📝 Describe from photos: the result reaches the Look box even though the page redraws while Qwen works
    maya_card = pg.locator('#cast .card:has(.t:text-is("👤 Maya"))').first
    maya_card.locator('button:has-text("✎ Edit")').click()
    maya_card.locator('button[data-describe]').click()
    pg.evaluate("refresh(false)"); time.sleep(1.0); pg.evaluate("refresh(false)")                 # redraws while it runs
    pg.wait_for_function("(()=>{ const i=document.querySelector('#cast [data-k$=\":desc\"]'); return i && /NEW YORK 88/.test(i.value); })()", timeout=60000)
    describe_ok = pg.locator('#cast input[data-k$=":desc"]').first.input_value()
    # V0.9.20: discard a planned shot that was never generated (two clicks, no browser dialog)
    # V0.9.21 🎭: pick one of your original videos as the movement, plan; the plan says so (then it's discarded below)
    pg.wait_for_function("document.querySelectorAll('#poseSel option').length > 2", timeout=30000)
    pose_opts = pg.locator('#poseSel option').all_inner_texts()
    pg.select_option('#poseSel', index=1); time.sleep(0.2)
    assert pg.is_visible('#poseKnobs') and pg.is_visible('#posePrev'), 'strength and preview show once a movement is picked'
    pg.fill('#text', 'Maya looks out of the window'); pg.click('#planNext'); pg.wait_for_selector('#planNext:not([disabled])', timeout=60000)
    pose_plan = pg.inner_text('#planOut')
    assert '🎭' in pose_plan, pose_plan[:600]
    assert pg.input_value('#poseSel') == '', 'the movement choice is cleared after planning'
    pg.wait_for_selector('#shots button:has-text("🗑 Discard shot")', timeout=30000)
    shots_before = pg.locator('#shots .card').count()
    pg.locator('#shots button:has-text("🗑 Discard shot")').first.click()
    pg.locator('#shots button:has-text("Sure? click again")').first.click()
    pg.wait_for_selector('#toast:has-text("discarded")', timeout=30000); discard_msg = pg.inner_text('#toast')
    pg.wait_for_function(f"document.querySelectorAll('#shots .card').length === {shots_before - 1}", timeout=30000)
    # V0.9.25: 🎲 Another take on a shot card = one more take of that shot with a new seed
    pg.wait_for_selector('#shots button:has-text("🎲 Another take")', timeout=30000)   # only on shots the Director planned
    pg.locator('#shots button:has-text("🎲 Another take")').first.click()
    pg.wait_for_selector('#toast:has-text("new seed")', timeout=60000); another_take = pg.inner_text('#toast')
    if _os.environ.get('DIRECTOR_E2E_UPDATE') == '1':
        import hashlib as _h, zipfile as _zf2, shutil as _sh
        PK = Path(__file__).resolve().parents[1]; uz = MEDIA / 'update_test.zip'
        man = json.loads((PK / 'package_manifest.json').read_text()); new_readme = (PK / 'README.md').read_text() + '\nUPDATED_BY_E2E\n'
        man['files']['README.md'] = _h.sha256(new_readme.encode()).hexdigest()
        with _zf2.ZipFile(uz, 'w') as z:
            z.writestr('ComfyUI-DirectorStudio/package_manifest.json', json.dumps(man)); z.writestr('ComfyUI-DirectorStudio/README.md', new_readme)
            for rel in man['files']:
                if rel != 'README.md' and not rel.startswith('models/'): z.write(PK / rel, 'ComfyUI-DirectorStudio/' + rel)   # small zip: models come from the installed copy
        pg.set_viewport_size({'width': 1440, 'height': 1000}); pg.evaluate("document.querySelector('#updBox').open=true")
        pg.set_input_files('#updFile', str(uz)); pg.click('#updCheck'); pg.wait_for_selector('#updOut:has-text("file(s) change")', timeout=120000)
        checked = pg.inner_text('#updOut'); pg.click('#updGo'); pg.wait_for_selector('#updOut button:has-text("Restart ComfyUI")', timeout=240000)
        installed_msg = pg.inner_text('#updOut')
        pg.on('dialog', lambda d: d.accept())                 # 'ComfyUI is busy, restart anyway?' (the stub may still list a job)
        with pg.expect_navigation(timeout=180000): pg.click('#updOut button:has-text("Restart ComfyUI")')
        pg.wait_for_selector('#health.ok, #health.warn', timeout=60000)
        kept = [p.name for p in (MEDIA / 'DirectorBackups').iterdir()] if (MEDIA / 'DirectorBackups').is_dir() else []
        update_result = {'checked': checked, 'installed': installed_msg[:300], 'readme_updated': 'UPDATED_BY_E2E' in (PK / 'README.md').read_text(),
                         'kept': kept, 'project_still_there': pg.evaluate("document.querySelector('#project').value")}
    fresh_frees = json.loads(pg.evaluate("fetch('/harness/frees').then(r=>r.text())"))
    assert fresh_frees and all(f['body'] == {'unload_models': True, 'free_memory': True} and f['running'] for f in fresh_frees), fresh_frees
    assert len({f['running'][0] for f in fresh_frees}) == len(fresh_frees), 'one free per running take'
    fresh_frees = len(fresh_frees)
    print(json.dumps({'health': health, 'emotion_chips': n_emotions, 'chips_reset_after_plan': chips_after == 0, 'learned': learned[:160],
                      'qwen_badges': qwen_badges, 'story': story[:500], 'import_button_visible_without_source': import_btn_visible, 'last_frame_refusal': refused[:300], 'numbered_thumbs': numbered_thumbs, 'restored_after_reload': restored, 'progress_seen': progress_seen[:200], 'gen_error': gen_error[:300], 'storyboard': board[:200], 'ranked': ranked[:200], 'backup_files': backup_files,
                      'export_files': export_names, 'identity_models_ok': identity_models, 'background_from_people': bg_people[:300], 'plan4_with_lora': res4[:500],
                      'maya_ref_thumbs': maya_refs, 'plan1': res1[:400], 'plan2': res2[:400], 'timeline': tl, 'after_nudge': tl2, 'after_undo': tl3,
                      'movie_seconds': dur, 'leo_cards_after_double_click': leo_cards, 'duplicate_name_message': dup_msg, 'who_row': who_row,
                      'fresh_frees': fresh_frees, 'rewrite': rewrite_result, 'check': check_result, 'two_people_plan': two_people[:600], 'simple_default': simple_default, 'report_files': rep_names, 'framing_hidden_in_simple': framing_hidden_in_simple, 'full_after_click': full_after_click, 'extend_ok': extend_ok, 'voice_summary': voice_summary, 'voice_in_plan': 'voice: Maya' in voice_plan, 'chain_status': chain_status[:300], 'update': update_result, 'scene': scene[:600], 'scene_ask': scene_ask, 'chain_ask': [x[:300] for x in chain_ask], 'preflights': len(preflights), 'typing_kept': typing_kept, 'chosen_after_redraw': chosen_after_redraw, 'line_order': line_order, 'lines_sent': lines_sent[:300], 'discard': discard_msg, 'another_take': another_take, 'clip_line': clip_line, 'describe': describe_ok, 'pose_options': pose_opts, 'pose_plan': pose_plan[:300], 'film': film_result, 'js_errors': errors}, indent=1))
    b.close()
