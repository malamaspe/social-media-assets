"""Reels Τρίτη 29/12/2026: NDT «Στιγμές από τα events μας» και Amaze «Στιγμές από την πίστα».
Τρέχει από το studio/:  python3 examples/reel_2026_12b.py <φάκελος με τα clips> [ndt|amaze|both]
Μουσική ΜΟΝΟ από το music_library.json (κατέβασμα από το url του σε cache εκτός repo), κοψίματα στα beats,
-14 LUFS, 1080x1920 H.264/AAC. Η Amaze κλείνει με το outro 2 (το 8/12 είχε το outro 1: εναλλάξ)."""
import json, os, sys, subprocess, warnings
from pathlib import Path
import numpy as np, librosa
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from playwright.sync_api import sync_playwright
from engine import FONTS, NDT_CSS, AM_CSS, img, e
import story_video

warnings.filterwarnings('ignore')
HERE = Path(__file__).resolve().parent.parent
W, H, FPS = 1080, 1920, 30
A = HERE / 'assets'
V = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('clips')
TMP = HERE / 'out' / 'reel_tmp_dec2'; TMP.mkdir(parents=True, exist_ok=True)
OUTD = HERE / 'out' / 'dec2'
SHADOW = "text-shadow:0 4px 24px rgba(0,0,0,.55)"
ENC = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', str(FPS)]
LIB = {t['id']: t for t in json.load(open(HERE / 'music_library.json'))['tracks']}

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stderr[-2000:])

def page(css, inner, transparent=True):
    css = css % dict(w=W, h=H, pos='center')
    if transparent: css += 'body{background:transparent!important}'
    return f"<!doctype html><html lang='el'><head><meta charset='utf-8'><style>{FONTS}{css}</style></head><body>{inner}</body></html>"

def render(docs):
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': W, 'height': H})
        for name, doc, transparent in docs:
            hp = TMP / (name + '.html'); hp.write_text(doc, encoding='utf-8')
            pg.goto(f'file://{hp}'); pg.evaluate('document.fonts.ready'); pg.wait_for_timeout(200)
            pg.screenshot(path=str(TMP / name), omit_background=transparent, type='png' if name.endswith('.png') else 'jpeg',
                          **({} if name.endswith('.png') else {'quality': 93}))
        b.close()

def photo_seg(name, photo, dur, ov=None, focus_x=0.5, focus_y=0.5):
    n = int(dur * FPS)
    base = (f"[0]scale={2*W}:{2*H}:force_original_aspect_ratio=increase,crop={2*W}:{2*H}:(iw-{2*W})*{focus_x}:(ih-{2*H})*{focus_y},"
            f"zoompan=z='1+0.07*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS},setsar=1,eq=saturation=1.05")
    if ov:
        fc = base + "[v];[1]format=rgba,fade=in:st=0.1:d=0.35:alpha=1[o];[v][o]overlay=0:0:shortest=1"
        ins = ['-loop', '1', '-i', str(A / photo), '-loop', '1', '-i', str(TMP / ov)]
    else:
        fc, ins = base, ['-loop', '1', '-i', str(A / photo)]
    run(['ffmpeg', '-y', '-v', 'error', *ins, '-filter_complex', fc, '-t', f'{dur:.3f}', *ENC, '-an', str(TMP / name)])

def video_seg(name, src, start, dur, ov=None):
    base = f"[0]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},eq=saturation=1.08:contrast=1.04"
    ins = ['-ss', str(start), '-t', f'{dur:.3f}', '-i', str(V / src)]
    if ov:
        fc = base + "[v];[1]format=rgba,fade=in:st=0.1:d=0.35:alpha=1[o];[v][o]overlay=0:0:shortest=1"
        ins += ['-loop', '1', '-t', f'{dur:.3f}', '-i', str(TMP / ov)]
    else:
        fc = base
    run(['ffmpeg', '-y', '-v', 'error', *ins, '-filter_complex', fc, '-t', f'{dur:.3f}', *ENC, '-an', str(TMP / name)])

def still_seg(name, image, dur):
    run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', str(TMP / image), '-vf', f'scale={W}:{H},setsar=1,fade=in:st=0:d=0.25',
         '-t', f'{dur:.3f}', *ENC, '-an', str(TMP / name)])

def outro_seg(name, src):
    run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), '-vf', f'scale={W}:{H},setsar=1,fps={FPS}', *ENC, '-an', str(TMP / name)])
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(TMP / name)], capture_output=True, text=True).stdout)

def music_start_and_beats(tid, length):
    t, mp3 = story_video.track(tid)
    st = max(0.0, min(float(t['best_start']) - 4, float(t.get('dur', 9999)) - length - 6))
    y, sr = librosa.load(mp3, sr=22050, offset=st, duration=length + 8)
    _, bt = librosa.beat.beat_track(y=y, sr=sr, units='time')
    bt = bt[bt >= 2.0] if (bt >= 2.0).sum() > 8 else bt
    return mp3, st + float(bt[0]), [float(b - bt[0]) for b in bt]

