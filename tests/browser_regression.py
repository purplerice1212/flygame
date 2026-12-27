"""Real Chromium UI/AI regressions. CI uses HTTP and real browser localStorage.
FLYCHESS_INLINE=1 supports restricted visual checks; storage tests are explicitly
skipped in that mode, never replaced with a mock storage backend.
"""
import functools
import http.server
import json
import os
from pathlib import Path
import re
import threading
import unittest
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
GAME_ROOT=Path(os.environ.get('FLYCHESS_GAME_ROOT',str(ROOT/'dist'))).resolve()
OUT=Path(os.environ.get('FLYCHESS_EVIDENCE',str(ROOT/'test-results')))
INLINE=os.environ.get('FLYCHESS_INLINE')=='1'
OUT.mkdir(parents=True,exist_ok=True)
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
class BrowserRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (GAME_ROOT/'index.html').is_file():
            raise RuntimeError('Build the playable package first with npm run build, or set FLYCHESS_GAME_ROOT for source development.')
        cls.pw=sync_playwright().start()
        executable=os.environ.get('CHROMIUM_PATH')
        cls.browser=cls.pw.chromium.launch(headless=True,**({'executable_path':executable} if executable else {}))
        cls.server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(QuietHandler,directory=str(GAME_ROOT)))
        cls.url=f'http://127.0.0.1:{cls.server.server_port}/skybound_flight_chess_interface.html'
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.html=(GAME_ROOT/'skybound_flight_chess_interface.html').read_text()
        if INLINE:
            cls.html=re.sub(r'<link rel="stylesheet" href="([^"]+)">',lambda m:'<style>'+(GAME_ROOT/m[1]).read_text()+'</style>',cls.html)
            cls.html=re.sub(r'<script src="([^"]+)"></script>',lambda m:'<script>'+(GAME_ROOT/m[1]).read_text()+'</script>',cls.html)
    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.pw.stop();cls.server.shutdown();cls.server.server_close()
    def setUp(self):
        self.context=self.browser.new_context(viewport={'width':1440,'height':1080},reduced_motion='reduce',accept_downloads=True)
        self.page=self.context.new_page();self.page.set_default_timeout(8000)
        self.errors=[]
        self.page.on('console',lambda m:print(m.text,flush=True) if m.text.startswith('SIM ') else None)
        self.page.on('pageerror',lambda e:self.errors.append(str(e)))
        self.page.clock.install()
        if INLINE:self.page.set_content(self.html,wait_until='load')
        else:self.page.goto(self.url,wait_until='load')
    def tearDown(self):
        if self.errors:self.page.screenshot(path=str(OUT/(self._testMethodName+'-error.png')),full_page=True)
        self.context.close();self.assertEqual(self.errors,[],'Browser JavaScript exceptions')
    def start(self,count=2,types=None,preset='custom'):
        self.page.locator('#playerCount').select_option(str(count))
        for i in range(count):self.page.locator('[data-player-card]').nth(i).locator('[data-type]').select_option((types or ['human']*count)[i])
        self.page.locator(f'input[name="preset"][value="{preset}"]').check()
        self.page.locator('#btn-start').click();self.page.clock.fast_forward(400)
        self.assertEqual(self.page.evaluate('App.state.view'),'game');self.assertTrue(self.page.evaluate('App.state.boardAudit.ok'))
    def dice(self,value):
        self.page.evaluate('(v)=>{window.__realRandom=Math.random;Math.random=()=> (v-0.5)/6;}',value)
        self.page.locator('#btn-roll').click();self.page.evaluate('Math.random=window.__realRandom')
    def move(self,index=0):
        self.page.locator('#movables button').nth(index).click();self.page.clock.run_for(600)
    def fixture(self,js):
        self.page.evaluate('App.cancelPendingActions();App.state.dice=null;App.state.legalMoves=[];'+js+';App.redrawPieces();App.updateTurnUI();');self.page.clock.fast_forward(400)
    def test_29_runway_and_turn_choices(self):
        self.page.set_viewport_size(dict(width=390,height=844))
        self.start(4)
        self.assertEqual(self.page.locator('[data-runway-slot]').count(),16)
        self.dice(6)
        self.assertEqual(self.page.locator('.ready-plane').count(),4)
        self.move()
        self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos'),dict(kind='runway',idx=0))
        self.dice(2)
        self.assertEqual(self.page.locator('.ready-plane').count(),1)
        self.assertNotIn('可起飛',self.page.inner_text('#flight-turn'))
        self.move()
        self.fixture("App.state.turn='P1'")
        self.dice(2)
        status=self.page.inner_text('#flight-turn')
        for text in ['紅隊','擲到 2 點','可起飛 2、3、4 號','可行 1 號']:
            self.assertIn(text,status)
        self.page.locator('.playfield').screenshot(path=str(OUT/'mixed-choices.png'))
        self.move()
        self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos.kind'),'track')

    def test_30_battle_default_zoom_and_penalty(self):
        p=self.page
        p.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(p.is_checked('[name=preset][value=battle]'))
        p.locator('#preset-options').screenshot(path=str(OUT/'battle-options.png'))
        p.click('#btn-start')
        p.clock.run_for(400)
        r=p.evaluate('App.state.rules')
        self.assertTrue(r['safeRunway'] and r['specials']['enabled'] and r['tripleSixPenalty'] and r['returnLeaderOnTripleSix'])
        self.assertEqual((r['takeoff'],r['finishExact']),('even','bounceBack'))
        self.dice(2)
        p.locator('.playfield').screenshot(path=str(OUT/'battle-board.png'))
        p.click('#zoom-board')
        self.assertTrue(p.evaluate("document.querySelector('#board-window').scrollWidth>innerWidth"))
        p.locator('.playfield').screenshot(path=str(OUT/'battle-zoom.png'))
        p.click('#zoom-board')
        self.assertLessEqual(p.evaluate('document.documentElement.scrollWidth'),390)
        self.fixture("App.state.pieces.P1[0].pos=GameRules.Pos.track(8);App.state.pieces.P1[1].pos=GameRules.Pos.home(3);App.state.pieces.P1[2].pos=GameRules.Pos.finished();App.state.consecutiveSixes.P1=2")
        self.dice(6)
        self.assertEqual(p.evaluate('App.state.pieces.P1.map(pc=>pc.pos.kind)'),['track','base','finished','base'])
        self.assertEqual(p.evaluate('App.state.turn'),'P2')
        self.assertTrue(p.evaluate("JSON.parse(localStorage.getItem('ac_save_v1')).state.rules.returnLeaderOnTripleSix"))
    def test_01_mouse_move_and_undo(self):
        self.start();self.dice(2);self.assertGreater(self.page.locator('#movables button').count(),0);self.move()
        self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos.kind'),'runway')
        self.page.locator('#btn-undo').click();self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos.kind'),'base');self.assertEqual(self.page.evaluate('App.state.dice'),2)
    def test_02_keyboard_loop(self):
        self.start();self.page.evaluate('Math.random=()=>0.2');self.page.keyboard.press('Space');self.page.keyboard.press('1');self.page.clock.run_for(600)
        self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos.kind'),'runway');self.page.keyboard.press('u');self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos.kind'),'base')
    def test_03_animation_cannot_mutate_restarted_game(self):
        self.page.emulate_media(reduced_motion='no-preference');self.start();self.dice(2);self.page.locator('#movables button').first.click()
        self.assertTrue(self.page.evaluate('App.state.animating'));self.page.locator('#btn-restart').click();self.page.clock.run_for(1600)
        self.assertTrue(self.page.evaluate("Object.values(App.state.pieces).flat().every(p=>p.pos.kind==='base')"));self.assertEqual(self.page.evaluate('App.state.turn'),'P1')
    def test_04_stale_no_move_timer_cancelled_on_restart(self):
        self.start();self.dice(1);self.page.locator('#btn-restart').click();self.page.clock.run_for(1600)
        self.assertEqual(self.page.evaluate('App.state.turn'),'P1');self.assertIsNone(self.page.evaluate('App.state.dice'))
    def test_05_capture_returns_enemy_to_its_slot(self):
        self.start();self.fixture("App.state.rules.ownColorJump.enabled=false;App.state.rules.dashedFlight.enabled=false;App.state.rules.specials.enabled=false;App.state.pieces.P1[0].pos=GameRules.Pos.track(4);App.state.pieces.P2[0].pos=GameRules.Pos.track(5)")
        self.dice(1);self.move();self.assertEqual(self.page.evaluate('App.state.pieces.P2[0].pos'),{'kind':'base','slot':0});self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos.idx'),5)
    def test_06_trap_skips_rotation_not_immediate_extra_roll(self):
        self.start();self.fixture("App.state.rules.ownColorJump.enabled=false;App.state.rules.dashedFlight.enabled=false;App.state.pieces.P1[0].pos=GameRules.Pos.track(6)")
        self.dice(6);self.move();self.assertEqual(self.page.evaluate('App.state.turn'),'P1');self.assertEqual(self.page.evaluate('App.state.skipTurns.P1'),1)
        self.dice(1);self.move();self.assertEqual(self.page.evaluate('App.state.turn'),'P2')
        self.dice(1);self.page.clock.run_for(1600);self.assertEqual(self.page.evaluate('App.state.turn'),'P2');self.assertEqual(self.page.evaluate('App.state.skipTurns.P1'),0)
    def test_07_winner_dialog_and_restart(self):
        self.start();self.fixture("App.state.pieces.P1.slice(0,3).forEach(p=>p.pos=GameRules.Pos.finished());App.state.pieces.P1[3].pos=GameRules.Pos.home(4)")
        self.dice(1);self.move();self.assertTrue(self.page.locator('#dialog-victory').is_visible());self.assertEqual(self.page.evaluate('App.state.winner'),'P1')
        self.page.locator('#dialog-victory [data-action="restart"]').click();self.assertTrue(self.page.evaluate("Object.values(App.state.pieces).flat().every(p=>p.pos.kind==='base')"));self.assertIsNone(self.page.evaluate('App.state.winner'))
    def test_08_duplicate_colours_do_not_start(self):
        self.page.locator('[data-player-card]').nth(1).locator('[data-color]').select_option('red');self.page.locator('#btn-start').click();self.assertEqual(self.page.evaluate('App.state.view'),'lobby')
        self.assertTrue(self.page.locator('#lobby-feedback').is_visible())
        self.assertIn('玩家顏色不可重複',self.page.locator('#lobby-feedback').inner_text())
        self.page.screenshot(path=str(OUT/'lobby-validation.png'),full_page=True)
    def test_09_ai_timer_is_deduplicated_and_each_difficulty_moves(self):
        for difficulty in ['easy','normal','hard']:
            if self.page.evaluate('App.state.view')=='game':self.page.locator('#btn-lobby').click()
            self.page.locator('[data-player-card]').first.locator('[data-type]').select_option('ai')
            self.page.locator('[data-player-card]').first.locator('[data-difficulty]').select_option(difficulty)
            self.page.evaluate('Math.random=()=>0.2');self.start(types=['ai','human']);self.page.evaluate('for(let i=0;i<20;i++)App.maybeAutoPlayIfAI()');self.page.clock.run_for(1800)
            self.assertEqual(self.page.evaluate("App.state.pieces.P1.filter(p=>p.pos.kind!=='base').length"),1);self.assertEqual(self.page.evaluate('App.state.turn'),'P2')
    def test_10_themes_debug_overlay_and_mobile_layout(self):
        self.start(4)
        for width in [320,390,768,1440]:
            self.page.set_viewport_size({'width':width,'height':1080 if width>700 else 844});self.page.clock.run_for(350)
            self.assertLessEqual(self.page.evaluate('document.documentElement.scrollWidth'),width)
            self.page.locator('#btn-settings').click();self.assertLessEqual(self.page.locator('#dialog-settings').bounding_box()['width'],width);self.page.locator('#dialog-settings button[value="cancel"]').click()
        for theme in ['light','high','dark']:
            self.page.locator('#btn-settings').click();self.page.locator('#theme').select_option(theme);self.page.locator('#board-debug').check();self.page.locator('#dialog-settings button[value="cancel"]').click()
            self.assertEqual(self.page.locator('.board-debug text').count(),52);self.assertTrue(self.page.evaluate('App.state.boardAudit.ok'))
            self.page.locator('svg.board').screenshot(path=str(OUT/f'board-{theme}.png'))
        self.page.locator('#btn-settings').click();self.page.locator('#board-debug').uncheck();self.page.locator('#dialog-settings button[value="cancel"]').click()
        self.page.evaluate("App.cancelPendingActions(); App.showTurnPrompt('');")
        self.page.locator('svg.board').screenshot(path=str(OUT/'board.png'));self.page.screenshot(path=str(OUT/'desktop.png'),full_page=True)
        self.page.set_viewport_size({'width':390,'height':844});self.page.clock.run_for(350);self.page.screenshot(path=str(OUT/'mobile.png'),full_page=True)
    @unittest.skipIf(INLINE,'real persistence requires a hosted origin; exercised in CI')
    def test_11_real_save_reload_and_corrupt_save(self):
        self.start();self.dice(2);self.move();self.assertTrue(self.page.evaluate('App.saveGame()'));before=self.page.evaluate('JSON.stringify(App.state.pieces)')
        self.page.reload(wait_until='load');self.page.locator('#btn-continue').click();self.assertEqual(self.page.evaluate('JSON.stringify(App.state.pieces)'),before)
        self.page.evaluate("localStorage.setItem('ac_save_v1','corrupt')");self.page.reload(wait_until='load');self.assertTrue(self.page.locator('#btn-continue').is_disabled());self.assertEqual(self.page.evaluate("localStorage.getItem('ac_save_v1')"),'corrupt')
    @unittest.skipIf(INLINE,'native download/import tested on the hosted origin in CI')
    def test_12_export_and_import_save_file(self):
        self.start();self.dice(2);self.move();before=self.page.evaluate('JSON.stringify(App.state.pieces)');self.page.locator('#btn-settings').click()
        with self.page.expect_download() as download:self.page.locator('#btn-export').click()
        file=OUT/'exported-save.json';download.value.save_as(file);self.assertEqual(json.loads(file.read_text())['version'],'skybound-variant-v2')
        self.page.locator('#dialog-settings button[value="cancel"]').click();self.page.locator('#btn-restart').click();self.page.locator('#btn-settings').click();self.page.locator('#save-import').set_input_files(str(file))
        self.page.wait_for_function("!document.querySelector('#dialog-settings').open");self.assertEqual(self.page.evaluate('JSON.stringify(App.state.pieces)'),before)
    def test_13_dialog_blocks_keyboard_and_pauses_timer(self):
        self.start()
        # Keep elapsed time between opening/closing the dialog independent of the test host.
        self.page.clock.pause_at(self.page.evaluate('new Date(Date.now()+2000).toISOString()'))
        self.page.evaluate('App.state.rules.turnTimerSec=1;App.beginTurnTimer();Math.random=()=>0.2')
        self.page.locator('#btn-settings').click();self.page.keyboard.press('Space');self.page.clock.run_for(3000);self.assertIsNone(self.page.evaluate('App.state.dice'))
        self.page.locator('#dialog-settings button[value="cancel"]').click();self.page.clock.run_for(1200);self.assertIsNotNone(self.page.evaluate('App.state.dice'))
    def test_14_plane_art_is_centred_and_grid_tiles_not_rotated(self):
        self.start(4);self.assertEqual(self.page.locator('#layer-pieces use.plane-token').count(),16)
        self.assertTrue(self.page.evaluate("[...document.querySelectorAll('use.plane-token')].every(n=>n.getAttribute('x')==='0'&&n.getAttribute('y')==='0')"));self.assertEqual(self.page.locator('[data-track-index]').count(),52)
        self.assertTrue(self.page.evaluate("[...document.querySelectorAll('[data-tile-face]')].every(n=>!n.hasAttribute('transform'))"))
    def test_15_twenty_seeded_ai_selected_complete_games(self):
        self.start(4)
        results=self.page.evaluate('''async()=>{
          const results=[];
          for(let run=0;run<20;run++){
            console.log('SIM start '+run);
            let seed=run+1;Math.random=()=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296;};
            const count=2+run%3,difficulty=['easy','normal','hard'][run%3];
            App.toLobby();App.$.playerCount.value=String(count);App.renderLobbyPlayers(count);
            App.$.playerList.querySelectorAll('[data-type]').forEach(n=>n.value='human');
            App.$.formSetup.querySelector('input[name="preset"][value="custom"]').checked=true;
            App.startGame();App.applyPreset(['classic','fast','family','custom'][run%4]);
            let steps=0;
            while(App.state.turn&&steps<2400){
              document.querySelectorAll('dialog[open]').forEach(d=>d.close());
              if(App.state.dice==null)App.rollDice('system');
              if(App.state.dice==null){steps++;continue;}
              if(App.state.legalMoves.length){
                const move=App.chooseAIMove({difficulty});
                if(!App.state.legalMoves.includes(move))throw new Error('AI selected a non-legal move');
                await App.applyMove(move,'system');
              }else App.finishNoMoveTurn();
              steps++;
            }
            if(App.state.turn||App.state.finishOrder.length!==count)throw new Error('Incomplete game '+run+' after '+steps+' actions');
            console.log('SIM completed '+run+' actions '+steps);
            results.push({seed:run+1,players:count,difficulty,preset:['classic','fast','family','custom'][run%4],actions:steps,winner:App.state.winner});
            App.cancelPendingActions();
          }
          return results;
        }''')
        (OUT/'complete-games.json').write_text(json.dumps(results,indent=2));self.assertEqual(len(results),20)

    @unittest.skipIf(INLINE,'real persistence/download regression requires a hosted origin')
    def test_16_long_six_streak_autosave_reload_export_and_import(self):
        self.page.locator("#rules-advanced summary").click()
        for name in ['tripleSixPenalty','ownColorJumpEnabled','dashedFlightEnabled','specialsEnabled']:
            self.page.locator(f'[name="{name}"]').uncheck()
        self.start()
        for streak in range(1,7):
            self.dice(6)
            saved=self.page.evaluate("JSON.parse(localStorage.getItem('ac_save_v1')).state")
            self.assertEqual(saved['consecutiveSixes']['P1'],streak)
            self.assertEqual(saved['dice'],6)
            if streak<6:
                self.move()
                self.assertEqual(self.page.evaluate("JSON.parse(localStorage.getItem('ac_save_v1')).state.consecutiveSixes.P1"),streak)
        before=self.page.evaluate('App.snapshot()')
        self.page.locator('#btn-settings').click()
        with self.page.expect_download() as download:
            self.page.locator('#btn-export').click()
        exported=OUT/'six-streak-save.json';download.value.save_as(exported)
        self.assertEqual(json.loads(exported.read_text())['state']['consecutiveSixes']['P1'],6)
        self.page.reload(wait_until='load');self.page.locator('#btn-continue').click();self.page.clock.run_for(400)
        self.assertEqual(self.page.evaluate('App.state.pieces'),before['pieces'])
        self.assertEqual(self.page.evaluate('App.state.consecutiveSixes.P1'),6)
        self.assertEqual(self.page.evaluate('App.state.dice'),6)
        self.move();self.dice(6)
        self.assertEqual(self.page.evaluate('App.state.consecutiveSixes.P1'),7)
        self.page.locator('#btn-settings').click();self.page.locator('#save-import').set_input_files(str(exported))
        self.page.wait_for_function("!document.querySelector('#dialog-settings').open");self.page.clock.run_for(400)
        self.assertEqual(self.page.evaluate('App.state.consecutiveSixes.P1'),6)
        self.assertEqual(self.page.evaluate('App.state.pieces'),before['pieces'])
        self.move();self.dice(2);self.move()
        self.assertEqual(self.page.evaluate('App.state.turn'),'P2')
        self.assertEqual(self.page.evaluate('App.state.consecutiveSixes.P1'),0)

    def test_17_third_six_still_ends_the_turn_when_penalty_enabled(self):
        self.page.locator("#rules-advanced summary").click()
        for name in ['ownColorJumpEnabled','dashedFlightEnabled','specialsEnabled']:
            self.page.locator(f'[name="{name}"]').uncheck()
        self.page.locator('[name="tripleSixPenalty"]').check();self.start()
        for _ in range(2):self.dice(6);self.move()
        before=self.page.evaluate('App.state.pieces')
        self.dice(6)
        self.assertEqual(self.page.evaluate('App.state.turn'),'P2')
        self.assertEqual(self.page.evaluate('App.state.pieces'),before)
        self.assertEqual(self.page.evaluate('App.state.consecutiveSixes.P1'),0)
        self.assertIsNone(self.page.evaluate('App.state.dice'))

    def test_18_countdown_does_not_advance_during_capture_animation(self):
        self.page.emulate_media(reduced_motion='no-preference');self.start(3)
        self.fixture("App.state.rules.ownColorJump.enabled=false;App.state.rules.dashedFlight.enabled=false;App.state.rules.specials.enabled=false;App.state.rules.animSpeed='slow';App.state.rules.turnTimerSec=1;App.state.pieces.P1[0].pos=GameRules.Pos.track(4);App.state.pieces.P2[0].pos=GameRules.Pos.track(5)")
        self.dice(1);self.page.locator('#movables button').first.click();self.page.clock.run_for(1100)
        self.assertTrue(self.page.evaluate('App.state.animating'))
        self.assertEqual(self.page.evaluate('App.state.turn'),'P1')
        self.page.clock.run_for(350)
        self.assertFalse(self.page.evaluate('App.state.animating'))
        self.assertEqual(self.page.evaluate('App.state.turn'),'P2')
        self.assertEqual(self.page.evaluate('App.state.pieces.P2[0].pos.kind'),'base')

    def test_19_expired_bonus_choice_does_not_lock_next_player(self):
        self.start()
        self.fixture("App.state.rules.specials.enabled=false;App.state.rules.turnTimerSec=1;App.state.pieces.P1[1].pos=GameRules.Pos.track(5);App.state.dice=1;App.state.bonusSelecting=true;App.state.pendingBonus={dice:1,pieceIndex:0,restrict:'others',description:'選另一架飛機',autoResolve:false};App.state.pendingExtraTurn=true")
        self.page.evaluate('App.beginTurnTimer()');self.page.clock.run_for(1400)
        self.assertEqual(self.page.evaluate('App.state.turn'),'P2')
        self.assertFalse(self.page.evaluate('App.state.bonusSelecting'))
        self.assertIsNone(self.page.evaluate('App.state.pendingBonus'))
        self.assertFalse(self.page.evaluate('App.state.pendingExtraTurn'))
        self.page.evaluate('App.state.rules.turnTimerSec=0;App.clearTurnTimer()')
        self.dice(2);self.move()
        self.assertEqual(self.page.evaluate('App.state.pieces.P2[0].pos.kind'),'runway')

    def test_20_entry_page_and_touch_controls(self):
        self.context.close()
        self.context=self.browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,reduced_motion='reduce')
        self.page=self.context.new_page();self.page.set_default_timeout(8000);self.page.on('pageerror',lambda e:self.errors.append(str(e)));self.page.clock.install()
        if INLINE:self.page.set_content(self.html,wait_until='load')
        else:self.page.goto(self.url.replace('skybound_flight_chess_interface.html','index.html'),wait_until='load')
        self.page.locator('#btn-start').tap();self.page.clock.run_for(400)
        self.page.evaluate('Math.random=()=>0.2');self.page.locator('#btn-roll').tap();self.page.locator('#movables button').first.tap();self.page.clock.run_for(600)
        self.assertEqual(self.page.evaluate('App.state.pieces.P1[0].pos.kind'),'runway')
        self.assertLessEqual(self.page.evaluate('document.documentElement.scrollWidth'),390)
        self.page.locator(".tips summary").tap()
        self.assertIn('觸控、滑鼠、鍵盤皆可',self.page.locator('#hint-card').inner_text())

    @unittest.skipIf(INLINE,'storage failure recovery and native download require a hosted origin')
    def test_21_storage_failure_is_visible_and_export_remains_available(self):
        self.start()
        self.page.evaluate("()=>{window.__setItem=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw new DOMException('Quota exceeded','QuotaExceededError')};}")
        self.dice(2);self.move()
        self.assertEqual(self.page.locator('#save-status').get_attribute('data-state'),'error')
        self.assertTrue(self.page.locator('#save-status').is_visible())
        self.page.locator('#btn-settings').click()
        with self.page.expect_download() as download:self.page.locator('#btn-export').click()
        exported=OUT/'storage-failure-backup.json';download.value.save_as(exported)
        self.assertEqual(json.loads(exported.read_text())['state']['pieces']['P1'][0]['pos']['kind'],'runway')
        self.page.locator('#dialog-settings button[value="cancel"]').click()
        self.page.evaluate('Storage.prototype.setItem=window.__setItem;App.saveGame()')
        self.assertEqual(self.page.locator('#save-status').get_attribute('data-state'),'saved')
        self.assertFalse(self.page.evaluate('App._storageWarning'))

    @unittest.skipIf(INLINE,'real persisted game must remain unchanged while editing setup')
    def test_22_lobby_setup_cannot_overwrite_or_export_over_the_paused_game(self):
        self.start();self.dice(2);self.move()
        original=self.page.evaluate("localStorage.getItem('ac_save_v1')")
        self.page.locator('#btn-lobby').click();self.page.locator('input[name="preset"][value="classic"]').check()
        self.page.locator('#btn-settings').click();self.page.locator('#theme').select_option('light')
        self.assertEqual(self.page.evaluate("localStorage.getItem('ac_save_v1')"),original)
        with self.page.expect_download() as download:self.page.locator('#btn-export').click()
        exported=OUT/'paused-game-save.json';download.value.save_as(exported)
        self.assertEqual(json.loads(exported.read_text())['state'],json.loads(original)['state'])
        self.page.locator('#dialog-settings button[value="cancel"]').click();self.page.locator('#btn-continue').click()
        self.assertFalse(self.page.evaluate('App.state.rules.tripleSixPenalty'))
        self.assertEqual(self.page.evaluate('App.state.pieces'),json.loads(original)['state']['pieces'])

    def test_23_invalid_import_is_visible_and_preserves_current_game(self):
        self.start();self.dice(2);self.move();before=self.page.evaluate('App.snapshot()')
        self.page.locator('#btn-settings').click()
        self.page.locator('#save-import').set_input_files({'name':'invalid.json','mimeType':'application/json','buffer':b'{invalid'})
        self.page.wait_for_function("document.querySelector('.dialog-feedback').textContent.includes('無法匯入')")
        self.assertTrue(self.page.locator('.dialog-feedback').is_visible())
        self.assertEqual(self.page.evaluate('App.snapshot()'),before)
        self.page.screenshot(path=str(OUT/'import-feedback.png'),full_page=True)


    def test_24_turn_instruction_does_not_shift_board_or_scroll(self):
        self.start()
        measure="""() => {
          const board=document.querySelector('.board-wrap').getBoundingClientRect();
          const panel=document.querySelector('#view-game aside').getBoundingClientRect();
          return {
            boardTop:board.top, boardHeight:board.height,
            panelTop:panel.top, pageHeight:document.documentElement.scrollHeight,
            scrollTop:window.scrollY
          };
        }"""
        message='🛫 下一位玩家：請按 Space 擲骰，再選擇飛機移動。即使這個提示換行，棋盤也應保持原位。'
        for width,height in [(1440,900),(768,900),(390,844),(320,640)]:
            with self.subTest(width=width):
                self.page.set_viewport_size({'width':width,'height':height})
                self.page.clock.run_for(350)
                self.page.evaluate("App.showTurnPrompt('')")
                before=self.page.evaluate(measure)
                self.page.evaluate("(text)=>App.showTurnPrompt(text,{duration:900,force:true})",message)
                banner=self.page.locator('#turn-banner')
                self.assertTrue(banner.is_visible())
                self.assertTrue(self.page.evaluate("""() => {const tip=document.querySelector("#turn-banner").getBoundingClientRect(); return tip.top >= document.querySelector("#btn-roll").getBoundingClientRect().bottom && tip.bottom <= document.querySelector(".tips").getBoundingClientRect().top}"""))
                self.assertEqual(self.page.evaluate("getComputedStyle(document.querySelector('#turn-banner')).pointerEvents"),'none')
                rect=banner.bounding_box()
                self.assertGreaterEqual(rect['x'],-1)
                self.assertGreaterEqual(rect['y'],-1)
                self.assertLessEqual(rect['x']+rect['width'],width+1)
                self.assertLessEqual(rect['y']+rect['height'],height+1)
                during=self.page.evaluate(measure)
                for key in before:
                    self.assertAlmostEqual(during[key],before[key],places=2,msg=f'{width}px: {key} moved when prompt appeared')
                if width in (1440,390):
                    self.page.screenshot(path=str(OUT/f'turn-prompt-{width}.png'))
                self.page.clock.run_for(1300)
                self.assertTrue(banner.is_hidden())
                after=self.page.evaluate(measure)
                for key in before:
                    self.assertAlmostEqual(after[key],before[key],places=2,msg=f'{width}px: {key} moved when prompt disappeared')

    def test_25_trial_capture_and_undo(self):
        self.page.set_viewport_size(dict(width=390,height=844))
        self.start()
        self.fixture("App.state.rules.ownColorJump.enabled=false;App.state.rules.dashedFlight.enabled=false;App.state.rules.specials.enabled=false;App.state.pieces.P1[0].pos=GameRules.Pos.track(4);App.state.pieces.P2[0].pos=GameRules.Pos.track(5)")
        self.page.check('#trial')
        self.dice(1)
        before=self.page.evaluate('App.snapshot()')
        self.page.click('#movables button')
        self.assertIn('藍隊',self.page.inner_text('#forecast'))
        self.assertEqual(self.page.evaluate('App.snapshot()'),before)
        self.page.screenshot(path=str(OUT/'trial.png'))
        self.page.click('#cancel-flight')
        self.assertTrue(self.page.is_hidden('#choice'))
        self.page.keyboard.press('1')
        self.assertTrue(self.page.is_visible('#choice'))
        self.page.keyboard.press('Enter')
        self.page.clock.run_for(1200)
        self.assertEqual(self.page.evaluate('App.state.journal.stats.P1.hits'),1)
        after=self.page.evaluate('App.snapshot()')
        self.page.click('#moments')
        self.page.click('#clips button')
        self.assertTrue(self.page.is_visible('#replay-label'))
        self.assertEqual(self.page.evaluate('App.snapshot()'),after)
        self.page.click('#btn-undo')
        self.assertEqual(self.page.evaluate('App.state.journal.clips.length'),0)
        self.assertTrue(self.page.is_hidden('#replay-label'))

    def test_26_pass_and_resume(self):
        self.page.set_viewport_size(dict(width=390,height=844))
        self.start()
        self.fixture("App.state.pieces.P1.slice(0,3).forEach(p=>p.pos=GameRules.Pos.finished());App.state.pieces.P1[3].pos=GameRules.Pos.home(4)")
        self.dice(1);self.move()
        self.page.screenshot(path=str(OUT/'pass.png'))
        self.assertIn('第 1 名',self.page.get_attribute('#ticket','aria-label'))
        self.page.check('#private-pass')
        self.assertNotIn('Mandy',self.page.get_attribute('#ticket','aria-label'))
        self.page.select_option('#passenger','P2')
        with self.page.expect_download() as d:self.page.click('#download-pass')
        d.value.save_as(OUT/'passenger.png')
        self.assertTrue((OUT/'passenger.png').read_bytes().startswith(b'\x89PNG'))
        self.page.click('#replay-win')
        self.assertTrue(self.page.is_visible('#replay-label'))
        self.page.reload()
        self.page.click('#btn-continue')
        self.page.click('#passes')
        self.assertIn('行棋 1',self.page.get_attribute('#ticket','aria-label'))
        self.page.click('#dialog-victory [data-action="restart"]')
        self.assertTrue(self.page.is_hidden('#passes'))
        self.assertEqual(self.page.evaluate('App.state.journal.clips.length'),0)

    def test_27_trial_reroute_and_replay(self):
        self.page.emulate_media(reduced_motion='no-preference')
        self.start()
        self.page.check('#trial')
        self.dice(2)
        self.page.locator('#movables button').nth(0).click()
        self.page.locator('#movables button').nth(2).click()
        self.assertIn('3 號',self.page.inner_text('#forecast'))
        self.page.click('#confirm-flight')
        self.page.clock.run_for(1000)
        self.assertEqual(self.page.evaluate('App.state.pieces.P1[2].pos.kind'),'runway')
        self.page.click('#btn-replay-last')
        self.page.clock.run_for(400)
        self.assertTrue(self.page.is_visible('#replay-label'))
        self.page.screenshot(path=str(OUT/'replay.png'))
        self.page.clock.run_for(4000)
        self.assertTrue(self.page.is_hidden('#replay-label'))
    def test_28_auto_replay_capture_and_victory(self):
        self.page.emulate_media(reduced_motion='no-preference')
        self.start()
        self.fixture("App.state.rules.ownColorJump.enabled=false;App.state.rules.dashedFlight.enabled=false;App.state.rules.specials.enabled=false;App.state.pieces.P1[0].pos=GameRules.Pos.track(4);App.state.pieces.P2[0].pos=GameRules.Pos.track(5);App.state.pieces.P2[1].pos=GameRules.Pos.finished()")
        self.dice(1);self.move();self.page.clock.run_for(600)
        self.assertTrue(self.page.is_visible('#replay-label'))
        self.page.clock.run_for(2500)
        self.assertTrue(self.page.is_hidden('#replay-label'))
        self.fixture("App.state.turn='P1';App.state.pieces.P1.slice(0,3).forEach(p=>p.pos=GameRules.Pos.finished());App.state.pieces.P1[3].pos=GameRules.Pos.home(4)")
        self.dice(1);self.move();self.page.clock.run_for(700)
        self.assertIn('反勝',self.page.inner_text('#winning-route'))
        self.assertIn('撞機 1',self.page.get_attribute('#ticket','aria-label'))
        self.page.screenshot(path=str(OUT/'champion.png'))
        self.page.click('#replay-win')
        self.assertTrue(self.page.is_visible('#replay-label'))

if __name__=='__main__':unittest.main(verbosity=2)
