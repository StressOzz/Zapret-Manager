"""Offline shell contracts. Run under BusyBox ash or POSIX sh on Linux."""
import json
import re
import time
import unittest

import test_steer_fm as fm

SCAN = fm.functions('_st_scan_rev', '_st_scan_limit', '_st_scan_probe', '_st_scan_batch',
                    '_st_scan_valid', '_st_scan_work', 'steer_sub_scan', '_st_lat_mode',
                    '_zm_excl_hits') + re.search(r"(?m)^ZM_FOLD_AWK=.*\n.*'\n", fm.SOURCE)[0]
FAKE = r'''
stl_version() { echo 2.8.4; }
_st_over_dev() { [ ! -f via ] || echo bound; }
_st_scan_limit() { echo 3; }
steer() {
    proto="$1"
    shift
    if [ "$1" = fm_probe ]; then
        cp "$3" seen.fm
        shift 3
    else
        shift
    fi
    if [ "$1" = --insecure ]; then shift; echo 1 > seen.insecure; fi
    printf '%s %s %s %s %s %s\n' "$proto" "$1" "$2" "$3" "$4" "$STEER_NOPQ" >> calls
    if [ -f delay ]; then sleep 0.25; fi
    if [ "$1" = --nodes ] && [ -f unsupported ]; then return 2; fi
    if [ -f unavailable ]; then return 1; fi
    printf '{"results":['
    sep=""
    for i in $(echo "$2" | tr ',' ' '); do
        printf '%s{"index":%s,"ok":true,"ttfb_ms":45}' "$sep" "$i"
        sep=,
    done
    echo ']}'
}
'''