def snap(durs, beats, min_len=1.2):
    out, prev = [], 0.0
    for d in durs:
        target = prev + d
        cands = [b for b in beats if b >= prev + min_len]
        cut = min(cands, key=lambda b: abs(b - target)) if cands else target
        out.append(round(cut - prev, 3)); prev = cut
    return out

def assemble(prefix, segs, mp3, t0, out, fade_out=2.0):
    total = sum(d for _, d in segs)
    lst = TMP / f'{prefix}_list.txt'
    lst.write_text(''.join(f"file '{TMP / n}'\n" for n, _ in segs))
    vid = TMP / f'{prefix}_video.mp4'
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', str(lst), '-c', 'copy', str(vid)])
    run(['ffmpeg', '-y', '-v', 'error', '-i', str(vid), '-ss', f'{t0:.3f}', '-i', str(mp3),
         '-filter_complex', f"[1:a]atrim=0:{total},asetpts=PTS-STARTPTS,apad=whole_dur={total},afade=t=in:st=0:d=0.25,afade=t=out:st={total-fade_out}:d={fade_out},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]",
         '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ac', '2', '-t', f'{total:.3f}',
         '-movflags', '+faststart', str(out)])
    return total

# ---------------- NDT
def n_ov(tag, title):
    return page(NDT_CSS, f"""
    <div style='position:absolute;left:0;right:0;bottom:0;height:820px;background:linear-gradient(180deg,rgba(13,13,15,0),rgba(13,13,15,.75))'></div>
    <img class='logo' src='{img('ndt_logo_dark.png')}' style='top:150px;left:64px;height:130px'>
    <div style='position:absolute;left:72px;right:160px;bottom:470px'>
      <div class='tag' style='font-size:40px;margin-bottom:18px;{SHADOW}'>{e(tag)}</div>
      <div class='h' style='font-size:150px;{SHADOW}'>{e(title)}</div>
      <div class='bar' style='margin-top:34px'></div>
    </div>""")

N_END = page(NDT_CSS, f"""<div style='position:absolute;inset:0;background:#FF6A00'></div>
  <div style='position:absolute;left:72px;right:120px;top:520px;color:#0D0D0F'>
    <div class='h' style='font-size:150px'>Ευχαριστούμε για τη χρονιά!</div>
    <div style='width:90px;height:12px;background:#0D0D0F;margin:50px 0'></div>
    <div style='font-size:62px;font-weight:600'>Ραντεβού στα events του 2027.</div>
    <div style='font-size:50px;font-weight:500;margin-top:24px'>Στείλε μας DM</div>
  </div>
  <img class='logo' src='{img('ndt_logo_black.png')}' style='bottom:400px;left:72px;height:220px'>""", transparent=False)

N_COVER = page(NDT_CSS, f"""<div class='bg' style="background-image:url('{img('ndt_street_stage_night.jpg')}');background-position:center 50%"></div>
  <div style='position:absolute;inset:0;background:linear-gradient(180deg,rgba(13,13,15,.2),rgba(13,13,15,.6) 40%,rgba(13,13,15,.6) 70%,rgba(13,13,15,.2))'></div>
  <img class='logo' src='{img('ndt_logo_dark.png')}' style='top:150px;left:64px;height:150px'>
  <div style='position:absolute;left:72px;right:72px;top:640px'>
    <div class='tag' style='font-size:40px;margin-bottom:22px'>Λίγο πριν κλείσει η χρονιά</div>
    <div class='h' style='font-size:170px;{SHADOW}'>Στιγμές από τα events μας</div>
    <div class='bar' style='margin-top:40px'></div>
  </div>""", transparent=False)

def ndt(tid='ndt_09'):
    render([('n1.png', n_ov('Λίγο πριν κλείσει η χρονιά', 'Στιγμές από τα events μας'), True),
            ('n_end.jpg', N_END, False), ('n_cover.jpg', N_COVER, False)])
    plan = [('ns1.mp4', 2.8), ('ns2.mp4', 2.4), ('ns3.mp4', 2.2), ('ns4.mp4', 2.4), ('ns5.mp4', 2.2),
            ('ns6.mp4', 2.4), ('ns7.mp4', 2.0), ('ns8.mp4', 2.0), ('ns9.mp4', 3.0)]
    mp3, t0, beats = music_start_and_beats(tid, 24)
    d = snap([p[1] for p in plan], beats)
    photo_seg('ns1.mp4', 'ndt_truss_reed.jpg', d[0], 'n1.png', 0.5, 0.4)
    video_seg('ns2.mp4', 'N_89591824.MOV', 1.5, d[1])
    photo_seg('ns3.mp4', 'ndt_street_stage_night.jpg', d[2], None, 0.45, 0.5)
    video_seg('ns4.mp4', 'N_IMG_0611.MOV', 0.6, d[3])
    photo_seg('ns5.mp4', 'ndt_linearray_truss.jpg', d[4], None, 0.5, 0.4)
    video_seg('ns6.mp4', 'N_908F7274-99E4-4453-AF2C-ACE18125FA7B.MOV', 1.0, d[5])
    photo_seg('ns7.mp4', 'ndt_party_lasers.jpg', d[6], None, 0.5, 0.5)
    photo_seg('ns8.mp4', 'ndt_beams_crowd.jpg', d[7], None, 0.5, 0.4)
    still_seg('ns9.mp4', 'n_end.jpg', d[8])
    out = OUTD / 'NDT' / '2026-12-29_reel.mp4'
    total = assemble('n', list(zip([p[0] for p in plan], d)), mp3, t0, out)
    os.replace(TMP / 'n_cover.jpg', OUTD / 'NDT' / '2026-12-29_reel_cover.jpg')
    print('NDT 29/12', round(total, 2), 's', LIB[tid]['title'], d)

