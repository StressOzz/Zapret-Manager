"""Offline integration checks for the Steer workspace. Run like test_steer_usability.py."""
import json
import random
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from steer_fixture import page_html
from test_steer_usability import BROWSER, SECOND


class Workspace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name, 'steer.html')
        path.write_text(page_html(), 'utf-8')
        cls.url = path.as_uri()
        cls.pw = sync_playwright().start()
        cls.browser = getattr(cls.pw, BROWSER).launch()
        expect.set_options(timeout=4000)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def setUp(self):
        self.errors = []

    def tearDown(self):
        for context in self.browser.contexts:
            context.close()
        self.assertEqual(self.errors, [])

    def open(self, width=1280, query='', **options):
        self.p = p = self.browser.new_page(viewport={'width':width, 'height':820},
                                          has_touch=width <= 480, reduced_motion='reduce')
        p.on('pageerror', lambda e: self.errors.append(str(e)))
        p.on('request', lambda r: self.errors.append('network') if r.url.startswith('http') else None)
        p.set_default_timeout(4000)
        p.add_init_script('window.scenario=' + json.dumps(options))
        p.goto(self.url + query)
        return p

    def q(self, key):
        return self.p.locator('[data-quick="' + key + '"]')

    def hit(self, *keys):
        for key in keys:
            if key in ['filter-error','filter-stars','table','cards']:
                self.q(key).wait_for(state='attached')
                if not self.q(key).is_visible() and self.q('filters').is_visible():
                    self.q('filters').click()
            self.q(key).click()

    def calls(self, action):
        return self.p.evaluate('a => calls.filter(c => c[0]===a).map(c => c[1])',action)

    def geometry(self):
        errors = self.p.evaluate("""() => {
            const w = document.documentElement.clientWidth;
            const errors = document.documentElement.scrollWidth > w+1 ? ['document'] : [];
            for (const e of document.querySelectorAll('.sv-panel, .sv-nav, .sv [data-quick], .sv-tile, .sv-node, .sv-change, .sv-dialog')) {
                const b=e.getBoundingClientRect();
                if (b.width && (b.left< -1 || b.right>w+1 ||
                    (e.tagName!=='INPUT' && e.tagName!=='SELECT' && e.scrollWidth>e.clientWidth+2)))
                    errors.push([e.className,e.dataset.quick,e.scrollWidth-e.clientWidth]);
            }
            return errors.slice(0,3);
        }""")
        self.assertFalse(errors,errors)

