"""Reproducible UI snapshots. First run --record DIR, then --compare DIR.
Use the same Chromium build and installed fonts for both runs.
"""
import argparse
import re
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from steer_fixture import page_html, ROOT


def themes():
    src = (ROOT / 'ZapretManager_LuCI.sh').read_text('utf-8')
    block = src.split("/www/zm/app.js' << 'ZM_INSTALLER_EOF'")[1].split('var THEMES = [')[1].split('];')[0]
    return {key: 'dark: true' in spec for key, spec in re.findall(r"id: '(\w+)'(.*)", block)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--record', type=Path)
    mode.add_argument('--compare', type=Path)
    args = parser.parse_args()
    base = args.record or args.compare
    if args.record:
        base.mkdir(parents=True, exist_ok=True)
    differences, errors = [], []
    shots = layouts = 0
    variants = themes()
    assert len(variants) >= 16
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        file = Path(d, 'test.html')
        file.write_text(page_html(), 'utf-8')
        b = pw.chromium.launch()
        p = b.new_page(viewport={'width':1366,'height':900},reduced_motion='reduce')
        p.on('pageerror',lambda e: errors.append(str(e)))
        p.on('request',lambda r: errors.append('network') if r.url.startswith('http') else None)
        p.goto(file.as_uri())
        expect(p.locator('main')).to_have_attribute('data-called-sub_status','true')
        for width in (360,1366):
            p.set_viewport_size({'width':width,'height':840 if width==360 else 900})
            for tab in ('services','servers','devices','route','exclusions','settings'):
                p.locator('[data-quick="tab-'+tab+'"]').click()
                if tab=='devices':
                    expect(p.locator('[data-quick=device-1]')).to_be_visible()
                p.mouse.move(0,0)
                p.evaluate('document.activeElement.blur();window.scrollTo(0,0)')
                for name, dark in variants.items():
                    p.evaluate("""([name,dark])=>{
                        const el=document.documentElement;
                        el.dataset.theme=name==='custom'?'micro':name;
                        el.classList.toggle('zm-theme-custom',name==='custom');
                        el.classList.toggle('zm-theme-dark',dark);
                    }""",[name,dark])
                    layout=p.evaluate("""() => {
                        const w=document.documentElement.clientWidth;
                        const boxes=Array.from(document.querySelectorAll('.sv-nav button,.sv-tile,.sv-node,.sv-panel,.sv-toolbar,.sv-filters button,.sv-overview,.sv-top'));
                        return document.documentElement.scrollWidth <= w+1 &&
                            boxes.every(el=>{ const r=el.getBoundingClientRect();
                                return r.left>=-1 && r.right<=w+1 && el.scrollWidth<=el.clientWidth+2; });
                    }""")
                    assert layout,(name,tab,width)
                    layouts+=1
                    if name not in ('light','dark'):
                        continue
                    target=base/f'{width}-{tab}-{name}.png'
                    capture=p.screenshot(animations='disabled',caret='hide')
                    if args.record:
                        with target.open('xb') as f:
                            f.write(capture)
                    elif target.read_bytes()!=capture:
                        target.with_suffix('.actual.png').write_bytes(capture)
                        differences.append(target.name)
                    shots+=1
        print('Chromium', b.version, len(variants),'themes',layouts,'layouts',shots,'snapshots')
        b.close()
    assert not errors, errors[:2]
    assert not differences,differences


if __name__ == '__main__':
    main()