class Scan(unittest.TestCase):
    def setUp(self):
        self.s = s = fm.Settings()
        s.setUp()
        self.addCleanup(s.doCleanups)
        self.d = s.root
        self.run_dir = self.d / 'run'
        self.lib = self.d / 'lib'
        with self.lib.open('a') as f:
            f.write('\n' + SCAN + FAKE)
        for mod in ['proxy','hysteria2','vless']:
            plug = s.plug / mod
            plug.mkdir(exist_ok=True)
            (plug/'plugin.json').write_text('{"usage":"--nodes N,N,..."}')
        for d in [s.main, s.other]:
            (d/'lat.mode').write_text('real\n')

    def request(self, mode, prefix=''):
        return json.loads(self.s.sh('steer_action sub_scan "$1"', prefix+mode))

    def revision(self, sec='main'):
        return self.s.sh('_st_bind "$1"; _st_scan_rev',sec)

    def start(self):
        return self.request('start:'+self.revision())['token']

    def collect(self, token, prefix=''):
        pos = 0
        parts = []
        for _ in range(150):
            r = self.request(f'read:{token}:{pos}',prefix)
            self.assertNotIn('stale',r)
            parts.extend(r['parts'])
            pos = r['cursor']
            self.assertEqual(len(parts),pos)
            self.assertLessEqual(len(r['parts']),6)
            if r.get('done'):
                self.assertEqual(self.request(f'ack:{token}:{pos}',prefix),{'ok':True})
                return parts
            time.sleep(.025)
        self.fail('missing end of scan')

    def wait_unlock(self):
        for _ in range(150):
            if not (self.run_dir/'ping.lock').exists():
                return
            time.sleep(.025)
        self.fail('leaked lock')

    def test_mixed_indices_hidden_and_noauto(self):
        d = self.s.main
        (d/'sub.nodes').write_text('0\tvless\t0\t0\tAlpha\n1\tsocks\t0\t0\tB\n'
                                  '2\thysteria2\t0\t0\tC\n3\tvless\t1\t1\tDelta\n4\tvless\t2\t2\tE\n'
                                  '5\tvless\t3\t3\tF\n6\ttrojan\t1\t1\tFilter\n')
        (d/'sub.hidden').write_text('Delta\n')
        (d/'sub.noauto').write_text('B\n')
        (d/'sub.exclude').write_text('filter\n')
        (d/'sub.fm').write_text('on\tAlpha\noff\tE\n')
        (d/'sub.insecure').touch()
        (self.d/'nopq').touch()
        parts = self.collect(self.start())
        self.assertEqual([(x['ids'],x['local']) for x in parts],
                         [([0],[0]),([1],[0]),([2],[0]),([4,5],[2,3])])
        calls = (self.d/'calls').read_text().splitlines()
        for mod in ['proxy','vless','hysteria2']:
            self.assertTrue(any(x.startswith(mod+'-probe') for x in calls))
        self.assertTrue(all(x.endswith('--timeout 8 1') for x in calls))
        self.assertTrue((self.d/'seen.insecure').is_file())
        spec = json.loads((self.d/'seen.fm').read_text())['outputs']['fm_probe']
        self.assertEqual((spec['fm_on'],spec['fm_off'],spec['insecure']),(['Alpha'],['E'],True))
        self.wait_unlock()
        self.assertFalse(list(self.run_dir.glob('scan.*')))

    def test_lock_snapshot_lifetime_and_stale(self):
        (self.d/'delay').touch()
        rev = self.revision()
        token = self.start()
        self.assertEqual(self.request('start:'+rev),{'busy':True})
        job = self.run_dir/('scan.main.'+token)
        self.assertEqual(job.stat().st_mode & 0o777, 0o700)
        (self.s.main/'sub.fm').write_text('on\tAlpha\n')
        self.assertNotEqual(self.revision(),rev)
        self.assertEqual(self.request('start:'+rev),{'stale':True})
        self.assertEqual(self.request(f'read:{token}:0'),{'stale':True})
        self.wait_unlock()
        self.assertFalse((job/'sub.txt').exists())
        self.assertFalse((job/'fm').exists())

    def test_cancel_and_private_sections(self):
        (self.d/'delay').touch()
        token = self.request('start:'+self.revision('s2'),'~s2~')['token']
        self.assertEqual(self.request(f'read:{token}:0'),{'stale':True})
        self.request(f'stop:{token}:0','~s2~')
        self.wait_unlock()
        self.assertEqual(self.request(f'read:{token}:0','~s2~'),{'stale':True})

    def test_legacy_and_active_underlay_do_not_launch_direct_probe(self):
        for marker in (self.d/'via',self.s.main/'lat.mode'):
            marker.write_text('fast\n')
            self.assertEqual(self.request('start:'+self.revision()),{'legacy':True})
            marker.unlink()
        self.assertFalse((self.d/'calls').exists())

    def test_invalid_requests(self):
        for v in ['read:../../ab:0','read:12345678:0:1','read:12345678:08',
                  'ack:.:0','stop:../other:0','read:12345678:999999999','read::1','bad']:
            with self.subTest(v=v):
                self.assertIn('error',self.request(v))
        self.assertFalse((self.d/'calls').exists())

    def test_cache_survives_reads_only(self):
        cache = self.d/'steer.vpnprobe'
        cache.write_text('fixture')
        self.collect(self.start())
        self.assertTrue(cache.exists())
        self.s.sh('steer_sub_tcp() { :; }; steer_action sub_tcp 0')
        self.assertTrue(cache.exists())
        self.s.sh('steer_sub_action() { :; }; steer_action sub_hide x')
        self.assertFalse(cache.exists())

    def test_fallback_is_per_index_and_never_promotes_missing_result(self):
        (self.d/'unsupported').touch()
        a=self.collect(self.start())[0]['data']['singles']
        self.assertEqual([x['results'][0]['index'] for x in a],[0,1])
        self.wait_unlock()
        (self.d/'unavailable').touch()
        self.assertEqual(self.collect(self.start())[0]['data']['singles'],[None,None])

    def test_old_plugin_and_multiple_pages(self):
        self.s.rows([str(i) for i in range(63)])
        (self.s.plug/'vless/plugin.json').write_text('{}')
        a=self.collect(self.start())
        self.assertEqual([x['ids'] for x in a],[[i] for i in range(63)])
        self.assertNotIn('--nodes',(self.d/'calls').read_text())

    def test_worker_limit_recovers_but_respects_memory(self):
        # Record the number of completed requests at each scheduling boundary.
        # With one node per command, the waves are 3, 1, 2, 1, 3, 1, 2, 3.
        (self.s.plug/'vless/plugin.json').write_text('{}')
        self.s.rows([str(i) for i in range(16)])
        (self.d/'calls').touch()
        with self.lib.open('a') as f:
            f.write("""
_st_scan_limit() {
    local completed
    completed="$(wc -l < calls)"
    echo "$completed" >> boundaries
    case "$completed" in
        3|10) : > "$job/slow"; echo 3 ;;
        6) echo 1 ;;
        *) echo 3 ;;
    esac
}
""")
        a=self.collect(self.start())
        self.assertEqual(len(a),16)
        self.assertEqual([int(x) for x in (self.d/'boundaries').read_text().split()],
                         [0,3,4,6,7,10,11,13])

    def test_cpu_and_memory_boundaries(self):
        with self.lib.open('a') as f:
            f.write('\n'+fm.functions('_st_scan_limit').replace('/proc/meminfo','mem').replace('/proc/cpuinfo','cpu'))
        for cpus,kb,limit in [(1,100000,1),(2,0,1),(2,32767,1),(2,32768,2),(2,65535,2),(2,65536,3),(8,999999,3)]:
            (self.d/'mem').write_text('MemAvailable: %d kB\n'%kb)
            (self.d/'cpu').write_text('processor : 0\n'*cpus)
            self.assertEqual(self.s.sh('_st_scan_limit').strip(),str(limit))


    def tcp_runner(self):
        with self.lib.open('a') as f:
            f.write('\n'+fm.functions('steer_sub_tcp')+r'''
_zm_has() { return 0; }
_st_hp_build() { :; }
_st_tcp_one() {
    echo "$1 $2 $3 $5" >> tcp.calls
    if [ "$1" = wait ] && [ "$3" = 3 ]; then : > "$4"; return; fi
    if [ "$1" = closed ]; then : > "$4"; return; fi
    echo 37 > "$4"
}
''')
        return lambda ids: json.loads(self.s.sh('steer_action sub_tcp "$1"',ids))['results']

    def test_tcp_merge_preserves_modules_retries_and_interface(self):
        check = self.tcp_runner()
        (self.s.main/'sub.nodes').write_text('0\tvless\t0\t0\tA\n1\tsocks\t0\t0\tB\n'
                                            '2\thysteria2\t0\t0\tC\n3\tvless\t1\t1\tD\n')
        (self.s.main/'sub.nodes.hp').write_text('proxy\t0\twait\t200\nvless\t1\tclosed\t300\n'
                                               'vless\t0\t::1\t100\n')
        (self.d/'via').touch()
        self.assertEqual(check('3,0,2,1,1,90'),{'0':{'ok':True,'ms':37},'1':{'ok':True,'ms':37},
                          '2':{'core':True},'3':{'ok':False},'90':{'core':True}})
        self.assertCountEqual((self.d/'tcp.calls').read_text().splitlines(),[
            '::1 100 3 bound','wait 200 3 bound','wait 200 6 bound',
            'closed 300 3 bound','closed 300 6 bound'])
        self.assertFalse(list(self.run_dir.glob('tcp.*')))

    def test_missing_port_table_uses_core_without_fake_success(self):
        self.assertEqual(self.tcp_runner()('0,1'),{'0':{'core':True},'1':{'core':True}})
        self.assertFalse((self.d/'tcp.calls').exists())

    def test_interrupted_single_not_replayed_as_new_success(self):
        self.s.rows(['Only'])
        (self.d/'unavailable').touch()
        self.assertEqual(self.collect(self.start())[0]['data'],{'singles':[None]})
        self.assertEqual(len((self.d/'calls').read_text().splitlines()),1)

    def test_subscription_replaced_during_check(self):
        (self.d/'delay').touch()
        token = self.start()
        for _ in range(100):
            if (self.d/'calls').exists(): break
            time.sleep(.01)
        self.assertTrue((self.d/'calls').exists())
        (self.s.main/'sub.txt').write_text('different\n')
        self.wait_unlock()
        self.assertEqual(self.request(f'read:{token}:0'),{'stale':True})

    def test_read_cursor_is_idempotent(self):
        self.s.rows([str(i) for i in range(21)])
        token = self.start()
        self.wait_unlock()
        first = self.request(f'read:{token}:0')
        retry = self.request(f'slow:{token}:0')
        self.assertEqual(first,retry)
        self.assertEqual(first['cursor'],6)
        self.assertFalse(first.get('done'))
        last = self.request(f'read:{token}:6')
        self.assertEqual(last['cursor'],7)
        self.assertTrue(last['done'])
        self.assertEqual(self.request(f'ack:{token}:7'),{'ok':True})


if __name__ == '__main__':
    unittest.main(verbosity=2)