class WorkspaceTests(Workspace):
    def test_mobile_navigation_and_controls(self):
        p = self.open(375)
        for width in [320,360,375,390,430,768,1024,1440]:
            with self.subTest(width=width):
                p.set_viewport_size({'width':width,'height':812})
                for tab in ['services','servers','route','devices','exclusions','settings']:
                    b = self.q('tab-'+tab)
                    if width<500:
                        b.tap()
                    else:
                        b.press('Enter')
                    expect(b).to_have_attribute('aria-pressed','true')
                    self.geometry()
                    if width<500:
                        self.assertGreaterEqual(b.bounding_box()['height'],44)
                        self.assertLessEqual(b.bounding_box()['y']+b.bounding_box()['height'],813)
        self.assertEqual(self.calls('lists'),[])

    def test_preview_cancel_retry_and_no_hidden_loss(self):
        p = self.open(390,fail='lists')
        self.hit('service-4','service-0','filter-edit','review')
        expect(p.locator('dialog')).to_contain_text('Включить · Spotify')
        expect(p.locator('dialog')).to_contain_text('Выключить · YouTube')
        self.geometry()
        p.keyboard.press('Escape')
        self.assertEqual(self.calls('lists'),[])
        self.hit('review','confirm')
        expect(p.locator('.sv-warn')).to_contain_text('Не удалось сохранить')
        p.evaluate('scenario.fail=null')
        self.hit('review','confirm')
        expect(self.q('review')).to_have_count(0)
        self.assertEqual(self.calls('lists'),['telegram,discord,spotify,netflix,github,media']*2)

    def test_dirty_guard_and_double_save(self):
        p=self.open(delay={'lists':250})
        self.hit('service-4','details-services','cancel')
        expect(self.q('service-4')).to_have_attribute('aria-checked','true')
        self.hit('tab-servers','cancel','review')
        self.q('confirm').evaluate('e=>{ e.click();e.click(); }')
        expect(p.locator('.sv-overview')).to_contain_text('7 сервисов')
        self.assertEqual(len(self.calls('lists')),1)
        self.hit('details-services')
        expect(p.locator('[data-service=spotify] [role=switch]')).to_have_attribute('aria-checked','true')
        self.hit('details-services')
        expect(self.q('service-4')).to_have_attribute('aria-checked','true')

    def test_wizard_from_empty(self):
        p=self.open(390,'?start')
        self.hit('setup')
        expect(self.q('link')).to_have_value('https://demo.invalid/list')
        self.hit('add-sub','confirm')
        expect(self.q('keep')).to_be_enabled(timeout=10000)
        self.hit('keep','service-0','review','confirm')
        expect(self.q('done')).to_be_visible()
        self.hit('verify','domain-0')
        expect(p.locator('.sv-path')).to_contain_text('через VPN')
        self.assertEqual(self.calls('sub_set'),['demo'])
        self.assertEqual(self.calls('lists'),['youtube'])
        self.assertNotIn('demo.invalid',p.evaluate('JSON.stringify(localStorage)'))

    def test_existing_subscription_wizard(self):
        p=self.open(320)
        self.hit('setup','use-existing','node-2','confirm')
        expect(self.q('complete')).to_be_visible()
        self.hit('complete','done')
        self.assertEqual(self.calls('sub_node'),['Восток · 03'])
        self.assertEqual(self.calls('sub_set'),[])
        self.assertEqual(self.calls('lists'),[])
        self.geometry()

    def test_route_by_service_and_device(self):
        p=self.open(390)
        self.hit('check-0')
        expect(p.locator('.sv-path')).to_contain_text('через VPN')
        self.hit('tab-devices')
        self.q('device-1').select_option('byp')
        self.hit('review','confirm')
        expect(self.q('review')).to_have_count(0)
        self.hit('tab-route')
        self.q('source').select_option('192.0.2.11')
        self.hit('domain-0')
        expect(p.locator('.sv-path')).to_contain_text('мимо Steer')
        self.assertEqual(self.calls('explain'),['youtube.com','youtube.com|192.0.2.11'])
        self.assertEqual(self.calls('devs_set'),['byp|02:00:00:00:00:02|Телефон'])

    def test_route_race_and_validation(self):
        p=self.open(delay={'explain':350})
        self.hit('tab-route')
        self.q('domain').fill('bad.invalid/private?token=example')
        self.hit('explain')
        self.assertFalse(self.calls('explain'))
        self.hit('domain-0')
        p.evaluate('scenario.delay.explain=1')
        self.hit('domain-4')
        expect(p.locator('.sv-path')).to_contain_text('напрямую')
        p.wait_for_timeout(410)
        expect(p.locator('.sv-path')).to_contain_text('spotify.com')

    def test_diagnostics_and_offline(self):
        p=self.open(390,'?offline')
        expect(p.locator('.sv-warn')).to_contain_text('Нет связи')
        self.hit('tab-servers','filter-error')
        p.locator('.sv-node [data-quick^=why-]').first.click()
        expect(p.locator('dialog')).to_contain_text('проверк')
        self.hit('confirm')
        self.assertFalse(self.calls('sub_node'))

    def test_paging_and_favorites_without_pin(self):
        p=self.open(390)
        self.hit('tab-servers','table','next','fav-26','filter-stars')
        expect(p.locator('.sv-node')).to_have_count(1)
        expect(p.locator('.sv-node')).to_contain_text('Восток · 27')
        self.assertEqual(self.calls('sub_node'),[])
        self.geometry()
        p.reload()
        self.hit('tab-servers','filter-stars')
        expect(self.q('table')).to_have_attribute('aria-pressed','true')
        expect(self.q('fav-26')).to_have_attribute('aria-pressed','true')
        self.hit('node-26','confirm')
        expect(p.locator('.sv-overview')).to_contain_text('Восток · 27')
        self.assertEqual(self.calls('sub_node'),['Восток · 27'])

    def test_filtered_probe_checks_all_and_highlights_partial(self):
        p=self.open(360,incomplete=12,sub={'hidden':[2]})
        self.hit('tab-servers','fav-10','filter-stars','probe')
        expect(self.q('probe')).to_be_enabled(timeout=12000)
        expect(p.locator('.sv-node')).to_contain_text('Только TCP')
        indexes=[int(i) for batch in self.calls('sub_tcp') for i in batch.split(',')]
        self.assertEqual(sorted(indexes),[i for i in range(1,64) if i!=2])
        self.assertEqual(len(self.calls('sub_probe')),58)
        self.hit('filter-error')
        expect(p.locator('.sv-node')).to_have_count(9)
        self.geometry()

    def test_settings_guard(self):
        p=self.open()
        self.hit('tab-settings','onfail','cancel')
        self.assertFalse(self.calls('onfail'))
        self.hit('onfail','confirm')
        expect(p.locator('.sv-overview')).to_contain_text('Пустить напрямую')
        self.assertEqual(self.calls('onfail'),['direct'])
        self.hit('more-exclusions')
        expect(p.get_by_label('Адреса исключений')).to_be_visible()

    def test_multi_and_blocked_keep_original_view(self):
        for state in [dict(sections=[SECOND]),dict(blocker='steer'),dict(installed=False)]:
            p=self.open(state=state)
            expect(p.locator('.zm-st-head')).to_be_visible()
            expect(p.locator('.sv-panel')).to_have_count(0)
            p.close()

    def test_paging_scale(self):
        for n in (0,1,24,25,500,1000):
            with self.subTest(n=n):
                p=self.open(count=n)
                self.hit('tab-servers')
                expect(self.q('probe')).to_be_visible()
                expect(p.locator('.sv-node')).to_have_count(min(n,24))
                if n>24:
                    ms=p.evaluate("""n=>{
                        const t=performance.now(), q=document.querySelector('[data-quick=server-search]');
                        q.value=String(n);
                        q.dispatchEvent(new Event('input'));
                        return performance.now()-t;
                    }""",n)
                    expect(p.locator('.sv-node')).to_have_count(1)
                    self.assertLess(ms,1500)
                    print(BROWSER,'filter',n,round(ms,2),'ms')
                if not n:
                    expect(self.q('probe')).to_be_disabled()
                p.close()

    def test_random_service_sequence(self):
        p=self.open()
        ops=random.Random(18).choices(range(18),k=90)
        saved={'youtube','telegram','discord','netflix','github','media'}
        original=set(saved)
        ids=p.evaluate('state.services.map(s=>s.id)')
        p.evaluate("""ids=>ids.forEach(i=>document.querySelector('[data-quick=service-'+i+']').click())""",ops)
        for i in ops:
            saved.symmetric_difference_update([ids[i]])
        expect(self.q('filter-edit')).to_contain_text(str(len(original^saved)))
        self.hit('review','confirm')
        expect(self.q('review')).to_have_count(0)
        self.assertEqual(self.calls('lists'),[','.join(k for k in ids if k in saved)])

    def test_escaped_names_and_empty_state(self):
        s='<b>Тест</b>'+'Я'*130
        p=self.open(320,state=dict(services=[dict(id='text',name=s,on=True)]))
        expect(p.locator('.sv-tile')).to_contain_text('<b>')
        expect(p.locator('.sv-tile b')).to_have_count(0)
        self.geometry()
        self.q('service-search').fill('нет совпадения')
        self.hit('reset')
        expect(p.locator('.sv-tile')).to_be_visible()

    def test_diagnostics_missing_and_failure(self):
        p=self.open(390,'?offline',fail='checkall')
        self.hit('tab-settings','diagnose')
        expect(p.locator('.sv-diagnostic')).to_contain_text('Ответ неполный')
        p.evaluate('scenario.fail=null')
        self.hit('diagnose')
        expect(p.locator('.sv-diagnostic')).not_to_contain_text('Ответ неполный')
        expect(p.locator('.sv-diagnostic')).to_contain_text('Проверьте серверы')
        self.assertEqual(len(self.calls('diag')),2)
        self.assertFalse(self.calls('sub_node'))

    def test_storage_and_keyboard(self):
        p=self.open(360)
        expect(p.locator('main')).to_have_attribute('data-called-sub_status','true')
        field=self.q('service-search')
        p.evaluate('window.typing=document.querySelector("[data-quick=service-search]")')
        field.press_sequentially('spo')
        self.assertTrue(field.evaluate('e=>e===window.typing'))
        expect(p.locator('.sv-tile')).to_have_count(1)
        self.hit('tab-servers')
        p.evaluate("""() => {Storage.prototype.setItem=()=>{throw new Error('test')}}""")
        self.q('fav-0').press('Enter')
        expect(p.locator('.sv-panel')).to_contain_text('Хранилище браузера недоступно')
        self.hit('filter-stars')
        expect(p.locator('.sv-node')).to_have_count(1)
        self.assertFalse(self.calls('sub_node'))

    def test_status_legacy_slow_and_retry(self):
        p=self.open(320,fail='sub_status',delay={'sub_status':120})
        self.hit('tab-servers')
        expect(self.q('retry')).to_be_visible()
        p.evaluate('scenario.fail=null')
        self.hit('retry')
        expect(self.q('node-0')).to_be_visible()
        self.hit('details-servers')
        expect(p.locator('summary').filter(has_text='Фрагментация TLS')).to_be_visible()

    def test_custom_hidden_kept_and_state_after_cancel(self):
        p=self.open(state={'services':[dict(id='custom',name='Адреса',on=True),
                                       dict(id='youtube',name='YouTube',on=True)]})
        self.hit('service-0','tab-route','cancel')
        expect(self.q('service-0')).to_have_attribute('aria-checked','false')
        self.hit('review','confirm')
        expect(self.q('review')).to_have_count(0)
        self.assertEqual(self.calls('lists'),['custom'])

    def test_only_one_navigation_and_status_after_rerender(self):
        for width in (375,1024,1278):
            with self.subTest(width=width):
                p=self.open(width,tab='conn')
                self.hit('tab-servers')
                expect(p.locator('.sv-node')).to_have_count(24)
                p.evaluate('window.scrollTo(0,document.documentElement.scrollHeight)')
                expect(p.locator('.sv-nav:visible')).to_have_count(1)
                expect(p.locator('.zm-tabsplit:visible,[data-pane]:visible')).to_have_count(0)
                expect(p.locator('.sv-brand .zm-badge:visible')).to_have_count(1)
                self.hit('next','details-servers')
                expect(p.locator('.sv-nav:visible')).to_have_count(1)
                expect(p.locator('.zm-tabsplit:visible,[data-pane]:visible')).to_have_count(0)
                expect(p.locator('.sv-brand .zm-badge:visible,.zm-st-head .zm-badge:visible')).to_have_count(1)
                expect(p.locator('.sv-brand strong:visible,.zm-st-head h3:visible').filter(has_text='Steer')).to_have_count(1)
                expect(p.locator('.sv-node:visible')).to_have_count(24)
                self.hit('details-servers')
                expect(p.locator('.sv-nav:visible')).to_have_count(1)
                expect(p.locator('[data-pane]:visible')).to_have_count(0)
                expect(p.locator('.sv-pager')).to_contain_text('2 / 3')
                self.hit('tab-services','service-4','review','confirm')
                expect(p.locator('.sv-overview')).to_contain_text('7 сервисов')
                expect(p.locator('.zm-tabsplit:visible')).to_have_count(0)
                p.close()


if __name__=='__main__':
    unittest.main(verbosity=2)
