"""Server cards, table and TLS controls. All requests are answered by an in-memory fixture."""
import unittest
from playwright.sync_api import expect
from test_steer_workspace import Workspace, SECOND


class Cards(Workspace):
    def servers(self, w=390, **options):
        p = self.open(w, **options)
        self.hit('tab-servers')
        expect(self.q('node-0')).to_be_visible()
        return p

    def choose(self, index, mode):
        self.hit('fm-'+str(index), 'fm-'+mode)
        expect(self.q('fm-save')).to_be_enabled()
        self.hit('fm-save')
        expect(self.p.locator('.sv-fm-result')).to_contain_text('Сохранено')

    def test_table_tracks_match_header_with_optional_actions(self):
        # TLS and error details are optional. Neither can move the data columns.
        ping={'Север · 01':24,'Запад · 02':0,'Запад · 06':79,'Юг · 12':0}
        p=self.servers(1218,sub={'ping':ping})
        self.hit('table')
        expect(p.locator('.sv-table .sv-node')).to_have_count(24)
        expect(self.q('fm-1')).to_be_visible()
        expect(self.q('fm-6')).to_have_count(0)
        expect(self.q('why-1')).to_be_visible()
        expect(self.q('why-11')).to_be_visible()
        for w in [1218,1366,1024,853,852,768,390,320]:
            with self.subTest(width=w):
                p.set_viewport_size({'width':w,'height':820})
                grid=p.evaluate("""() => {
                    const rect=el=>el.getBoundingClientRect();
                    const coords=els=>[rect(els[0]).left,rect(els[1]).left,rect(els[2]).right];
                    const h=document.querySelector('.sv-columns');
                    const rows=Array.from(document.querySelectorAll('.sv-table .sv-node'));
                    const data=rows.map(row=>coords(row.querySelector('.sv-choice').children));
                    const ref=rect(h).width ? coords(h.children) : data[0];
                    return {drift:ref.map((v,i)=>Math.max(...data.map(r=>Math.abs(v-r[i])))),
                            overflow:rows.some(row=>row.scrollWidth>row.clientWidth+1),
                            header:!!rect(h).width, tls:rows.filter(r=>r.querySelector('.sv-tls')).length};
                }""")
                self.assertEqual(grid['tls'],20)
                self.assertFalse(grid['overflow'])
                if w>=1024:
                    self.assertTrue(grid['header'])
                self.assertLessEqual(max(grid['drift']),1,grid)
        self.hit('why-11','confirm','fm-1','fm-close')
        self.assertFalse(self.calls('sub_node') or self.calls('sub_fm'))

    def test_all_pages_reality_tls_hysteria_no_selection(self):
        for w in [390,1366]:
            p=self.servers(w)
            visited=[]
            for i in range(3):
                expect(p.locator('.sv-pager')).to_contain_text(f'{i+1} / 3')
                nodes=p.locator('.sv-node')
                visited+=nodes.locator('.sv-copy strong').all_text_contents()
                self.assertEqual(nodes.count(),24 if i<2 else 15)
                for label in nodes.evaluate_all("""list=>list.map(node=>[
                    node.querySelector('.sv-proto').textContent,
                    node.querySelectorAll('button.sv-tls').length,
                    !!node.querySelector('.sv-choice .sv-tls')
                ])"""):
                    self.assertEqual(label[1],int(label[0].startswith('VLESS')))
                    self.assertFalse(label[2])
                if i<2:
                    self.hit('next')
            self.assertEqual(len(set(visited)),63)
            self.assertFalse(self.calls('sub_node') or self.calls('sub_fm'))
            p.close()

    def test_fm_on_off_auto_and_probe_only_one(self):
        for width in [360,1280]:
            p=self.servers(width)
            for mode in ('on','off','auto'):
                self.choose(2,mode)
                expect(self.q('fm-'+mode)).to_be_checked()
                self.hit('fm-test')
                expect(p.locator('.sv-fm-result')).to_contain_text('Запрос прошёл')
                self.hit('fm-close')
                expect(self.q('fm-2')).to_have_attribute('data-fm','on' if mode=='on' else 'off')
                expect(self.q('fm-2')).to_be_focused()
            self.assertEqual(self.calls('sub_fm'),[m+':Запад · 02' for m in ['on','off','auto']])
            self.assertEqual(self.calls('sub_probe'),['2']*3)
            self.assertFalse(self.calls('sub_node') or self.calls('sub_exit'))
            p.close()

    def test_real_name_colon_default_reset_and_manual_filter(self):
        n=dict(name='Демо (2)', fm_name='Тест: узел',proto='vless',index=7,security='reality',fm_default=True)
        p=self.servers(1024,sub=dict(list=dict(nodes=[n],fm={})))
        expect(self.q('fm-7')).to_have_attribute('data-fm','on')
        self.choose(7,'off')
        self.hit('fm-close')
        self.q('tls-filter').select_option('manual')
        expect(self.q('fm-7')).to_have_attribute('data-fm','off')
        self.choose(7,'auto')
        self.hit('fm-close')
        expect(p.locator('.sv-node')).to_have_count(0)
        self.hit('reset')
        expect(self.q('fm-7')).to_have_attribute('data-fm','on')
        self.assertEqual(self.calls('sub_fm'),['off:Тест: узел','auto:Тест: узел'])

    def test_unsupported_duplicates_reset_only(self):
        def n(i,key,sec='tls'):
            return dict(index=i,name=key+' '+str(i),fm_name=key,security=sec,proto='vless')
        p=self.servers(375,sub=dict(list=dict(nodes=[n(1,'Дубль'),n(2,'Дубль'),n(3,'Без TLS','none')],
                                              fm=dict(fm_on=['Дубль']))))
        self.hit('fm-2')
        expect(self.q('fm-on')).to_be_disabled()
        expect(self.q('fm-off')).to_be_disabled()
        expect(self.q('fm-test')).to_have_count(0)
        self.hit('fm-auto','fm-save')
        expect(p.locator('.sv-fm-result')).to_contain_text('Сохранено')
        self.hit('fm-close','fm-3')
        expect(p.locator('dialog')).to_contain_text('Нужен VLESS')
        expect(self.q('fm-save')).to_have_count(0)
        self.assertEqual(self.calls('sub_fm'),['auto:Дубль'])

    def test_legacy_and_hostile_labels(self):
        name='<b>Демо</b> '+('ш'*110)
        n=dict(name=name,proto='vless',index=1,security='tls')
        p=self.servers(320,sub=dict(list=dict(nodes=[n])))
        self.hit('fm-1')
        expect(p.locator('dialog')).to_contain_text('не передало')
        expect(p.locator('dialog b')).to_have_count(0)
        self.assertFalse(self.calls('sub_fm'))
        self.geometry()

    def test_cancel_escape_keyboard_favorites_and_table(self):
        p=self.servers(390)
        self.hit('table','fav-1','filter-stars')
        self.q('fm-2').press('Enter')
        self.q('fm-on').check()
        expect(self.q('fm-test')).to_be_disabled()
        p.keyboard.press('Escape')
        expect(self.q('fm-2')).to_be_focused()
        self.assertFalse(self.calls('sub_fm') or self.calls('sub_node'))
        expect(self.q('fav-1')).to_have_attribute('aria-pressed','true')
        expect(p.locator('.sv-node')).to_have_count(1)

    def test_retry_after_rejection_and_double_submit(self):
        p=self.servers(1366,fail='sub_fm',delay={'sub_fm':110})
        self.hit('fm-2','fm-on')
        self.q('fm-save').evaluate('b=>{b.click(); b.click()}')
        expect(p.locator('.sv-fm-result')).to_contain_text('Не удалось')
        expect(self.q('fm-on')).to_be_checked()
        p.evaluate('scenario.fail=null')
        self.hit('fm-save')
        expect(p.locator('.sv-fm-result')).to_contain_text('Сохранено')
        self.assertEqual(self.calls('sub_fm'),['on:Запад · 02']*2)

    def test_do_not_claim_success_without_readback(self):
        for opt in [dict(noWrite=True),dict(failRefresh=True)]:
            p=self.servers(**opt)
            self.hit('fm-2','fm-on','fm-save')
            expect(p.locator('.sv-fm-result')).to_contain_text('Не удалось подтвердить')
            p.close()

    def test_busy_block_and_probe_failure(self):
        p=self.servers(delay={'sub_probe':180},fail='sub_probe')
        self.hit('fm-2','fm-test')
        expect(self.q('fm-on')).to_be_disabled()
        expect(p.locator('.sv-fm-result')).to_contain_text('Нет результата')
        expect(self.q('fm-on')).to_be_enabled()
        self.hit('fm-close','probe')
        expect(self.q('fm-2')).to_be_disabled()
        self.assertFalse(self.calls('sub_fm'))

    def test_dialog_in_viewport_bottom_of_last_page(self):
        for w,h in [(320,568),(390,844),(768,1024),(1366,768)]:
            p=self.servers(w)
            p.set_viewport_size(dict(width=w,height=h))
            self.hit('next','next','fm-63')
            d=p.locator('dialog')
            expect(d).to_be_visible()
            bounds=d.bounding_box()
            self.assertTrue(bounds['x']>=-1 and bounds['y']>=-1 and bounds['x']+bounds['width']<=w+1 and bounds['y']+bounds['height']<=h+1,bounds)
            self.assertTrue(d.evaluate('e=>e.scrollWidth<=e.clientWidth+1'))
            self.hit('fm-on','fm-close')
            expect(self.q('fm-63')).to_be_in_viewport()
            self.assertFalse(self.calls('sub_node') or self.calls('sub_fm'))
            p.close()

    def test_inline_advanced_settings_all_pages(self):
        for w in (360,1366):
            p=self.servers(w)
            for page in ['servers','devices','settings','services','route']:
                self.hit('tab-'+page,'details-'+page)
                expect(self.q('details-'+page)).to_have_attribute('aria-expanded','true')
                expect(p.locator('.sv-native')).to_be_visible()
                expect(p.locator('.sv-nav:visible')).to_have_count(1)
                expect(p.locator('.zm-tabsplit:visible,[data-quick=expert],[data-quick=simple]')).to_have_count(0)
                self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(w,page))
                if page=='servers':
                    expect(p.get_by_role('radio',name='WARP',exact=True)).to_be_visible()
                    expect(p.get_by_role('radio',name='MASQUE',exact=True)).to_be_visible()
                if page=='settings':
                    expect(p.locator('.zm-st-manage')).to_be_visible()
                self.hit('details-'+page)
                expect(p.locator('.sv-native')).to_be_hidden()
            self.hit('tab-exclusions')
            expect(p.get_by_label('Адреса исключений')).to_be_visible()
            self.assertFalse(self.calls('sub_fm') or self.calls('sub_node') or self.calls('sub_exit'))
            p.close()

    def test_draft_guard_and_return_to_selected_page(self):
        p=self.servers(390)
        self.hit('next','tab-services','service-4','connection','cancel')
        expect(self.q('service-4')).to_have_attribute('aria-checked','true')
        self.hit('discard','tab-servers')
        expect(p.locator('.sv-pager')).to_contain_text('2 / 3')
        self.hit('fm-28','fm-off','fm-close')
        expect(p.locator('.sv-pager')).to_contain_text('2 / 3')
        self.assertFalse(self.calls('lists') or self.calls('sub_fm'))

    def test_settings_kept_after_subscription_refresh(self):
        p=self.servers(1366,saved=True)
        self.choose(2,'on')
        self.hit('fm-close','details-servers')
        p.locator('.sv-connections').get_by_text('Обновить',exact=True).first.click()
        expect(p.locator('main')).to_have_attribute('data-called-sub_update','true')
        expect(self.q('fm-2')).to_have_attribute('data-fm','on')
        expect(self.q('fm-2')).to_be_enabled(timeout=8000)
        self.hit('fm-2')
        expect(self.q('fm-on')).to_be_checked()
        self.assertEqual(self.calls('sub_fm'),['on:Запад · 02'])

    def test_mobile_filter_remains_visible_and_is_clearable(self):
        p=self.servers(390)
        self.hit('fm-2','fm-on','fm-save')
        expect(p.locator('.sv-fm-result')).to_contain_text('Сохранено')
        self.hit('fm-close','filters')
        self.q('tls-filter').select_option('manual')
        expect(p.locator('.sv-tls[data-source=manual]')).to_have_count(1)
        self.hit('filters')
        expect(self.q('clear-filter')).to_be_visible()
        expect(p.locator('.sv-node')).to_have_count(1)
        self.hit('clear-filter')
        expect(p.locator('.sv-node')).to_have_count(24)
        self.hit('fm-2')
        expect(self.q('fm-on')).to_be_checked()

    def test_multiple_sections_isolate_override(self):
        second = dict(has=True,ext=True,kind='url',list=dict(
            nodes=[dict(name='Узел',fm_name='Узел',proto='vless',index=1,security='tls')],fm={}))
        p=self.open(390,tab='conn',state=dict(sections=[SECOND]),secondary=second)
        p.locator('.zm-sec[data-id=two]').click()
        expect(self.q('fm-1')).to_have_attribute('aria-label','Фрагментация TLS · Узел · Выкл. · Из подписки')
        self.hit('fm-1','fm-on','fm-save')
        expect(p.locator('.sv-fm-result')).to_contain_text('Сохранено')
        self.assertEqual(self.calls('sub_fm'),['~two~on:Узел'])
        self.assertFalse(self.calls('sub_node'))
        self.hit('fm-close')
        p.locator('.zm-sec[data-id=main]').click()
        expect(self.q('fm-1')).to_have_attribute('aria-label','Фрагментация TLS · Север · 01 · Выкл. · Из подписки')

    def test_visible_source_and_read_only_until_saved(self):
        p=self.servers(1280)
        expect(self.q('fm-2')).to_have_attribute('data-source','subscription')
        self.hit('fm-2','fm-on')
        self.assertFalse(self.calls('sub_fm') or self.calls('sub_node'))
        expect(self.q('fm-test')).to_be_disabled()
        self.hit('fm-close')
        expect(self.q('fm-2')).to_have_attribute('data-fm','off')
        self.assertFalse(self.calls('sub_fm'))

if __name__ == '__main__':
    unittest.main(verbosity=2)
