"""Story από reel πάνω από 60″ (αίτημα Πέτρου 18/12/2026: «όταν ανεβαίνει reel ανεβαίνει και σαν story το βίντεο»).

Το Instagram (και το Facebook) δέχεται μέσω API stories βίντεο έως 60″. Τα reels έως 60″ μπαίνουν σε story
αυτούσια από το Apps Script (15′ μετά). Για τα μεγαλύτερα (συνήθως του SMM) αυτό το εργαλείο φτιάχνει:
τα πρώτα CUT_S δευτερόλεπτα του reel + στα τελευταία 5″ μια κάρτα «Δες ολόκληρο το βίντεο στο προφίλ μας»
στο στυλ του brand (πάνω μέρος, μακριά από τους υπότιτλους), με fade στον ήχο.

Χρήση:  python3 reel_story.py <reel.mp4> <NDT|AMAZE> <out.mp4>
Το make_queue.py βάζει <ημ/νία>_reelstory.mp4 ως STORY '<BRAND>-<ημ/νία>-reelstory', 15′ μετά το reel.
"""
import os, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import FONTS  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CUT_S = 56.0      # κάτω από 60″ με περιθώριο
CARD_S = 5.0      # η κάρτα στα τελευταία 5″

CARD = {
    'NDT': """<div style="margin:0 auto;width:920px;background:rgba(13,13,15,.92);border-left:12px solid #FF6A00;
        padding:34px 44px;font-family:FSXC;color:#fff">
        <div style="font-weight:700;font-size:32px;letter-spacing:5px;color:#FF6A00">ΣΥΝΕΧΕΙΑ ΣΤΟ REEL</div>
        <div style="font-weight:800;font-size:76px;line-height:.98;margin-top:10px">ΔΕΣ ΟΛΟΚΛΗΡΟ ΤΟ ΒΙΝΤΕΟ<br>ΣΤΟ ΠΡΟΦΙΛ ΜΑΣ</div>
        <div style="font-family:FS;font-weight:500;font-size:34px;margin-top:16px;color:#D9D9DE">@newdjsteam</div></div>""",
    'AMAZE': """<div style="margin:0 auto;width:900px;background:rgba(33,43,73,.94);outline:2px solid #C8A97E;
        outline-offset:-18px;padding:46px 56px;text-align:center;color:#F7F3EC">
        <div style="font-family:EBG;font-weight:500;font-size:64px;line-height:1.08">Δείτε ολόκληρο το βίντεο<br>στο προφίλ μας</div>
        <div style="font-family:MR;font-weight:600;font-size:30px;letter-spacing:2px;margin-top:18px;color:#C8A97E">
        WATCH THE FULL VIDEO ON OUR PROFILE<br>@amaze.djs</div></div>""",
}


def card_png(brand, path):
    doc = f"""<html><head><style>{FONTS}*{{margin:0;padding:0;box-sizing:border-box}}
      body{{width:1080px;height:1920px;background:transparent}}</style></head>
      <body><div style="position:absolute;top:250px;left:0;right:0">{CARD[brand]}</div></body></html>"""
    hp = Path(path).with_suffix('.html')
    hp.write_text(doc, encoding='utf-8')
    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:
            b = p.chromium.launch(executable_path='/usr/bin/google-chrome')
        pg = b.new_page(viewport={'width': 1080, 'height': 1920})
        pg.goto(f'file://{hp.resolve()}')
        pg.evaluate('document.fonts.ready')
        pg.wait_for_timeout(150)
        pg.screenshot(path=path, omit_background=True)
        b.close()
    hp.unlink()


def main():
    src, brand, out = sys.argv[1], sys.argv[2].upper(), sys.argv[3]
    dur = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                         '-of', 'csv=p=0', src]).decode().strip())
    cut = min(CUT_S, dur)
    t0 = max(0.0, cut - CARD_S)
    with tempfile.TemporaryDirectory() as td:
        png = f'{td}/card.png'
        card_png(brand, png)
        fc = (f"[1:v]format=rgba,fade=t=in:st={t0}:d=0.4:alpha=1[c];"
              f"[0:v][c]overlay=0:0:enable='gte(t,{t0})',format=yuv420p[v];"
              f"[0:a]afade=t=out:st={cut - 1.2}:d=1.2[a]")
        subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-t', str(cut), '-i', src,
                        '-loop', '1', '-t', str(cut), '-i', png, '-filter_complex', fc, '-map', '[v]', '-map', '[a]',
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-c:a', 'aac', '-b:a', '128k',
                        '-movflags', '+faststart', '-t', str(cut), out], check=True)
    print(f'{out}: {cut:.1f}″, {os.path.getsize(out) / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
