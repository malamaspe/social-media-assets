"""Screenshots του «Οδηγού κοστολόγησης γάμου» (Amaze DJs) για την καμπάνια Ιανουαρίου.
python3 capture.py <index.html> <fonts dir> <out dir>
Τα στιγμιότυπα βγαίνουν σε πλάτος κινητού 390px × 3 (1170px), φωτεινό θέμα, με το παράδειγμα (demo) του εργαλείου."""
import re, sys, pathlib
from playwright.sync_api import sync_playwright

src, fonts, out = map(pathlib.Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)
html = src.read_text(encoding="utf-8")

face = []
for sub, rng in (("greek", "U+0370-03FF"), ("latin", "U+0000-00FF,U+2000-206F,U+20AC")):
    for w in (400, 600, 700, 800):
        f = fonts / f"manrope-{sub}-{w}-normal.woff2"
        face.append(f"@font-face{{font-family:Manrope;font-weight:{w};font-display:block;src:url('{f.as_uri()}') format('woff2');unicode-range:{rng}}}")
html = re.sub(r'<link[^>]+fonts\.(googleapis|gstatic)\.com[^>]*>', '', html)
# Χωρίς ποσά DJ στις εικόνες της Amaze (κανόνας: όχι τιμές DJ / επινοημένες τιμές)
html = html.replace(",dj:{k:3,q:[['Α','900','4,9','85','5'],['Β','650','4,5','18','3']]}", "", 1)
html = html.replace("στο catering, στον φωτογράφο και στον DJ", "στο catering και στον φωτογράφο", 1)
html = html.replace("catering, photographer and DJ", "catering and photographer", 1)
html = html.replace("</head>", "<style>" + "".join(face) + "</style></head>", 1)


def variant(name, opsurl=""):
    p = out / f"_{name}.html"
    h = html.replace("window.WBG={opsUrl:''", "window.WBG={opsUrl:'" + opsurl + "'", 1)
    p.write_text(h, encoding="utf-8")
    return p.as_uri()


plain = variant("plain")
gated = variant("gated", "https://example.invalid/exec")

with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    for lang in ("el", "en"):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                            color_scheme="light", locale="el-GR" if lang == "el" else "en-GB")
        pg = ctx.new_page()
        pg.goto(plain + f"?lang={lang}")
        pg.evaluate("document.fonts.ready")
        pg.add_style_tag(content=".toast{display:none!important}")
        pg.wait_for_timeout(400)
        # 0: κενό εργαλείο, επάνω μέρος
        pg.screenshot(path=str(out / f"{lang}_0_start.png"))
        # παράδειγμα: χώρος, catering, φωτογράφος, DJ
        pg.click("[data-demo='1']")
        pg.fill("#s-names", "Μαρία & Νίκος" if lang == "el" else "Maria & Nick")
        pg.fill("#s-date", "2027-09-18")
        pg.fill("#s-area", "Χαλκιδική" if lang == "el" else "Halkidiki")
        pg.wait_for_timeout(500)
        pg.evaluate("window.scrollTo(0,0)")
        pg.wait_for_timeout(300)
        # 1: σύνολο έναντι προϋπολογισμού
        pg.screenshot(path=str(out / f"{lang}_1_total.png"))
        # 2: σύγκριση τριών προσφορών (χώρος δεξίωσης ανοιχτός από το demo)
        pg.locator("#qg-xoros").scroll_into_view_if_needed()
        pg.evaluate("document.querySelector('#i-xoros').scrollIntoView({block:'start'});window.scrollBy(0,-64)")
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(out / f"{lang}_2_compare.png"))
        # 2b: τιμές, βαθμός και «Πρόταση»
        pg.evaluate("[...document.querySelectorAll('#qg-xoros .ql')][2].scrollIntoView({block:'start'});window.scrollBy(0,-60)")
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(out / f"{lang}_2b_suggestion.png"))
        # 3: DJ με τις ερωτήσεις
        pg.click("[data-act='cat'][data-id='mousiki']")
        pg.wait_for_timeout(200)
        pg.click("[data-act='item'][data-id='dj']")
        pg.wait_for_timeout(300)
        pg.evaluate("document.querySelector('#i-dj').scrollIntoView({block:'start'});window.scrollBy(0,-64)")
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(out / f"{lang}_3_dj_tips.png"))
        # 4: ολόκληρη η σελίδα (για κύλιση σε reel)
        pg.evaluate("window.scrollTo(0,0)")
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(out / f"{lang}_4_fullpage.png"), full_page=True)
        ctx.close()

        # 5: πύλη «ο οδηγός είναι προσωπικός» (χωρίς ?lead=)
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, color_scheme="light")
        pg = ctx.new_page()
        pg.goto(gated + f"?lang={lang}")
        pg.evaluate("document.fonts.ready")
        pg.add_style_tag(content=".toast{display:none!important}")
        if lang == "en":  # η πύλη δεν μεταφράζει τον τίτλο της σελίδας· δύο αλλαγές γλώσσας τον φέρνουν στα αγγλικά
            pg.click("#lang"); pg.wait_for_timeout(200); pg.click("#lang")
        pg.wait_for_timeout(600)
        pg.screenshot(path=str(out / f"{lang}_5_gate.png"))
        ctx.close()
    b.close()
for p in out.glob("_*.html"):
    p.unlink()
print("ok", sorted(x.name for x in out.glob("*.png")))
