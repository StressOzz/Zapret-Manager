"""Offline regression tests. Run python3 tests/test_steer_fm.py on Linux.

Optional STEER_TEST_BIN and STEER_TEST_PLUG point to an isolated Steer CLI
and its plugins directory. Only loopback TLS and temporary files are used.
"""
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import tempfile
import threading
import unittest
from urllib.parse import quote

SOURCE = (Path(__file__).resolve().parents[1] / "ZapretManager_LuCI.sh").read_text(encoding="utf-8")
SHELL = shlex.split(os.getenv("TEST_SH", "sh"))
CLI = os.getenv("STEER_TEST_BIN")
PLUG = os.getenv("STEER_TEST_PLUG")


def block(marker):
    i = SOURCE.index("\n", SOURCE.index(marker + " << 'ZM_INSTALLER_EOF'"))
    return SOURCE[i + 1:SOURCE.index("\nZM_INSTALLER_EOF", i)] + "\n"


def functions(*names):
    # Extract the installed functions, skipping the initial module loader stubs.
    out = []
    for name in names:
        i = SOURCE.rindex("\n" + name + "() ") + 1
        end = SOURCE.index("\n", i)
        first = SOURCE[i:end]
        if first.endswith("{") or first.endswith("("):
            if name == "stl_sub_norm":
                end = SOURCE.index("\nstl_sub_nodes()", i)
            elif name == "stl_sub_nodes":
                end = SOURCE.index("\nstl_sub_check()", i)
            else:
                end = SOURCE.index("\n" + ("}" if first.endswith("{") else ")") + "\n", i) + 2
        out.append(SOURCE[i:end])
    return "\n".join(out) + "\n"


LIB = re.search(r"(?ms)^ZM_JESC_AWK='.*?^'\n", SOURCE)[0] + functions(
    "esc", "_stl_js", "_stl_insec", "_stl_insec_arg", "_stl_fm_supported",
    "_stl_fm_fields", "_stl_probe_run", "stl_probe", "_stl_tun_json", "_stl_member",
    "_stl_vpn_outs", "_stl_sec_vpn_outs", "_stl_mod_of", "stl_sub_norm", "stl_sub_nodes",
    "_st_bind", "_st_fm_save", "_st_fm_commit", "do_steer_fm", "_st_nodes_json", "_st_sub_commit",
    "steer_sub_action", "steer_action", "steer_sub_probe", "_st_sec_ok",
    "do_steer_sub_set", "do_steer_sub_update", "do_steer_sub_remove",
) + r'''
ST_DIR="$PWD/main"; ST_SEC_DIR="$PWD/sections"; JOBS_DIR="$PWD"
ST_RUN="$PWD/run"; STL_TMP="$ST_RUN"; ST_OFF="$PWD/off"; ST_STOP_FLAG="$PWD/stop"
ST_NOPQ_ON="$PWD/nopq"; STL_VPN_PROTOS="vless hysteria2"; _ZM_CTL='[[:cntrl:]]'
_st_bind main
_st_installed() { return 0; }
_st_vpn_ok() { return 0; }
_st_work() { return 0; }
_st_use_vpn() { test "$ACTIVE" = yes; }
_st_blocker() { :; }
_st_running() { return 1; }
_st_sub_via_clear() { :; }
_st_onfail() { echo drop; }
_st_nodes() { test -s "$ST_SUB_NODES" && echo "$ST_SUB_NODES"; }
_st_over_dev() { :; }
stl_has() { return 0; }
_stl_t() { shift; "$@"; }
stl_sub_mods() { echo vless; }
_stl_mod_x() { test "$1" = vless; }
job_start() {
    printf '%s\n' "$1 $2" > "$PWD/job"
    shift
    "$@" > "$PWD/apply.log" || { echo '{"error":"apply failed"}'; return 1; }
    echo '{"started":true}'
}
do_steer_switch() { test "$SWITCH_FAIL" != yes; }
_st_phase() { :; }
_st_need_ext() { return 0; }
_rb_say() { :; }
_st_sub_kind() { echo url; }
_st_sub_fetch() { _st_sub_commit; printf '%s\n' "$1" > "$ST_SUB_URL"; }
_st_sub_auto_get() { echo 3; }
_st_sub_node_gone() { :; }
_st_grp_cur() { :; }
_st_sub_apply() { :; }
_st_ping_cron() { :; }
_st_exit() { echo wan; }
_st_vpn_zone() { :; }
_st_sec_with() { :; }
_st_secs_url() { :; }
_st_sub_auto_set() { :; }
_st_warp_on() { return 1; }
'''


