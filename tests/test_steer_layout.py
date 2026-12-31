"""Responsive Steer workspace. Run with STEER_BROWSER=chromium, firefox or webkit."""
import unittest
from playwright.sync_api import expect
from test_steer_workspace import Workspace


class Layout(Workspace):
    def resize(self, p, w, h):
        p.set_viewport_size(dict(width=w,height=h))
        # Sample the first frame too. Even a very short padding transition can clip the last tab.
        overflow=p.evaluate("""async () => {
            await new Promise(resolve=>requestAnimationFrame(resolve));
            const nav=document.querySelector('.sv-nav');
            const delta=nav ? nav.scrollWidth-nav.clientWidth : 0;
            await new Promise(resolve=>requestAnimationFrame(resolve));
            return delta;
        }""")
        self.assertLessEqual(overflow,1,(w,h))

    def assert_reachable(self, el):
        expect(el).to_be_in_viewport()
        self.assertTrue(el.evaluate("""el => {
            const r=el.getBoundingClientRect();
            const top=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
            return top && el.contains(top);
        }"""),el)

    def test_mobile_menu_at_bottom_without_subscription_and_after_resize(self):
        for start in ('?start',''):
            p=self.open(390,start)
            self.hit('tab-servers')
            if start:
                expect(p.get_by_role('button',name='Настроить подключение',exact=True)).to_be_visible()
            else:
                expect(self.q('fm-2')).to_be_visible()
            nav=p.locator('.sv-nav')
            for w,h in [(390,844),(430,932),(360,800),(320,620),(412,915),(390,844)]:
                with self.subTest(width=w,height=h,start=start):
                    self.resize(p,w,h)
                    for where in ('0','document.documentElement.scrollHeight'):
                        p.evaluate('window.scrollTo(0,'+where+')')
                        delta=nav.evaluate('el=>innerHeight-el.getBoundingClientRect().bottom')
                        self.assertLessEqual(abs(delta),1,(w,h,where,delta))
                        self.assert_reachable(self.q('tab-servers'))
            self.q('tab-settings').tap()
            self.q('tab-servers').tap()
            expect(self.q('tab-servers')).to_have_attribute('aria-pressed','true')
            self.assertLessEqual(abs(nav.evaluate('el=>innerHeight-el.getBoundingClientRect().bottom')),1)
            p.close()

    def test_mobile_tabs_keep_their_size_when_scrollbar_appears(self):
        # Headless Chromium hides classic scrollbars by default.
        if self.browser.browser_type.name=='chromium':
            self.browser=self.pw.chromium.launch(ignore_default_args=['--hide-scrollbars'],
                args=['--disable-features=OverlayScrollbar,OverlayScrollbars'])
            self.addCleanup(self.browser.close)
        p=self.open(390,'?start')
        for w,h in [(390,844),(320,900),(430,932)]:
            self.resize(p,w,h)
            reference=None
            for key in ['services','servers','devices','exclusions','settings','route','servers']:
                with self.subTest(width=w,tab=key):
                    self.hit('tab-'+key)
                    expect(self.q('tab-'+key)).to_have_attribute('aria-pressed','true')
                    if key in ['services','servers']:
                        self.assertEqual(p.evaluate('document.documentElement.scrollHeight>innerHeight+1'),key=='services')
                    bounds=p.locator('.sv-nav, .sv-nav button').evaluate_all("""els=>els.map(e=>{
                        const r=e.getBoundingClientRect();
                        return [r.left,r.top,r.width,r.height];
                    })""")
                    self.assertEqual(len(bounds),7)
                    reference=reference or bounds
                    for i,(before,after) in enumerate(zip(reference,bounds)):
                        for axis,(a,b) in enumerate(zip(before,after)):
                            self.assertAlmostEqual(a,b,delta=1 if axis==1 else 0.1,msg=(key,i,before,after))
                    self.assert_reachable(self.q('tab-settings'))
        p.close()

    def test_mobile_dock_never_covers_navigation(self):
        for w in [320,390]:
            with self.subTest(width=w):
                p=self.open(w)
                self.resize(p,w,650)
                self.hit('tab-exclusions')
                field=p.get_by_label('Адреса исключений')
                field.fill('office.example')
                bar=p.locator('.zm-dock .zm-savebar:visible')
                expect(bar).to_be_visible()
                p.wait_for_function("""() => {
                    const bar=document.querySelector('.zm-dock-on .zm-savebar');
                    const nav=document.querySelector('.sv-nav');
                    return bar && nav.getBoundingClientRect().bottom<=bar.getBoundingClientRect().top+1;
                }""")
                for where in ('0','document.documentElement.scrollHeight'):
                    p.evaluate('window.scrollTo(0,'+where+')')
                    for key in ['services','servers','devices','route','exclusions','settings']:
                        self.assert_reachable(self.q('tab-'+key))
                    for b in bar.locator('button').all():
                        self.assert_reachable(b)
                self.q('tab-settings').tap()
                self.assert_reachable(self.q('tab-exclusions'))
                self.q('tab-exclusions').tap()
                expect(field).to_have_value('office.example')
                expect(bar).to_be_visible()
                bar.get_by_text('Отменить').click()
                expect(bar).to_have_count(0)
                self.assertFalse(self.calls('list_set'))
                p.close()

    def test_no_split_short_labels_in_empty_and_offline_states(self):
        for query in ('?start','?offline',''):
            p=self.open(320,query)
            for w in [320,360,390,430,768,1280]:
                self.resize(p,w,720)
                for el in [self.q('setup').locator('.sv-text'),p.locator('.sv-brand strong')]:
                    self.assertTrue(el.evaluate("""e=>{
                        const r=document.createRange(); r.selectNodeContents(e);
                        return Array.from(r.getClientRects()).every(line=>Math.abs(line.top-r.getBoundingClientRect().top)<1)
                            && e.getBoundingClientRect().right<=innerWidth;
                    }"""),(w,query))
                self.geometry()
            p.close()

    def test_wizard_always_starts_at_current_step(self):
        for w in [320,1366]:
            p=self.open(w)
            self.resize(p,w,610)
            self.hit('setup')
            expect(self.q('setup')).to_have_count(0)
            for i,button in enumerate(['use-existing','keep','complete','done'],1):
                step=p.locator('.sv-step[aria-current=step]')
                expect(step).to_have_count(1)
                expect(step).to_contain_text(str(i))
                expect(step).to_be_in_viewport()
                if i==2:
                    expect(self.q('keep')).to_be_in_viewport()
                self.hit(button)
            expect(self.q('setup')).to_be_visible()
            self.assertFalse(self.calls('sub_node') or self.calls('lists'))
            p.close()

    def test_route_has_one_form_and_service_shortcut_reveals_result(self):
        for w in [320,1366]:
            p=self.open(w)
            self.hit('tab-route','details-route')
            expect(p.locator('h3:visible').filter(has_text='Куда пойдёт запрос')).to_have_count(1)
            self.hit('tab-services')
            expect(self.q('check-18')).to_have_count(0)
            expect(self.q('service-18')).to_be_enabled()
            self.hit('check-0')
            expect(p.locator('.sv-path')).to_contain_text('youtube.com')
            expect(p.locator('.sv-path')).to_be_in_viewport()
            self.hit('domain-17')
            expect(p.locator('.sv-path')).to_contain_text('zoom.us')
            expect(p.locator('.sv-path')).to_be_in_viewport()
            expect(p.locator('h3:visible').filter(has_text='Куда пойдёт запрос')).to_have_count(1)
            self.assertEqual(self.calls('explain'),['youtube.com','zoom.us'])
            p.close()

    def test_small_viewport_device_draft_and_dialog(self):
        for w in [320,390,1024]:
            p=self.open(w)
            self.resize(p,w,660)
            self.hit('tab-devices')
            self.q('device-0').select_option('only')
            expect(self.q('review')).to_be_visible()
            if w<=390:
                self.assert_reachable(self.q('device-0'))
                self.assert_reachable(self.q('tab-route'))
            self.assert_reachable(self.q('review'))
            self.assert_reachable(self.q('discard'))
            self.hit('review')
            for key in ['cancel','confirm']:
                self.assert_reachable(self.q(key))
                self.assertGreaterEqual(round(self.q(key).bounding_box()['height'],2),44)
            self.hit('cancel')
            expect(self.q('device-0')).to_have_value('only')
            self.hit('discard')
            self.assertFalse(self.calls('devs_set'))
            p.close()

    def test_background_read_does_not_eat_a_pressed_button(self):
        p=self.open(1366,hold='custom')
        p.wait_for_function("() => typeof releaseRead==='function'")
        self.hit('tab-settings')
        button=self.q('diagnose')
        button.hover()
        p.mouse.down()
        try:
            p.evaluate('releaseRead()')
            expect(p.locator('main')).to_have_attribute('data-called-sub_status','true')
            p.evaluate('() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))')
        finally:
            p.mouse.up()
        expect(p.locator('main')).to_have_attribute('data-called-diag','true')
        self.assertEqual(len(self.calls('diag')),1)

    def test_initial_read_precedes_editing_both_lists(self):
        p=self.open(390,hold='custom',custom='private.example',exclude='office.example')
        p.wait_for_function("() => typeof releaseRead==='function'")
        self.hit('tab-exclusions')
        exclude=p.get_by_label('Адреса исключений')
        expect(p.get_by_text('Загружаем список…',exact=True).filter(visible=True)).to_be_visible()
        expect(exclude).to_have_count(0)
        self.hit('tab-services','details-services')
        custom=p.get_by_label('Адреса своего списка')
        expect(custom).to_have_count(0)
        p.evaluate('releaseRead()')
        expect(custom).to_have_value('private.example')
        self.hit('tab-exclusions')
        expect(exclude).to_have_value('office.example')
        self.assertFalse(self.calls('list_set'))

    def test_initial_read_failure_allows_retry_without_blank_overwrite(self):
        p=self.open(1366,fail='list_get',exclude='office.example',custom='local.example')
        self.hit('tab-exclusions')
        retry=p.get_by_role('button',name='Загрузить снова',exact=True)
        expect(retry).to_be_visible()
        expect(p.get_by_label('Адреса исключений')).to_have_count(0)
        p.evaluate("scenario.fail=''")
        retry.click()
        expect(p.get_by_label('Адреса исключений')).to_have_value('office.example')
        self.hit('tab-services','details-services')
        expect(p.get_by_label('Адреса своего списка')).to_have_count(0)
        retry.click()
        expect(p.get_by_label('Адреса своего списка')).to_have_value('local.example')
        self.assertFalse(self.calls('list_set'))

    def test_width_boundaries_and_active_focus(self):
        p=self.open(1366)
        for tab in ['services','servers','devices','route','exclusions','settings']:
            self.hit('tab-'+tab)
            if tab=='servers':
                expect(self.q('fm-2')).to_be_visible()
            if tab=='devices':
                expect(self.q('device-0')).to_be_visible()
            for w in [320,360,390,430,722,723,768,852,853,1024,1218,1366]:
                self.resize(p,w,780)
                with self.subTest(tab=tab,width=w):
                    self.geometry()
                    expect(self.q('tab-'+tab)).to_have_attribute('aria-pressed','true')
            if tab!='exclusions':
                self.hit('details-'+tab)
                for w in [320,390,768,1366]:
                    self.resize(p,w,780)
                    self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(tab,w))
                self.hit('details-'+tab)
                expect(self.q('details-'+tab)).to_be_focused()

    def test_confirm_long_list_with_keyboard(self):
        p=self.open(360)
        self.resize(p,360,440)
        self.hit('service-0','service-2','service-3','service-4','service-5','service-7','service-8','review')
        expect(self.q('cancel')).to_be_focused()
        self.q('confirm').scroll_into_view_if_needed()
        self.assert_reachable(self.q('confirm'))
        p.keyboard.press('Escape')
        expect(p.locator('dialog')).to_have_count(0)
        expect(self.q('review')).to_be_focused()
        self.assertFalse(self.calls('lists'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
