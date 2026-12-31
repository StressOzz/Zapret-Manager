"""Steer interaction tests on the actual installed view with a local RPC stub.

python -m pip install playwright
python -m playwright install chromium firefox webkit
python tests/test_steer_usability.py
Set STEER_BROWSER to chromium (default), firefox or webkit.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from steer_fixture import page_html

BROWSER = os.getenv('STEER_BROWSER', 'chromium')
SEARCH = '.zm-st-search:visible'
TABS = ['svc', 'conn', 'dev', 'byp', 'set']
SAVE = '.zm-savebar:visible .cbi-button-positive'
NODE = '.zm-st-tools:visible + .zm-nodes .zm-node:visible'
SECOND = dict(id='two', kind='vpn', name='Другая', live=True,
              services=['discord'], devices=[], vpn={'has': True})


class Steer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name, 'steer.html')
        path.write_text(page_html(), 'utf-8')
        cls.url = path.as_uri()
        cls.pw = sync_playwright().start()
        cls.browser = getattr(cls.pw, BROWSER).launch()
        expect.set_options(timeout=3500)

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

    def open(self, width=1280, **opt):
        p = self.browser.new_page(viewport={'width': width, 'height': 820},
                                  has_touch=width <= 480, reduced_motion='reduce')
        p.set_default_timeout(4000)
        p.on('pageerror', lambda e: self.errors.append(str(e)))
        p.on('request', lambda r: self.errors.append('network') if r.url.startswith('http') else None)
        # Native controllers still serve multiple independent routing sections.
        inline = opt.pop('inline',None)
        if not inline:
            opt.setdefault('state',{}).setdefault('sections',[SECOND])
        p.add_init_script('window.scenario=' + json.dumps(opt))
        p.goto(self.url)
        if inline:
            p.locator('[data-quick=tab-'+inline+']').click()
            p.locator('[data-quick=details-'+inline+']').click()
        else:
            expect(p.locator('.zm-st-head')).to_be_visible()
        return p

    def calls(self, p, action):
        return p.evaluate('a => calls.filter(c => c[0] === a).map(c => c[1])', action)

    def filter(self, p, name):
        return p.locator('[data-filter="' + name + '"]:visible')

    def check_layout(self, p):
        self.assertEqual(p.evaluate("""() => {
            const w = document.documentElement.clientWidth, issues = [];
            if (document.documentElement.scrollWidth > w+1) issues.push('document');
            for (const el of document.querySelectorAll(
              '.zm-tabgrp, [data-pane], .zm-st-head, .zm-st-tools, .zm-st-filters, .zm-st-search, .zm-st-filters button, .zm-savebar, .zm-node, .zm-st-overview')) {
                const b = el.getBoundingClientRect();
                // The selected node's decorative tick sits outside its border.
                const over = el.matches('.zm-node.zm-active') ? 9 : 1;
                if (b.width && (b.left < -1 || b.right > w+1 || el.scrollWidth > el.clientWidth+over))
                    issues.push([el.className,el.textContent.slice(0,18),el.scrollWidth-el.clientWidth]);
            }
            return issues.slice(0,4);
        }"""), [])

    def test_viewports_and_tabs(self):
        for width in [320, 360, 390, 600, 768, 1024, 1440]:
            with self.subTest(width=width):
                p = self.open(width, light=width in (360, 768, 1440), tab='obsolete')
                expect(p.locator('[data-pane=svc]')).to_have_attribute('aria-pressed', 'true')
                expect(p.locator('.zm-tabgrp button:visible')).to_have_count(5)
                for tab in TABS:
                    button = p.locator('[data-pane=' + tab + ']')
                    if width <= 480:
                        self.assertGreaterEqual(button.bounding_box()['height'], 44)
                        button.tap()
                    else:
                        button.press('Enter')
                        expect(button).to_be_focused()
                    expect(button).to_have_attribute('aria-pressed', 'true')
                    if tab == 'conn':
                        expect(p.locator(SEARCH)).to_be_visible()
                    self.check_layout(p)
                p.close()

    def test_local_search_clear_and_keyboard(self):
        p = self.open(375)
        field = p.locator(SEARCH)
        field.fill('  УЧЕБА ')
        switch = p.get_by_role('switch', name='Учёба', exact=True)
        expect(switch).to_be_visible()
        switch.press('Space')
        expect(switch).to_be_focused()
        expect(switch).to_have_attribute('aria-checked', 'true')
        self.filter(p, 'edit').click()
        expect(self.filter(p, 'edit')).to_contain_text('1')
        field.fill('  [.*?] ')
        expect(p.get_by_text('Ничего не найдено', exact=True)).to_be_visible()
        expect(p.locator(SAVE)).to_be_visible()
        self.check_layout(p)
        field.press('Escape')
        expect(field).to_have_value('')
        expect(self.filter(p, 'all')).to_have_attribute('aria-pressed', 'true')
        self.assertFalse(any(self.calls(p, k) for k in ('lists', 'explain', 'find', 'sub_node')))
        p.locator('.zm-savebar:visible').get_by_text('Отменить').click()
        expect(self.filter(p, 'edit')).to_contain_text('0')
        expect(p.locator(SAVE)).to_have_count(0)

    def test_save_uses_whole_selection_and_keeps_custom(self):
        data = [dict(id=k, name=k.upper(), on=(k != 'zoom')) for k in ('github','zoom','custom')]
        p = self.open(state=dict(services=data),inline='services')
        p.locator(SEARCH).fill('ZoOm')
        p.locator('[data-service=zoom]').click()
        p.locator(SEARCH).fill('github')
        p.locator('[data-quick=tab-devices]').click()
        p.locator('[data-quick=tab-services]').click()
        expect(p.locator(SEARCH)).to_have_value('github')
        p.locator(SAVE).click()
        expect(p.locator('.sv-overview')).to_contain_text('3 сервиса')
        self.assertEqual(self.calls(p, 'lists'), ['github,zoom,custom'])
        expect(p.locator(SAVE)).to_have_count(0)

    def test_error_then_retry(self):
        p = self.open(fail='lists',inline='services')
        p.locator('[data-service=spotify]').click()
        self.filter(p, 'edit').click()
        p.locator(SAVE).click()
        expect(p.get_by_text('Тестовая ошибка', exact=True)).to_be_visible()
        expect(p.locator(SAVE)).to_be_enabled()
        expect(p.get_by_role('switch', name='Spotify')).to_have_attribute('aria-checked', 'true')
        p.evaluate('scenario.fail=null')
        p.locator(SAVE).click()
        expect(p.locator('.sv-overview')).to_contain_text('7 сервисов')
        self.assertEqual(len(self.calls(p, 'lists')), 2)

    def test_filter_does_not_limit_checks(self):
        p = self.open(390, tab='conn', delay=dict(sub_probe=4))
        p.locator(SEARCH).fill('Север')
        expect(p.locator(NODE)).to_have_count(16)
        p.get_by_text('Проверить все (63)', exact=True).click()
        p.locator(SEARCH).fill('Восток')
        expect(p.get_by_text('Проверить все (63)', exact=True)).to_be_enabled(timeout=12000)
        expect(self.filter(p, 'error')).to_contain_text('9')
        expect(p.locator(SEARCH)).to_have_value('Восток')
        expect(p.locator(SEARCH)).to_be_focused()
        indexes = [int(i) for batch in self.calls(p,'sub_tcp') for i in batch.split(',')]
        self.assertEqual(sorted(indexes), list(range(1,64)))
        self.assertEqual(len(self.calls(p,'sub_probe')), 59)
        self.assertEqual(self.calls(p, 'sub_node'), [])
        p.locator(SEARCH).press('Escape')
        self.filter(p, 'error').click()
        expect(p.locator(NODE)).to_have_count(9)
        self.check_layout(p)
        self.filter(p, 'ok').click()
        expect(p.locator(NODE)).to_have_count(54)

    def test_hidden_and_group_and_manual_choice(self):
        p = self.open(tab='conn', sub=dict(hidden=[2], node='', groups=[
            dict(name='Демо',ids=[1,2,3])],group='Демо'))
        expect(self.filter(p,'all')).to_contain_text('2')
        p.locator(SEARCH).fill('Запад')
        expect(p.locator(NODE)).to_have_count(0)
        p.locator(SEARCH).fill('Восток')
        expect(p.locator(NODE)).to_have_count(1)
        p.locator(NODE).press('Space')
        p.get_by_role('button',name='Отмена',exact=True).click()
        self.assertEqual(self.calls(p,'sub_node'), [])
        p.get_by_text('Проверить все (62)').click()
        expect(p.get_by_text('Проверить все (62)')).to_be_enabled()
        ids = [int(i) for batch in self.calls(p,'sub_tcp') for i in batch.split(',')]
        self.assertEqual(sorted(ids), [i for i in range(1,64) if i!=2])

    def test_choose_after_filter(self):
        p = self.open(tab='conn')
        p.locator(SEARCH).fill('· 23')
        expect(p.locator(NODE)).to_have_count(1)
        p.locator(NODE).press('Enter')
        expect(p.locator(NODE)).to_have_attribute('aria-current','true')
        self.assertEqual(self.calls(p,'sub_node'), ['Восток · 23'])
        self.assertEqual(self.calls(p,'sub_tcp'), ['23'])
        self.assertEqual(self.calls(p,'sub_probe'), ['23:d'])

    def test_node_counts_and_empty_states(self):
        for n in (0,1,200):
            with self.subTest(n=n):
                p = self.open(320,tab='conn',count=n)
                probe = p.get_by_text(f'Проверить все ({n})',exact=True)
                if n:
                    expect(probe).to_be_enabled()
                    expect(p.locator(NODE)).to_have_count(n+1)
                    p.locator(SEARCH).fill('vless')
                    expect(p.locator(NODE)).to_have_count(n - n//6)
                else:
                    expect(probe).to_be_disabled()
                    expect(p.get_by_text('Список пуст. Проверьте',exact=False)).to_be_visible()
                self.check_layout(p)
                p.close()

    def test_connection_problem_is_not_a_success(self):
        p = self.open(360, tab='conn',state=dict(vpn_live=False),sub={
            'ping':{'Север · 01':0,'Запад · 02':15,'Восток · 03':25},
            'ping_tcp':['Запад · 02']})
        expect(p.locator('.zm-st-overview')).to_contain_text('нет связи')
        expect(self.filter(p,'ok')).to_contain_text('1')
        self.filter(p,'error').click()
        expect(p.locator(NODE)).to_have_count(1)
        expect(p.locator(NODE)).to_contain_text('сбой теста')
        self.check_layout(p)

    def test_confirmations(self):
        p = self.open(390,inline='settings')
        for label, action in [('Удалить Steer','remove'),('Выключить','stop')]:
            button = p.locator('.zm-st-overview').get_by_text(label,exact=True)
            expect(button).to_be_hidden()
            p.locator('.zm-st-manage').click()
            button.click()
            p.get_by_role('button',name='Отмена',exact=True).click()
            self.assertEqual(self.calls(p,action), [])
            p.locator('.zm-st-manage').click()

    def test_sections_and_cancellation(self):
        p = self.open(375, state=dict(sections=[SECOND]))
        p.locator(SEARCH).fill('Spotify')
        p.locator('[data-service=spotify]').click()
        p.locator('.zm-sec[data-id=two]').press('Enter')
        p.get_by_role('button',name='Отмена',exact=True).click()
        expect(p.locator(SEARCH)).to_have_value('Spotify')
        p.locator('.zm-savebar:visible').get_by_text('Отменить').click()
        p.locator('.zm-sec[data-id=two]').click()
        expect(p.locator(SEARCH)).to_have_value('')
        self.filter(p,'on').click()
        expect(p.locator('[data-service]:visible')).to_have_count(1)
        p.locator('[data-service=discord]').click()
        p.locator(SAVE).click()
        expect(p.locator('main')).to_have_attribute('data-called-lists','true')
        self.assertEqual(self.calls(p, 'lists'), ['~two~'])

    def test_device_modes_are_exclusive(self):
        p = self.open(390,tab='dev',inline='devices')
        tiles = p.locator('.zm-node:visible').filter(has_text='Телефон')
        expect(tiles).to_have_count(3)
        tiles.first.press('Enter')
        tiles.last.tap()
        expect(p.locator('.zm-node.zm-active:visible')).to_have_count(1)
        p.locator(SAVE).click()
        expect(p.locator('main')).to_have_attribute('data-called-devs_set','true')
        self.assertEqual(self.calls(p,'devs_set'), ['byp|02:00:00:00:00:02|Телефон'])

    def test_malformed_tab_uninstalled_and_blocker(self):
        for state,text in [(dict(installed=False),'Установить'),
                           (dict(blocker='steer'),'Движок Steer уже настроен')]:
            p = self.open(320,state=state)
            expect(p.locator('.zm-st-overview')).to_contain_text(text)
            expect(p.locator('.zm-tabgrp:visible')).to_have_count(0)
            self.check_layout(p)
            p.close()

    def test_untrusted_names_are_literal(self):
        name = '<b>Тест</b>' + 'й'*150
        p = self.open(320,state={'services':[dict(id='text',name=name,on=True)]},
                      sub={'list':dict(nodes=[dict(index=1,name=name,proto='vless')])})
        p.locator(SEARCH).fill('<b>')
        expect(p.locator('[data-service=text] b')).to_have_count(0)
        expect(p.locator('[data-service=text]')).to_contain_text('<b>')
        self.check_layout(p)
        p.locator('[data-pane=conn]').click()
        p.locator(SEARCH).fill('<b>')
        expect(p.locator(NODE)).to_contain_text('<b>')
        expect(p.locator(NODE+' b')).to_have_count(0)
        self.check_layout(p)

    def test_exit_summary_and_failover(self):
        for kind, attrs, expected in [
            ('vpn', dict(failopen=True), 'сервисы остановлены'),
            ('vpn', dict(failopen=True, onfail='direct'), 'сервисы идут напрямую'),
            ('masque', dict(warp_on=True, masque={'on':True}), 'MASQUE'),
            ('iface', dict(main_tun={'name':'demo-test','up':True}), 'demo-test'),
            ('warp', dict(warp_on=True,warp_up=True,warp_hs_age=1), 'WARP'),
            ('none', dict(has_sub=False), 'нет подключения'),
        ]:
            with self.subTest(kind=kind, expected=expected):
                p = self.open(360,inline='settings',state=dict(exit=kind,exit_want=kind,**attrs))
                expect(p.locator('.zm-st-overview')).to_contain_text(expected)
                if attrs.get('failopen'):
                    expect(p.locator('.zm-st-overview .zm-ok')).to_have_count(0)
                self.check_layout(p)
                p.close()

    def test_draft_survives_other_setting(self):
        p = self.open(saved=True, state={'stopped':True})
        p.locator('[data-service=zoom]').click()
        p.locator('[data-pane=set]').click()
        p.get_by_role('button',name='Пустить напрямую',exact=True).press('Enter')
        expect(p.get_by_role('button',name='Пустить напрямую',exact=True)).to_have_attribute('aria-pressed','true')
        p.locator('[data-pane=svc]').click()
        self.filter(p,'edit').click()
        expect(p.locator('[data-service=zoom]')).to_be_visible()
        expect(p.locator(SAVE)).to_have_text('Сохранить')
        self.assertEqual(self.calls(p,'lists'), [])

    def test_exception_save_cancel_and_clear(self):
        p = self.open(390,tab='byp')
        field = p.get_by_label('Адреса исключений')
        field.fill('test.invalid')
        p.locator(SAVE).click()
        expect(p.get_by_text('Очистить',exact=True)).to_be_visible()
        self.assertEqual(self.calls(p,'list_set'), ['exclude|test.invalid'])
        field.fill('example.invalid')
        p.locator('.zm-savebar:visible').get_by_text('Отменить').click()
        expect(field).to_have_value('test.invalid')
        p.get_by_text('Очистить',exact=True).click()
        p.get_by_role('button',name='Отмена',exact=True).click()
        self.assertEqual(self.calls(p,'list_reset'), [])

    def test_tcp_mode_and_full_check(self):
        p = self.open(tab='conn',count=14,sub={'lat_mode':'fast'})
        p.get_by_text('Проверить все (14)').click()
        expect(self.filter(p,'ok')).to_have_text('Порт открыт13')
        self.assertEqual(self.calls(p,'sub_probe'), [])
        p.get_by_role('button',name='Через узел',exact=True).press('Enter')
        expect(self.filter(p,'ok')).to_have_text('Прошли0')
        p.get_by_text('Проверить все (14)').click()
        expect(self.filter(p,'ok')).to_have_text('Прошли12')
        expect(self.filter(p,'error')).to_have_text('С ошибкой2')
        p.locator('summary').filter(has_text='Автовыбор').click()
        expect(p.get_by_text('Подтверждений отказа',exact=True)).to_be_visible()

    def test_delayed_response_is_bound_to_section(self):
        p = self.open(tab='conn', state=dict(sections=[SECOND]), delay={'sub_status':270},
                      secondary=dict(has=False))
        expect(p.locator('main')).to_have_attribute('data-called-sub_status','true')
        p.locator('.zm-sec[data-id=two]').click()
        expect(p.get_by_label('Подписка или серверы')).to_be_visible()
        expect(p.locator(SEARCH)).to_have_count(0)
        self.assertIn('~two~', self.calls(p,'sub_status'))
        self.assertFalse(self.calls(p,'sub_node'))

    def test_subscription_error_and_recovery(self):
        p = self.open(375,tab='conn',fail='sub_status')
        expect(p.get_by_text('Не удалось получить данные подписки',exact=False)).to_be_visible()
        p.evaluate('scenario.fail=null')
        p.locator('[data-pane=conn]').click()
        expect(p.locator(SEARCH)).to_be_visible()
        p.locator('.zm-st-more summary').click()
        p.get_by_role('button',name='Удалить подписку',exact=True).click()
        p.get_by_role('button',name='Отмена',exact=True).click()
        self.assertEqual(self.calls(p,'sub_remove'), [])

    def test_legacy_and_full_fm_save(self):
        p = self.open(390,tab='conn',count=3)
        p.locator('summary').filter(has_text='Фрагментация').click()
        p.get_by_label('Узел VLESS').select_option(index=1)
        p.get_by_label('Режим fm').select_option('on')
        p.get_by_role('button',name='Применить fm').click()
        expect(p.locator('main')).to_have_attribute('data-called-sub_fm','true')
        self.assertEqual(self.calls(p,'sub_fm'), ['on:Запад · 02'])
        expect(p.get_by_label('Узел VLESS')).to_contain_text('fm вкл.')
        p.close()
        p = self.open(320,tab='conn',sub={'list':{'nodes':[{'index':1,'name':'Узел'}]}})
        expect(p.locator(SEARCH)).to_be_visible()
        expect(p.locator('summary').filter(has_text='Фрагментация')).to_have_count(0)

    def test_switch_twice_and_no_changes(self):
        p = self.open(320)
        tile = p.get_by_role('switch', name='Spotify')
        tile.tap()
        expect(self.filter(p,'edit')).to_have_text('Изменено1')
        tile.tap()
        expect(self.filter(p,'edit')).to_have_text('Изменено0')
        expect(p.locator(SAVE)).to_have_count(0)
        self.assertFalse(self.calls(p,'lists'))

    def test_slow_list_read_keeps_new_draft(self):
        for tab, name, label in [('svc','custom','Адреса своего списка'),
                                 ('byp','exclude','Адреса исключений')]:
            with self.subTest(tab=tab):
                p = self.open(390,tab=tab)
                expect(p.locator('main')).to_have_attribute('data-called-sub_status','true')
                p.evaluate('key => scenario.hold = key',name)
                field = p.get_by_label(label)
                field.fill('saved.invalid')
                p.locator(SAVE).click()
                expect(p.locator('main')).to_have_attribute('data-called-list_set','true')
                field.fill('new-draft.invalid')
                p.evaluate('releaseRead()')
                expect(p.locator('main')).to_have_attribute('data-read',name)
                expect(field).to_have_value('new-draft.invalid')
                p.locator('.zm-savebar:visible').get_by_text('Отменить').click()
                expect(field).to_have_value('saved.invalid')
                p.close()

    def test_connection_help_and_version(self):
        p = self.open(360,tab='conn')
        p.get_by_text('Как выбрать подключение?',exact=True).click()
        for option in ('VPN','WARP','Туннель','MASQUE'):
            expect(p.locator('.zm-st-help li b').filter(has_text=option)).to_be_visible()
            expect(p.get_by_role('radio',name=option,exact=True)).to_be_visible()
        p.locator('.zm-st-manage').click()
        expect(p.locator('.zm-st-mobile-version')).to_contain_text('2.8.4')
        self.assertFalse(self.calls(p,'sub_exit'))
        self.check_layout(p)

    def test_sidebar_width_and_zoom(self):
        # The content area can be narrow even when the viewport is wide.
        p = self.open(1024)
        p.evaluate("""() => {
            const main = document.querySelector('main');
            main.style.maxWidth='400px';
            document.documentElement.style.fontSize='20px';
        }""")
        tabs = p.locator('.zm-tabgrp').first
        expect(tabs).to_have_css('display','grid')
        self.assertTrue(tabs.evaluate('el => el.scrollWidth <= el.clientWidth'))
        self.check_layout(p)
        p.locator('[data-pane=conn]').click()
        expect(p.locator(SEARCH)).to_be_visible()
        self.check_layout(p)

    def test_partial_and_active_failures_match_summary(self):
        p = self.open(390,tab='conn',count=14,incomplete=12,
                      sub={'vpn':{'up':True,'node':'Восток · 11'}})
        p.get_by_text('Проверить все (14)').click()
        expect(p.locator('.zm-toast-text').filter(has_text='Запрос прошёл')).to_have_text(
            'Запрос прошёл у 11 из 14 · с ошибкой 2 · без результата 1')
        expect(self.filter(p,'ok')).to_have_text('Прошли11')
        expect(self.filter(p,'error')).to_have_text('С ошибкой2')
        expect(p.get_by_text('сбой теста',exact=True)).to_be_visible()


if __name__ == '__main__':
    unittest.main(verbosity=2)