class Settings(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.main = self.root / "main"
        self.other = self.root / "sections/s2"
        self.plug = self.root / "plugins"
        for d in (self.main, self.other, self.root / "run", self.plug / "vless/kinds"):
            d.mkdir(parents=True)
        self.schema = self.plug / "vless/kinds/vless.schema.json"
        self.schema.write_text('{"fm_on":{}, "fm_off":{}}')
        self.rows(["Alpha", "Beta"])
        self.rows(["Alpha"], self.other)
        (self.root / "lib").write_text(LIB, encoding="utf-8")
        self.env = dict(STL_PLUG=str(self.plug), ACTIVE="no", LC_ALL="C", PATH=os.environ["PATH"])

    def rows(self, names, base=None):
        d = base or self.main
        (d / "sub.txt").write_text("synthetic\n")
        (d / "sub.nodes.meta").write_text("")
        (d / "sub.nodes").write_text("".join(
            f"{i}\tvless\t{i}\t{i}\t{k}\ttcp\ttls\t0\t{i}\t{k}\t0\n"
            for i, k in enumerate(names)), encoding="utf-8")

    def sh(self, script, *args, fail=False):
        r = subprocess.run(SHELL + ["-c", ". ./lib\n" + script, "test", *args],
                           env=self.env, cwd=self.root, capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(r.returncode != 0, fail, (script, r.stdout, r.stderr))
        return r.stdout

    def save(self, value, fail=False):
        reply = json.loads(self.sh('steer_action sub_fm "$1"', value, fail=fail))
        self.assertEqual("error" in reply, fail)
        return reply

    def status(self):
        return json.loads(self.sh('_st_nodes_json "$ST_SUB_NODES"'))

    def output(self, proto="vless", section="main"):
        result = self.sh('_st_bind "$2"; _stl_tun_json test "$1" "$ST_SUB" 1,0 - tun', proto, section)
        return json.loads("{" + result + "}}")["test"]

    def test_syntax(self):
        for name in ('"$_zmi_st/backend.sh"', '"$_zmi_st/mod/steer1.sh"', '"$_zmi_st/mod/steer2.sh"'):
            subprocess.run(SHELL + ["-n"], input=block(name), text=True, check=True)
        subprocess.run(SHELL + ["-n", "lib"], cwd=self.root, check=True)

    def test_sections_and_mixed_protocols(self):
        self.save("on:Alpha")
        self.save("~s2~off:Alpha")
        self.assertEqual(self.output()["fm_on"], ["Alpha"])
        self.assertEqual(self.output(section="s2")["fm_off"], ["Alpha"])
        self.assertNotIn("fm_on", self.output("hysteria2"))
        self.assertEqual(self.output()["nodes"], [1, 0])
        self.save("~s3~on:Alpha", fail=True)
        self.save("auto:Alpha")
        self.assertNotIn("fm_on", self.output())
        self.assertFalse((self.main / "sub.fm").exists())
        self.assertEqual(self.output(section="s2")["fm_off"], ["Alpha"])

    def test_switch_and_reset(self):
        self.env["ACTIVE"] = "yes"
        self.assertTrue(self.save("on:Alpha")["started"])
        self.assertEqual((self.root / "job").read_text().strip(), "steer do_steer_fm")
        self.save("off:Alpha")
        self.save("on:Beta")
        self.assertEqual(self.status()["fm"], {"fm_off": ["Alpha"], "fm_on": ["Beta"]})
        self.assertEqual((self.main / "sub.fm").stat().st_mode & 0o077, 0)
        self.save("auto:Beta")
        self.assertEqual(self.status()["fm"], {"fm_off": ["Alpha"]})

    def test_failed_apply_restores_previous_override(self):
        self.env.update(ACTIVE="yes", SWITCH_FAIL="yes")
        self.save("on:Alpha", fail=True)
        self.assertNotIn("fm_on", self.output())
        self.env["SWITCH_FAIL"] = "no"
        self.save("off:Alpha")
        self.env["SWITCH_FAIL"] = "yes"
        self.save("auto:Alpha", fail=True)
        self.assertEqual(self.output()["fm_off"], ["Alpha"])
        self.assertEqual(list(self.main.glob("sub.fm.*")), [])

    def test_refresh_reorder_rename_and_delete(self):
        self.save("on:Alpha")
        (self.main / "sub.url").write_text("https://source.invalid/demo")
        (self.main / "sub.txt.new").write_text("synthetic v2")
        self.sh('do_steer_sub_update')
        self.rows(["Beta", "Alpha"])
        self.assertEqual(self.output()["fm_on"], ["Alpha"])
        self.rows(["Beta", "Gamma"])
        self.save("on:Alpha", fail=True)
        self.save("auto:Alpha")
        self.assertEqual(self.status()["fm"], {})
        self.save("on:Gamma")
        (self.main / "sub.pending").write_text("https://different.invalid/demo")
        (self.main / "sub.txt.new").write_text("synthetic v3")
        self.sh("do_steer_sub_set")
        self.assertFalse((self.main / "sub.fm").exists())
        self.rows(["Gamma"])
        self.assertEqual(self.status()["fm"], {})

    def test_invalid_or_duplicate_names(self):
        self.rows(["Alpha", "Alpha", "Beta"])
        for bad in ["on:Alpha", "on:Alpha (2)", "on:ALPHA", "on:", "on", "enable:Beta",
                    "off:Beta\tBeta", "on:Beta\noff:Alpha"]:
            self.save(bad, fail=True)
        self.assertEqual(self.status()["fm"], {})

    def test_only_tls_and_reality(self):
        for proto, security in [("trojan", "tls"), ("hysteria2", "tls"), ("vless", "none")]:
            (self.main / "sub.nodes").write_text(f"0\t{proto}\t0\t0\tA\ttcp\t{security}\t0\t0\tA\t0\n")
            self.save("on:A", fail=True)
        (self.main / "sub.nodes").write_text("0\tvless\t0\t0\tA\ttcp\treality\t0\t0\tA\t0\n")
        self.save("on:A")
        self.assertEqual(self.output()["fm_on"], ["A"])

    def test_quotes_unicode_and_literal_names(self):
        keys = ['🌟 Тест "x" \\ путь:01', '$(touch unwanted)', '01', '1', '__proto__']
        self.rows(keys)
        for k in keys:
            self.save("on:" + k)
        self.assertEqual(self.output()["fm_on"], keys)
        self.assertEqual(self.status()["fm"]["fm_on"], keys)
        self.assertFalse((self.root / "unwanted").exists())

    def test_legacy_and_missing_schema(self):
        self.save("on:Alpha")
        self.schema.write_text('{"other":{}}')
        self.assertNotIn("fm_on", self.output())
        self.assertNotIn("fm", self.status())
        self.schema.unlink()
        self.save("off:Beta", fail=True)
        self.assertNotIn("fm_on", self.output())

    def test_probe_uses_matching_rules(self):
        self.save("on:Alpha")
        (self.main / "sub.insecure").touch()
        (self.root / "nopq").touch()
        mock = r'''
steer() {
    printf '%s\n' "$STEER_NOPQ" "$@" > argv
    if [ "$3" = --spec ]; then cp "$4" captured; fi
    echo '{"results":[{"ok":true}]}'
}
'''
        result = json.loads(self.sh(mock + 'steer_sub_probe 0'))
        self.assertTrue(result["results"][0]["ok"])
        self.assertEqual((self.root / "argv").read_text().splitlines()[:4],
                         ["1", "vless-probe", "fm_probe", "--spec"])
        probe = json.loads((self.root / "captured").read_text())["outputs"]["fm_probe"]
        for key in ("fm_on", "subscription", "insecure"):
            self.assertEqual(probe[key], self.output()[key])
        self.assertFalse(list((self.root / "run").iterdir()))
        self.sh(mock + 'stl_probe "$ST_SUB" hysteria2 2')
        self.assertNotIn("--spec", (self.root / "argv").read_text())
        self.save("auto:Alpha")
        self.sh(mock + 'stl_probe "$ST_SUB" vless 0')
        args = (self.root / "argv").read_text()
        self.assertIn("--insecure", args)
        self.assertNotIn("--spec", args)

    def test_subscription_removal(self):
        self.save("on:Alpha")
        self.save("~s2~off:Alpha")
        self.sh("do_steer_sub_remove")
        self.assertFalse((self.main / "sub.fm").exists())
        self.assertEqual(self.output(section="s2")["fm_off"], ["Alpha"])

    def test_probe_failure_cleans_up(self):
        self.save("on:Alpha")
        self.sh('steer() { return 1; }; stl_probe "$ST_SUB" vless 0', fail=True)
        self.assertFalse(list((self.root / "run").iterdir()))

    def test_disabled_and_bad_requests(self):
        self.env["ACTIVE"] = "yes"
        (self.root / "off").touch()
        (self.main / "sub.order").touch()
        (self.main / "sub.ping").touch()
        self.assertTrue(self.save("on:Alpha")["saved"])
        self.assertFalse((self.root / "job").exists())
        self.assertFalse((self.main / "sub.order").exists())
        self.assertFalse((self.main / "sub.ping").exists())
        self.save("off:Alpha\non:Beta", fail=True)
        self.assertEqual(self.status()["fm"], {"fm_on": ["Alpha"]})

    def test_replacing_same_source_keeps_overrides(self):
        self.save("on:Alpha")
        for f in ["sub.url", "sub.pending"]:
            (self.main / f).write_text("https://source.invalid/demo")
        (self.main / "sub.txt.new").write_text("synthetic")
        self.sh("do_steer_sub_set")
        self.assertEqual(self.output()["fm_on"], ["Alpha"])

    def test_group_output_scope(self):
        self.save("on:Alpha")
        self.save("~s2~off:Alpha")
        (self.root / "model").write_text("stun\ts2\tvless\t0\t-\nstun\ts2\thysteria2\t0\t-\n")
        out = json.loads("{" + self.sh('_stl_sec_vpn_outs model s2 "$ST_SEC_DIR/s2/sub.txt"') + "}")
        self.assertEqual(out["zmv2_vless"]["fm_off"], ["Alpha"])
        self.assertNotIn("fm_off", out["zmv2_hy2"])
        self.assertNotIn("fm_off", out["zm_vpn2"])

    def _mode_cycle(self, secondary):
        """Generate the real service/device/DNS rules without bringing up interfaces."""
        config = functions(
            "_st_exit", "_st_use_vpn", "_st_main_iface", "_st_masque_json",
            "_stl_spec", "_stl_rule", "_stl_dns_need", "_stl_ident", "_stl_label",
            "_stl_client", "_stl_tq", "_stl_untaken", "_stl_fo_take", "_stl_fo_apply",
        ) + r'''
STL_WARP_OUT=zm_warp; STL_MASQUE_OUT=zm_masque; ST_DIRECT_OUT=zm_direct
ST_EXCL_LIST=zm_excl
_st_warp_on() { return 0; }
_st_masque_on() { return 0; }
_st_masque_val() { echo "fake-$1"; }
_st_masque_srv() { echo example.invalid; }
_st_masque_sni() { echo example.invalid; }
_st_masque_port() { echo 443; }
_st_tun_live() { test "$1" = tunDemo; }
_st_sec_kind_check() { test "$2" = tunDemo; }
_st_sub_feats() { echo vless; }
_st_feats_ok() { return 0; }
_st_cttl() { echo 0; }
_st_realip() { echo off; }
_st_torrent() { echo direct; }
_st_quic() { echo block; }
_st_dnsmode() { echo tun; }
job_start() { test "$2" = do_steer_apply && echo ok; }
for mode in vpn warp vpn iface:tunDemo vpn masque vpn; do
    steer_action sub_exit "$mode" > action || exit 5
    grep -qx ok action || exit 6
    m="$(_st_exit)"
    test "$m" = "${mode%%:*}" || exit 7
    {
        printf 'main\t%s\nlan\tlanTest\n' "$m"
        case "$m" in
            vpn) printf 'vpn\t%s\ntun\tvless\t0\t-\n' "$ST_SUB";;
            warp) printf 'warp\twarpDemo\n';;
            iface) printf 'mif\ttunDemo\n';;
            masque) printf 'masque\t1\n';;
        esac
        if [ "$MIX" = 1 ]; then
            printf 'so\ts2\tvpn\t%s\nstun\ts2\tvless\t0\t-\n' "$ST_SEC_DIR/s2/sub.txt"
        fi
        printf 'sec\tmain\nsvc\tdemo\tTest\ndom\tmain.test\n'
        printf 'dev\tall\t192.0.2.10\ndev\tbyp\t192.0.2.11\nxdom\tdirect.test\n'
        if [ "$MIX" = 1 ]; then
            printf 'sec\ts2\nsvc\tmore\tOther\ndom\tother.test\n'
        fi
    } > model
    _stl_spec model || exit 8
done
'''
        self.env["MIX"] = str(int(secondary))
        baseline = [json.loads(row) for row in self.sh(config).splitlines()]
        self.save("on:Alpha")
        if secondary:
            self.save("~s2~off:Alpha")
        actual = [json.loads(row) for row in self.sh(config).splitlines()]
        modes = ["zm_vpn", "zm_warp", "zm_vpn", "zm_if", "zm_vpn", "zm_masque", "zm_vpn"]
        self.assertEqual(len(actual), len(modes))
        self.assertEqual(len(baseline), len(modes))
        for index, (before, after, out) in enumerate(zip(baseline, actual, modes)):
            with self.subTest(step=index, out=out):
                rules = after["rules"]
                self.assertEqual(next(r["out"] for r in rules if r["to"] == "demo"), out)
                self.assertEqual(after["dns"]["upstreams"]["zm_tun_cf"]["out"], out)
                devices = {r["out"] for r in rules if r["to"] == "all"}
                self.assertEqual(devices, {out, "zm_direct"})
                self.assertEqual({r["out"] for r in rules if r["to"] == "zm_excl"}, {"zm_direct"})
                if out == "zm_vpn":
                    self.assertEqual(after["outputs"][out].pop("fm_on"), ["Alpha"])
                if secondary:
                    self.assertEqual(after["outputs"]["zm_vpn2"].pop("fm_off"), ["Alpha"])
                    self.assertEqual(next(r["out"] for r in rules if r["to"] == "s2_more"), "zm_vpn2")
                self.assertEqual(after, before)
        self.assertEqual(self.status()["fm"], {"fm_on": ["Alpha"]})

    def test_four_outputs(self):
        self._mode_cycle(secondary=False)

    def test_four_outputs_with_independent_vless_section(self):
        self._mode_cycle(secondary=True)

    def test_other_protocols_keep_existing_output_and_probe(self):
        original = {p: self.output(p) for p in ("hysteria2", "socks", "vmess", "trojan", "shadowsocks", "http")}
        self.save("on:Alpha")
        for proto, config in original.items():
            with self.subTest(proto=proto):
                self.assertEqual(self.output(proto), config)
                self.sh(r'''
steer() { printf '%s\n' "$@" > argv; echo '{"results":[{"ok":true}]}'; }
stl_probe "$ST_SUB" "$(_stl_mod_of "$1")" 3
''', proto)
                args = (self.root / "argv").read_text().splitlines()
                kind = "hysteria2" if proto == "hysteria2" else "proxy"
                self.assertEqual(args, [kind + "-probe", str(self.main / "sub.txt"), "--node", "3", "--timeout", "8"])

    def test_installed_dependencies(self):
        checks = functions("_stl_dep_ok", "stl_has") + r'''
stl_v2() { return 0; }
_stl_mod_on() { case " $modules " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }
modules="net1 vless proxy hysteria2"
stl_has vpn && stl_has proxy && stl_has hysteria2 || exit 1
modules="vless"
if stl_has vpn; then exit 2; fi
modules="net1"
if stl_has vpn; then exit 3; fi
'''
        self.sh(checks)


@unittest.skipUnless(CLI and PLUG, "Set STEER_TEST_BIN and STEER_TEST_PLUG for native tests")
class Native(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.settings.setUp()
        self.addCleanup(self.settings.doCleanups)
        self.s = self.settings
        self.s.env.update(STL_PLUG=PLUG, CLI=CLI)
        self.s.env["STEER_TEST_VERSION"] = os.getenv("STEER_TEST_VERSION", "2.8.4")
        with (self.s.root / "lib").open("a") as f:
            f.write('\nsteer() { "$CLI" "$@"; }\n')

    def make(self, rows, port=18443):
        fm = quote('{"tcp":[{"type":"fragment","settings":{"packets":"tlshello","length":"10-20","delay":"0"}}]}')
        text = ""
        for i, (name, enabled) in enumerate(rows):
            text += (f"vless://00000000-0000-4000-8000-{i+1:012d}@localhost:{port}"
                     f"?type=tcp&security=tls&sni=sample.invalid"
                     + ("&fm=" + fm if enabled else "") + "#" + quote(name) + "\n")
        (self.s.main / "sub.txt").write_text(text)
        self.s.sh('stl_sub_nodes "$ST_SUB" "$ST_SUB_NODES" "$ST_SUB_NODES.meta"')
        status = self.s.status()
        self.assertEqual(len(status["nodes"]), len(rows), status)
        return status

    def chosen(self):
        spec = {"version": 2, "outputs": {"test": self.s.output()}}
        (self.s.root / "spec.json").write_text(json.dumps(spec, ensure_ascii=False))
        return json.loads(self.s.sh('steer vless-nodes test --spec "$PWD/spec.json"'))["nodes"]

    def test_real_parser_and_overrides(self):
        status = self.make([("Alpha", False), ("Beta", True)])
        if self.s.env["STEER_TEST_VERSION"] == "2.8.3":
            self.assertNotIn("fm", status)
            self.s.save("on:Alpha", fail=True)
            self.assertEqual(len(self.chosen()), 2)
            return
        self.assertEqual([n["fm_default"] for n in status["nodes"]], [False, True])
        self.s.save("on:Alpha")
        self.s.save("off:Beta")
        self.make([("Beta", True), ("Alpha", False)])
        beta, alpha = self.chosen()
        self.assertEqual((beta["fm_override"], alpha["fm_override"]), ("off", "on"))
        self.assertNotIn("fm", beta)
        self.assertEqual(alpha["fm"], "tlshello")
        self.make([("Other", False), ("Alpha", False)])
        self.assertNotIn("fm_override", self.chosen()[0])
        self.make([("Alpha", False), ("Alpha", False)])
        self.s.save("off:Alpha", fail=True)
        self.assertTrue(all("fm_override" not in v for v in self.chosen()))
        self.s.save("auto:Alpha")
        self.s.save("auto:Beta")
        self.assertEqual(self.s.status()["fm"], {})

    def test_large_rotating_subscription(self):
        rows = [("Node-%02d" % i, i % 2 == 0) for i in range(63)]
        self.make(rows)
        modern = self.s.env["STEER_TEST_VERSION"] != "2.8.3"
        if modern:
            self.s.save("on:Node-01")
            self.s.save("off:Node-02")
        for cut in (3, 25, 62):
            self.make(rows[cut:] + rows[:cut])
            effective = {n["name"]: n.get("fm") == "tlshello" for n in self.chosen()}
            expected = dict(rows)
            if modern:
                expected.update({"Node-01": True, "Node-02": False})
            self.assertEqual(effective, expected)

    def test_real_names_and_escaped_output(self):
        key = 'Зал "B" 🌐'
        self.make([("Other", False), (key, False)])
        if self.s.env["STEER_TEST_VERSION"] != "2.8.3":
            self.s.save("on:" + key)
        actual = self.chosen()
        self.assertEqual(actual[1]["name"], key)
        self.assertEqual(actual[1].get("fm") == "tlshello", self.s.env["STEER_TEST_VERSION"] != "2.8.3")

    def test_xray_json_and_uri_formats(self):
        # Both inputs are parsed by the VLESS plugin. No remote endpoint.
        transports = ["tcp", "ws", "grpc", "xhttp", "httpupgrade"]
        identity = "00000000-0000-4000-8000-000000000001"
        server = {"address": "localhost", "port": 18443,
                  "users": [{"id": identity, "encryption": "none"}]}
        links, outbounds = [], []
        for net in transports:
            streams = {"network": net, "security": "tls",
                       "tlsSettings": {"serverName": "example.invalid"}}
            if net == "grpc":
                streams["grpcSettings"] = {"serviceName": "demo"}
            if net == "xhttp":
                streams["xhttpSettings"] = {"path": "/demo", "mode": "packet-up"}
            outbounds.append({"protocol": "vless", "tag": "Sample-" + net,
                              "settings": {"vnext": [server]}, "streamSettings": streams})
            links.append(f"vless://{identity}@localhost:18443?type={net}&security=tls"
                         f"&sni=example.invalid&serviceName=demo&path=%2Fdemo#Sample-{net}")
        for kind, body in [("JSON", json.dumps({"outbounds": outbounds})), ("links", "\n".join(links))]:
            with self.subTest(kind=kind):
                (self.s.root / "source").write_text(body)
                self.s.sh('stl_sub_norm source "$ST_SUB" && '
                          'stl_sub_nodes "$ST_SUB" "$ST_SUB_NODES" "$ST_SUB_NODES.meta"')
                self.assertEqual([n["type"] for n in self.s.status()["nodes"]], transports)
                if self.s.env["STEER_TEST_VERSION"] != "2.8.3":
                    self.s.save("on:Sample-xhttp")
                    self.assertEqual([n["type"] for n in self.chosen() if n.get("fm_override") == "on"], ["xhttp"])
                    self.s.save("auto:Sample-xhttp")

    def test_loopback_clienthello(self):
        # Read TLS record lengths locally. The listener never accepts credentials.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            sock.settimeout(4)
            self.make([("Example", False), ("Control", True)], sock.getsockname()[1])
            if self.s.env["STEER_TEST_VERSION"] == "2.8.3":
                cases = [(0, None, False), (1, None, True)]
            else:
                cases = [(0, "on:Example", True), (1, "off:Control", False),
                         (0, "auto:Example", False), (1, "auto:Control", True)]
            for index, value, fragmented in cases:
                if value:
                    self.s.save(value)
                headers = []

                def capture():
                    try:
                        conn, _ = sock.accept()
                        with conn:
                            conn.settimeout(4)
                            headers.append(conn.recv(5, socket.MSG_WAITALL))
                    except OSError:
                        pass

                thread = threading.Thread(target=capture)
                thread.start()
                result = self.s.sh('steer_sub_probe "$1"', str(index))
                thread.join(6)
                self.assertTrue(headers, result)
                self.assertEqual(headers[0][0], 22)
                length = int.from_bytes(headers[0][3:5], "big")
                if fragmented:
                    self.assertTrue(10 <= length <= 20, (value, length))
                else:
                    self.assertGreater(length, 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
