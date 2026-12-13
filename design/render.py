"""Draw the monthly Home scenes and the app icons (needs Chrome and Pillow; not used by the app itself).

    python design/render.py
"""
import json
import pathlib
import subprocess
import tempfile

from PIL import Image

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
HERE = pathlib.Path(__file__).parent
STATIC = HERE.parent / "static"
JS = (HERE / "scene.js").read_text(encoding="utf-8")


def shot(body, w, h, scale=1.0, clear=False, wait=False):
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "p.html").write_text(f"<!doctype html><meta charset=utf-8><body style='margin:0'><script>{JS}\n"
                                f"document.body.innerHTML={body}</script>", encoding="utf-8")
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={tmp / 'c'}",
           f"--window-size={w},{h}", f"--force-device-scale-factor={scale}", f"--screenshot={tmp / 'o.png'}"]
    if wait:  # for a web font to load
        cmd.append("--virtual-time-budget=8000")
    if clear:
        cmd.append("--default-background-color=00000000")
    subprocess.run(cmd + [(tmp / "p.html").as_uri()], check=True, capture_output=True)
    return Image.open(tmp / "o.png")


def months():
    out = STATIC / "img" / "months"
    for m in range(1, 13):
        for night in (0, 1):
            tag = f"{m:02d}-{'night' if night else 'day'}"
            shot(f"scene({m},2560,530,470,1280,{night})", 2560, 530, 1.5).convert("RGB").save(
                out / f"{tag}.webp", quality=82, method=6)
            shot(f"scene({m},860,620,560,390,{night})", 860, 620, 2).convert("RGB").save(
                out / f"{tag}-phone.webp", quality=82, method=6)


def emails():
    """Email header per month: JPEG (Outlook can't show webp) with the name in it, as emails can't rely on our font."""
    out = STATIC / "img" / "email"
    out.mkdir(exist_ok=True)
    font = "https://fonts.googleapis.com/css2?family=Londrina+Solid:wght@900&display=block"
    for m in range(1, 13):
        body = (f"`<link rel=stylesheet href='{font}'><div style='position:relative;width:640px;height:272px;overflow:hidden'>"
                f"<div style='position:absolute;left:-70px;top:-348px'>${{scene({m},860,620,560,390,0)}}</div>"
                f"<div style='position:absolute;left:28px;top:20px;font:900 46px/1 Londrina Solid;letter-spacing:.02em;"
                f"color:#1D2A2C'>MoneyNut</div></div>`")
        shot(body, 640, 272, 2, wait=True).convert("RGB").resize((1200, 510), Image.LANCZOS).save(
            out / f"{m:02d}.jpg", quality=80, optimize=True, progressive=True)


def css():
    """static/css/months.css: sky colour and pictures for each month, day and night."""
    skies = shot_text("JSON.stringify([1,2,3,4,5,6,7,8,9,10,11,12].map(m=>[palette(m,0).sky,palette(m,1).sky]))")
    lines = ["/* Written by design/render.py. Do not edit. */"]
    for m, pair in enumerate(json.loads(skies), 1):
        for night, sky in enumerate(pair):
            tag = f"{m:02d}-{'night' if night else 'day'}"
            sel = f':root[data-month="{m}"]' + ('[data-theme="dark"]' if night else "")
            lines.append(f'{sel} {{ --pp-sky: {sky}; --pp-art: url("../img/months/{tag}.webp"); '
                         f'--pp-art-phone: url("../img/months/{tag}-phone.webp"); }}')
    (STATIC / "css" / "months.css").write_text("\n".join(lines) + "\n", encoding="utf-8")


def icons():
    sq = "squirrel(['#C9551F','#E98A45','#F4D3A6'])"
    (STATIC / "img" / "squirrel.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 4 104 96">' + shot_text(sq) + "</svg>", encoding="utf-8")

    def icon(pad, radius):
        k = (512 - 2 * pad) / 104
        return shot(f"`<svg width=512 height=512><defs>${{shadow(0)}}</defs><rect width=512 height=512 rx={radius} fill='#8DB4C9'/>"
                    f"<path d='M0 400Q130 378 256 392T512 384V512H0Z' fill='#F6F5F0'/>"
                    f"<g transform='translate({pad} {pad - 4}) scale({k})'>${{{sq}}}</g></svg>`", 512, 512, 1, True)
    big = icon(70, 104)
    big.save(STATIC / "icons" / "icon-512.png", optimize=True)
    big.resize((192, 192), Image.LANCZOS).save(STATIC / "icons" / "icon-192.png", optimize=True)
    icon(120, 0).convert("RGB").save(STATIC / "icons" / "icon-maskable-512.png", optimize=True)
    big.save(STATIC / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])


def shot_text(expr):
    """The SVG text itself, via Chrome's --dump-dom."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "p.html").write_text(f"<!doctype html><meta charset=utf-8><pre id=o></pre><script>{JS}\no.textContent={expr}</script>",
                                encoding="utf-8")
    dom = subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp / 'c'}", "--dump-dom",
                          (tmp / "p.html").as_uri()], check=True, capture_output=True, text=True, encoding="utf-8").stdout
    import html
    return html.unescape(dom.split('<pre id="o">')[1].split("</pre>")[0])


if __name__ == "__main__":
    css()
    icons()
    months()
    emails()
