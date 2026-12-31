"""Run with python tests/test_steer_fm_ui.py after installing Playwright and Chromium."""
from pathlib import Path
import re
import unittest

from playwright.sync_api import sync_playwright


class Editor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (Path(__file__).resolve().parents[1] / "ZapretManager_LuCI.sh").read_text(encoding="utf-8")
        view = source.split("/view/zapret-manager/steer.js' << 'ZM_INSTALLER_EOF'\n")[1].split("\nZM_INSTALLER_EOF")[0]
        app = source.split("'/www/zm/app.js' << 'ZM_INSTALLER_EOF'\n")[1].split("\nZM_INSTALLER_EOF")[0]
        dom = app[app.index("function isNode("):app.index("function tr(s)")]
        editor = view[view.index("function fmEditor("):view.index("var PROTO_NAMES", view.index("function fmEditor("))]
        render = re.search(r"if \(!hideMode && !linksOpen\) \{\s+var fmBox.*?\n\t\t\t}", view, re.S)[0]
        actions = "\n".join(line for line in view.splitlines() if line.startswith(("var E =", "var SEC_BOUND =")) or "function stA(" in line)
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        browser = pw.chromium.launch()
        cls.addClassCleanup(browser.close)
        cls.page = browser.new_page(offline=True)
        cls.page.set_default_timeout(2500)
        cls.page.evaluate("v => { new Function(v); }", view)
        cls.page.add_script_tag(content=dom + "\nwindow.E = E;")
        cls.page.add_script_tag(content=r"""
window.mount = function(list, section, busy) {
    var secCur = section, subData = {list: list}, hideMode = false, linksOpen = false, probing = false;
    var subCard = document.body;
    subCard.replaceChildren();
    window.calls = [];
    function isMain() { return secCur === 'main'; }
    function qcall(fn) { return fn(); }
    var zm = {steerAction: function(key, arg) { calls.push([key, arg]); }};
    function subAct(action, arg) { return stA(action, arg); }
""" + actions + "\n" + editor + "\n" + render + "\n};")

        # Reuse the production mode switch and its visibility guard. Stub only
        # the environment, interface discovery, and the asynchronous RPC result.
        def part(start, end):
            i = view.index(start)
            return view[i:view.index(end, i)]

        switch = part("function renderConn()", "\n\t\t\t\tif (to0 && to0.iface)") + "\n}}\n"
        visibility = part("function subShow()", "subCard.appendChild(E('h3'")
        state = part("function mainCur()", "function warpView()")
        cls.page.add_script_tag(content=r"""
window.connection = function(busy) {
""" + actions + r"""
    var data = {installed:true, has_sub:true, ext:true, exit:'vpn', warp_on:true,
        masque:{on:true}, main_tun:{kind:'wg'}};
    var subData = {list:{fm:{fm_on:['Example']},
        nodes:[{fm_name:'Example', security:'tls', proto:'vless'}]}};
    var secCur='main', ifChoose=false, connPick=null, hideMode=false, linksOpen=false, probing=false;
    var connCard=E('div'), subCard=E('div'), ifSel=null;
    document.body.replaceChildren(connCard, subCard);
    window.calls=[];
    function isMain(){return true;}
    function hasSecs(){return false;}
    function secObj(){return null;}
    function tunLoad(){}
    function warpName(){return 'WARP';}
    function tunOf(){return null;}
    function ifPicker(card,cur,fn){card.appendChild(E('button',{click:()=>fn('tunDemo')},'Use demo'));}
    function act(action, arg){
        calls.push([action,arg]);
        data.exit=data.exit_want=arg.split(':')[0];
        ifChoose=false; connPick=null; renderAll();
    }
    function renderAll(){renderConn(); renderSub();}
""" + editor + state + switch + visibility + render + "\n}\nrenderAll();\n};")

    def test_connections_with_saved_fm(self):
        for keyboard in (False, True):
            with self.subTest(keyboard=keyboard):
                self.page.evaluate("connection(false)")
                self.assertEqual(self.page.get_by_role("radio").all_text_contents(),
                                 ["VPN", "WARP", "Туннель", "MASQUE"])
                for label in ("WARP", "VPN", "Туннель", "VPN", "MASQUE", "VPN"):
                    item = self.page.get_by_role("radio", name=label, exact=True)
                    if keyboard:
                        item.press("Enter")
                    else:
                        item.click()
                    if label == "Туннель":
                        self.page.get_by_role("button", name="Use demo").click()
                    self.assertEqual(self.page.locator("[aria-checked=true]").inner_text(), label)
                    self.assertEqual(self.page.locator("summary").filter(has_text="Фрагментация TLS").is_visible(), label == "VPN")
                    if label == "VPN":
                        self.page.locator("summary").filter(has_text="Фрагментация TLS").click()
                        self.assertEqual(self.page.get_by_label("Режим fm").input_value(), "on")
                expected = ["warp", "vpn", "iface:tunDemo", "vpn", "masque", "vpn"]
                self.assertEqual(self.page.evaluate("calls"), [["sub_exit", v] for v in expected])

    def test_connections_busy(self):
        self.page.evaluate("connection(true)")
        self.page.get_by_role("radio", name="WARP").click()
        self.page.get_by_role("radio", name="MASQUE").press("Enter")
        self.assertEqual(self.page.evaluate("calls"), [])
        self.assertEqual(self.page.locator("[aria-checked=true]").inner_text(), "VPN")
        self.page.locator("summary").filter(has_text="Фрагментация TLS").click()
        self.assertTrue(self.page.get_by_label("Режим fm").is_disabled())

    def mount(self, rules=None, locked=False, section="main", support=True):
        self.payload = {
            "nodes": [
                {"fm_name": "A", "security": "tls", "fm_default": False},
                {"fm_name": "B", "security": "reality", "fm_default": True},
                {"fm_name": "D", "security": "tls"},
                {"fm_name": "D", "security": "tls"},
                {"name": "UDP", "proto": "hysteria2"},
                {"fm_name": "Plain", "security": "none"},
                {"fm_name": '<b>"Ω" & 😀</b>', "security": "tls"},
            ]
        }
        if support:
            self.payload["fm"] = rules or {}
        self.page.evaluate("args => mount(...args)", [self.payload, section, locked])
        if support:
            self.page.locator("summary").filter(has_text="Фрагментация TLS").click()
            self.node = self.page.get_by_label("Узел VLESS")
            self.mode = self.page.get_by_label("Режим fm")
            self.apply = self.page.get_by_role("button", name="Применить fm")

    def test_on_off_and_section(self):
        for i, mode, name, section in [(0, "on", "A", "main"), (1, "off", "B", "s2")]:
            self.mount(section=section)
            self.node.select_option(index=i)
            self.assertTrue(self.apply.is_disabled())
            self.mode.select_option(mode)
            self.apply.click()
            prefix = "" if section == "main" else "~s2~"
            self.assertEqual(self.page.evaluate("calls"), [["sub_fm", prefix + mode + ":" + name]])

    def test_reset_and_stale(self):
        self.mount({"fm_off": ["B"], "fm_on": ["Removed"]})
        self.node.select_option(index=1)
        self.assertEqual(self.mode.input_value(), "off")
        self.node.select_option(index=5)
        self.assertEqual(self.mode.input_value(), "on")
        self.assertTrue(self.mode.locator("option[value=off]").is_disabled())
        self.mode.select_option("auto")
        self.apply.click()
        self.assertEqual(self.page.evaluate("calls"), [["sub_fm", "auto:Removed"]])

    def test_legacy_and_busy(self):
        self.mount(support=False)
        self.assertEqual(self.page.locator("details").count(), 0)
        self.mount(locked=True)
        self.assertTrue(self.mode.is_disabled())
        self.assertTrue(self.apply.is_disabled())

    def test_duplicates_and_non_tls(self):
        self.mount()
        self.assertEqual(self.node.locator("option").count(), 5)
        for i in [2, 3]:
            self.node.select_option(index=i)
            self.assertTrue(self.mode.is_disabled())
            self.assertTrue(self.apply.is_disabled())

    def test_escaped_name_and_mobile(self):
        self.page.set_viewport_size({"width": 360, "height": 640})
        self.mount()
        self.node.select_option(index=4)
        self.assertEqual(self.node.locator("b").count(), 0)
        self.mode.select_option("on")
        self.apply.click()
        self.assertEqual(self.page.evaluate("calls"), [["sub_fm", 'on:<b>"Ω" & 😀</b>']])
        self.assertTrue(self.page.evaluate("document.body.scrollWidth <= innerWidth"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