# ---------------- AMAZE
def a_ov(gr, en, kicker=None):
    return page(AM_CSS, f"""
    <div style='position:absolute;left:0;right:0;bottom:0;height:900px;background:linear-gradient(180deg,rgba(20,26,46,0),rgba(20,26,46,.8))'></div>
    <img src='{img('amaze_ls_white.png')}' style='position:absolute;left:50%;transform:translateX(-50%);top:200px;height:80px'>
    <div style='position:absolute;left:90px;right:90px;bottom:440px;text-align:center'>
      {f"<div class='k' style='margin-bottom:26px;font-size:30px;{SHADOW}'>{e(kicker)}</div>" if kicker else ''}
      <div class='gr' style='font-size:118px;{SHADOW}'>{e(gr)}</div>
      <div class='en' style='font-size:64px;margin-top:14px;{SHADOW}'>{e(en)}</div>
    </div>""")

A_COVER = page(AM_CSS, f"""<div class='bg' style="background-image:url('{img('amaze_kiss_sparkulars.jpg')}');background-position:center 40%"></div>
  <div class='shade'></div><div class='frame'></div>
  <img src='{img('amaze_ls_white.png')}' style='position:absolute;left:50%;transform:translateX(-50%);top:240px;height:80px'>
  <div style='position:absolute;left:90px;right:90px;bottom:420px;text-align:center'>
    <div class='k' style='margin-bottom:26px;font-size:30px'>Thank you</div>
    <div class='gr' style='font-size:124px'>Στιγμές από την πίστα</div>
    <div class='en' style='font-size:64px;margin-top:16px'>Moments from the dance floor</div>
  </div>""", transparent=False)

OUTRO_2 = HERE / 'logos' / 'amaze_outro2_1080x1920.mp4'

def amaze(tid='amaze_17'):
    render([('a1.png', a_ov('Στιγμές από την πίστα', 'Moments from the dance floor', 'Thank you'), True), ('a_cover.jpg', A_COVER, False)])
    plan = [('as1.mp4', 2.8), ('as2.mp4', 2.8), ('as3.mp4', 2.2), ('as4.mp4', 2.2), ('as5.mp4', 2.2),
            ('as6.mp4', 2.6), ('as7.mp4', 2.2), ('as8.mp4', 2.2)]
    mp3, t0, beats = music_start_and_beats(tid, 26)
    d = snap([p[1] for p in plan], beats)
    photo_seg('as1.mp4', 'amaze_kiss_sparkulars.jpg', d[0], 'a1.png', 0.5, 0.4)
    video_seg('as2.mp4', 'A_IMG_1908.MOV', 0.4, d[1])
    video_seg('as3.mp4', 'A_IMG_1896.MOV', 2.5, d[2])
    video_seg('as4.mp4', 'A_IMG_1912.MOV', 0.0, d[3])
    photo_seg('as5.mp4', 'amaze_dancefloor_full2.jpg', d[4], None, 0.5, 0.5)
    video_seg('as6.mp4', 'A_3E795EE4.mp4', 1.0, d[5])
    photo_seg('as7.mp4', 'amaze_chandelier_sparks.jpg', d[6], None, 0.5, 0.45)
    photo_seg('as8.mp4', 'amaze_sparkulars_booth.jpg', d[7], None, 0.55, 0.5)
    od = outro_seg('as9o.mp4', OUTRO_2)
    out = OUTD / 'AMAZE' / '2026-12-29_reel.mp4'
    total = assemble('a', list(zip([p[0] for p in plan], d)) + [('as9o.mp4', od)], mp3, t0, out, fade_out=2.4)
    os.replace(TMP / 'a_cover.jpg', OUTD / 'AMAZE' / '2026-12-29_reel_cover.jpg')
    print('Amaze 29/12', round(total, 2), 's', LIB[tid]['title'], d, '+ outro2', round(od, 2))

if __name__ == '__main__':
    which = sys.argv[2] if len(sys.argv) > 2 else 'both'
    if which in ('ndt', 'both'): ndt()
    if which in ('amaze', 'both'): amaze()
