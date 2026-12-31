"""Offline UI verification using the real probeAll and section queue."""
import unittest
from playwright.sync_api import expect
from test_steer_workspace import Workspace

# Deliberately use local IDs different from the subscription's global IDs.
RPC = r"""() => {
    const orig = zm.steerAction;
    let retry = true;
    zm.steerAction = async function(action, arg) {
        if (action !== 'sub_scan') return orig(action, arg);
        calls.push([action,arg]);
        if (arg.startsWith('start:')) {
            if (opt.kind === 'busy') return {busy:true};
            if (opt.kind === 'legacy') return {legacy:true};
            return {token:'Test0001'};
        }
        if (arg.startsWith('stop:')) return {};
        if (arg.startsWith('ack:')) return opt.kind==='changed' ? {stale:true} : {ok:true};
        if (opt.kind==='retry' && retry) { retry=false; throw Error('RPC'); }
        if (opt.kind==='stale') return {stale:true};
        const parts = [];
        const ids = nodes.map(x=>x.index).filter(x=>!(sub.hidden||[]).includes(x));
        for (let k=0;k<ids.length;k+=3) {
            const group=ids.slice(k,k+3);
            const local=group.map(x=>x+100);
            const results=local.map((x,j)=>({index:x,ok:![1,11,13].includes(group[j]),
                handshake_ms:555,ttfb_ms:22+group[j]}));
            const data=group.includes(10) ? {singles:results.map((r,j)=>group[j]===10?null:{results:[r]})} : {results};
            parts.push({ids:group,local,data});
        }
        if(opt.kind==='wrong-index') parts[0].local[0]++;
        if(opt.kind==='duplicate') parts[0].ids[1]=parts[0].ids[0];
        if(opt.kind==='missing') parts.pop();
        if(opt.kind==='not-boolean') parts[0].data.results[1].ok='false';
        const start=Number(arg.split(':')[2]), end=Math.min(start+6,parts.length);
        return {parts:parts.slice(start,end),cursor:end,done:end===parts.length};
    };
}"""


class ScanUI(Workspace):
    def begin(self, width=1280, kind='', count=63, **kwargs):
        p = self.open(width, count=count, kind=kind, sub={'scan_rev':'rev', **kwargs})
        p.evaluate(RPC)
        self.hit('tab-servers','probe')
        # The button can still belong to the previous frame until the first repaint.
        if kind in ('','retry') and kwargs.get('lat_mode') != 'fast':
            p.wait_for_function("() => calls.some(([a,s]) => a==='sub_scan' && s.startsWith('ack:'))",timeout=15000)
        elif kind not in ('','busy','legacy'):
            p.wait_for_function("() => calls.some(([a,s]) => a==='sub_scan' && s.startsWith('stop:'))",timeout=15000)
        expect(self.q('probe')).to_be_enabled(timeout=15000)
        return p

    def test_mobile_full_scan_filters_active_and_tcp_only(self):
        p = self.begin(360,hidden=[2])
        expect(p.locator('.sv-status')).to_contain_text('58 из 62 · с ошибкой 3 · без результата 1')
        self.assertEqual(self.calls('sub_scan'), ['start:rev']+
                         ['read:Test0001:'+str(n) for n in (0,6,12,18)]+['ack:Test0001:21'])
        self.assertEqual(self.calls('sub_tcp'),['1,10,11,13'])
        self.assertFalse(self.calls('sub_probe'))
        self.hit('filter-error')
        expect(p.locator('.sv-node')).to_have_count(3)
        for msg in ['Сбой теста','Нет ответа','Сбой запроса']:
            expect(p.locator('.sv-servers')).to_contain_text(msg)
        self.geometry()

    def test_retry_uses_the_same_cursor_and_does_not_restart(self):
        p = self.begin(kind='retry')
        self.assertEqual(self.calls('sub_scan')[:3],['start:rev','read:Test0001:0','slow:Test0001:0'])
        expect(p.locator('.sv-status')).to_contain_text('59 из 63')
        self.hit('filter-pending')
        expect(p.locator('.sv-node')).to_have_count(1)
        expect(p.locator('.sv-node')).to_contain_text('Только TCP')

    def test_bad_packets_and_stale_results_never_count_as_success(self):
        for kind in ['duplicate','wrong-index','not-boolean','missing','stale','changed']:
            with self.subTest(kind=kind):
                p = self.begin(kind=kind,count=6)
                self.assertIn('stop:Test0001:', ' '.join(self.calls('sub_scan')))
                expect(self.q('filter-ok')).to_contain_text('0')
                expect(self.q('filter-pending')).to_contain_text('6')
                self.assertFalse(self.calls('sub_probe'))
                p.context.close()

    def test_no_downgrade_on_lock_conflict(self):
        self.begin(kind='busy',count=4)
        self.assertEqual(self.calls('sub_scan'),['start:rev'])
        self.assertFalse(self.calls('sub_probe') or self.calls('sub_tcp'))

    def test_underlay_uses_existing_flow(self):
        self.begin(kind='legacy',count=3)
        self.assertEqual(self.calls('sub_scan'),['start:rev'])
        self.assertEqual(self.calls('sub_tcp'),['1,2,3'])

    def test_fast_never_calls_new_vpn_probe(self):
        self.begin(count=3,lat_mode='fast')
        self.assertFalse(self.calls('sub_scan') or self.calls('sub_probe'))
        self.assertEqual(self.calls('sub_tcp'),['1,2,3'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
