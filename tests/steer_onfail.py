"""Run from the repository root with Python 3 and a POSIX shell."""
import json
import subprocess
import tempfile
from pathlib import Path

source = Path("ZapretManager_LuCI.sh").read_text(encoding="utf-8")


def function(name):
    start = source.index("\n" + name + "() {") + 1
    end = source.index("\n", start)
    if not source[start:end].endswith("}"):
        end = source.index("\n}", end) + 2
    return source[start:end]


# Only load the generator and its helpers. Never run the installer.
script = "\n".join(map(function, """
    esc _st_onfail_save _stl_js _stl_ident _stl_label _stl_dns_need
    _stl_client _stl_untaken _stl_fo_take _stl_fo_apply _stl_rule _stl_rule_add _stl_spec
""".split())) + r'''
ST_DIR=. STL_TMP=. STL_DUP_SAID=1 ST_DIRECT_OUT=direct ST_EXCL_LIST=exclude
_st_onfail() { cat onfail 2>/dev/null || echo direct; }
_st_realip() { echo on; }
_st_cttl() { echo 0; }
_st_dnsmode() { echo tun; }
_stl_tq() { :; }
_st_onfail_save drop:ai_all || exit 1
_st_onfail_save drop:ai_all || exit 1
_stl_spec multi || exit 1
_stl_spec single || exit 1
_stl_spec shared || exit 1
_stl_spec scoped || exit 1
ZM_STL_NOFO=1 _stl_spec multi || exit 1
_st_onfail_save drop || exit 1
_stl_spec multi || exit 1
_st_onfail_save direct || exit 1
_st_onfail_save inherit:ai_all || exit 1
_stl_spec multi || exit 1
'''
services = """svc geoblock Geo
dom geo.lst
svc ai_all AI
dom ai.lst
svc video Video
dom video.lst
"""
single = "main iface\nmif wg0\nsec main\n" + services
multi = single + "so s2 iface wg1\nsec s2\n" + services
shared = single.replace("ai.lst", "geo.lst")
scoped = single + "sdev main only 192.0.2.1\nsdev main only 02:00:00:00:00:01\n"
with tempfile.TemporaryDirectory() as tmp:
    for name, manifest in (("single", single), ("multi", multi), ("shared", shared), ("scoped", scoped)):
        Path(tmp, name).write_bytes(manifest.replace(" ", "\t").encode())
    run = subprocess.run(["sh"], input=script.encode(), cwd=tmp, stdout=subprocess.PIPE, check=True)
    mixed, one, same_file, restricted, retry, global_drop, reset = map(json.loads, run.stdout.splitlines())


def output(spec, service):
    rule = next(r for r in spec["rules"] if r["to"] == service)
    dns = spec["dns"]["upstreams"][rule["dns"] + "_cf"]
    assert dns["out"] == rule["out"]
    return spec["outputs"][rule["out"]]


# In both lists chatgpt.com must match AI first, even if Geo was selected first.
assert mixed["rules"][0]["to"] == "ai_all"
assert output(mixed, "ai_all")["on_fail"] == "drop"
assert output(mixed, "geoblock")["on_fail"] == "direct"
assert output(mixed, "video") is output(mixed, "geoblock")
for service in ("geoblock", "ai_all", "video"):
    assert output(mixed, service)["members"] == ["zm_if", "zm_if2"]
    assert output(global_drop, service)["on_fail"] == "drop"
    assert output(reset, service) is output(reset, "video")
for spec in (one, retry):
    assert output(spec, "ai_all")["members"] == ["zm_if"]
    assert output(spec, "ai_all")["on_fail"] == "drop"
    assert output(spec, "geoblock")["on_fail"] == "direct"
assert reset["rules"][0]["to"] == "geoblock"
assert output(reset, "ai_all")["on_fail"] == "direct"

assert output(same_file, "geoblock")["on_fail"] == "direct"
assert output(same_file, "ai_all")["on_fail"] == "drop"
scoped_rules = [r for r in restricted["rules"] if r["to"] == "ai_all"]
assert len(scoped_rules) == 2
assert all(restricted["outputs"][r["out"]]["on_fail"] == "drop" for r in scoped_rules)
assert scoped_rules[0]["dns"] == scoped_rules[1]["dns"]
