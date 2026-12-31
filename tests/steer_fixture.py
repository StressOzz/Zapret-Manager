"""Offline test page assembled from the installer. No device or network required."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def page_html():
    src = (ROOT / 'ZapretManager_LuCI.sh').read_text('utf-8')

    def resource(name):
        marker = name + "' << 'ZM_INSTALLER_EOF'\n"
        assert src.count(marker) == 1, name
        return src.split(marker, 1)[1].split('\nZM_INSTALLER_EOF', 1)[0]

    app = resource('/www/zm/app.js')
    dom = app[app.index('function isNode('):app.index('function tr(s)')]
    css = resource('/www/zm/app.css') + '\n' + resource('/view/zapret-manager/style.css')
    common = resource('/resources/zapret-manager/common.js')
    steer = resource('/view/zapret-manager/steer.js')
    fixture = Path(__file__).with_name('steer_fixture.js').read_text('utf-8')
    js = dom + """
window.E = E;
var L = {url: () => '#', resource: () => '#'};
const extend = {extend: value => value};
const zm = (function(baseclass, rpc, ui) {
""" + common + """
})(extend, {declare: () => async () => ({})}, {addNotification: () => {}});
const viewSteer = (function(view, zm) {
""" + steer + """
})(extend, zm);
""" + fixture
    return """<!doctype html>
<html lang="ru" data-theme="dark" class="zm-theme-dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; form-action 'none'; base-uri 'none'">
<title>Steer · Локальная проверка</title>
<style id="zm-css">""" + css + """
body.zmw-body {display:block}
main#zmw-view {margin:0 auto}
#demo {font:12px system-ui; padding:3px 6px; text-align:center; background:#20293d; color:#edf3ff;display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:0 9px}
#demo button {min-height:32px}
main#zmw-view {max-width:1280px}
html[data-theme=light] body {background:#f4f6fb}

#demo button {font:inherit; border:0; color:inherit; background:none; text-decoration:underline; cursor:pointer}
</style></head>
<body class="zmw-body zmw-ready"><div class="zmw-shell"><div class="zmw-main">
<div id="demo"><b>Тестовые данные</b><button onclick="location.search='?start'">С нуля</button><button onclick="location.search='?offline'">Сбой VPN</button>
<button id="theme">Тема</button><button onclick="location.search='?reset'">Сброс</button></div>
<main id="zmw-view" class="zmw-view"></main><footer class="zmw-foot"></footer>
</div></div>
<script>""" + js.replace('</script', r'<\/script') + '</script></body></html>'


if __name__ == '__main__':
    Path(sys.argv[1]).write_text(page_html(), encoding='utf-8')
