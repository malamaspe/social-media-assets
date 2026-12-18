"""Reel του social media manager → έτοιμο για την ουρά (απόφαση Πέτρου 21/11).

Ο SMM ανεβάζει τελικά mp4 στο Drive «ΥΛΙΚΟ SOCIAL MEDIA/ΝΕΑ REELS SMM/<NDT|AMAZE>».
Από 17/12/2026 (απόφαση Πέτρου): ΚΑΘΕ Παρασκευή στις 15:00, κάθε brand παίρνει το επόμενο βίντεο του SMM
που περιμένει (το παλιότερο πρώτα) — δηλαδή κάθε εβδομάδα όσο υπάρχουν βίντεο, και τα δύο brands την ίδια
Παρασκευή αν έχουν και τα δύο (πριν: εναλλάξ ανά brand, NDT 18/12, AMAZE 25/12 …). Το reel του SMM παίρνει τη
θέση του post της ημέρας για το brand του και βγαίνει ΠΑΝΤΑ στις 15:00 (απόφαση 21/11· η ώρα μπαίνει από το
make_queue.py, SMM_TIME).

Χρήση:  python3 smm_reel.py <video.mp4> <NDT|AMAZE> <repo_root> <out_dir> [--from YYYY-MM-DD] [--date YYYY-MM-DD]
  - Διαλέγει την επόμενη Παρασκευή (από --from, προεπιλογή σήμερα) που δεν έχει ήδη reel SMM ΑΥΤΟΥ του brand
    στην ουρά, ή την --date (πρέπει να είναι Παρασκευή). Πολλά βίντεο ενός brand: τρέξε το με τη σειρά
    (παλιότερο πρώτα) στο ίδιο <out_dir>· παίρνουν διαδοχικές Παρασκευές.
  - Γράφει <out_dir>/<BRAND>/<ημ/νία>_reel.mp4 (+ _reel_cover.jpg). Ξανακωδικοποιεί ΜΟΝΟ αν χρειάζεται:
    όχι H.264/AAC, όχι 1080×1920, πάνω από 45 MB (όριο Apps Script 50 MB για Drive/LinkedIn) ή ένταση
    εκτός -17…-11 LUFS (στόχος -14).
  - Τυπώνει JSON με ημερομηνία και διάρκεια. Πάνω από 60″ (όριο story): "story": false και φτιάχνει
    <ημ/νία>_reelstory.mp4 (reel_story.py, πρώτα 56″ + κάρτα) που το make_queue.py βάζει σε story 15′ μετά.
Μετά: captions.json στο <out_dir> με '<BRAND>|<ημ/νία>' (λεζάντα) και '<BRAND>|<ημ/νία>|reel'
({"source": "smm", "title", "yt_title", "yt_description", "tiktok_caption", "yt_tags"}) και
`python3 make_queue.py <out_dir> <repo_root> auto` → αντικαθιστά το post <BRAND>-<ημ/νία>-post.
"""
import argparse, hashlib, json, os, re, subprocess, sys
from datetime import date, timedelta

ANCHOR = date(2026, 12, 18)          # πρώτη Παρασκευή με reel SMM (NDT)
MAX_MB = 45
STORY_MAX_S = 60


def smm_fridays(repo, brand):
    """Παρασκευές που έχουν ήδη reel SMM για αυτό το brand (17/12: κάθε brand χωριστά)."""
    q = json.load(open(f'{repo}/queue.json'))
    return {i['publish_at'][:10] for i in q['items']
            if i.get('type') == 'REEL' and i.get('source') == 'smm' and i['id'].startswith(brand + '-')}


def next_friday(start, taken):
    d = max(start, ANCHOR)
    d = d + timedelta(days=(4 - d.weekday()) % 7)
    while d.isoformat() in taken:
        d += timedelta(days=7)
    return d


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    v = next(s for s in j['streams'] if s['codec_type'] == 'video')
    a = next((s for s in j['streams'] if s['codec_type'] == 'audio'), None)
    rot = 0
    for sd in v.get('side_data_list', []):
        rot = int(sd.get('rotation', 0) or 0)
    w, h = int(v['width']), int(v['height'])
    if abs(rot) in (90, 270):
        w, h = h, w
    return {'w': w, 'h': h, 'vcodec': v['codec_name'], 'acodec': a['codec_name'] if a else None,
            'dur': float(j['format']['duration']), 'mb': os.path.getsize(path) / 1e6}


def md5_of(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def lufs(path):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af', 'ebur128', '-f', 'null', '-'],
                       capture_output=True, text=True)
    m = re.findall(r'I:\s+(-?[\d.]+) LUFS', r.stderr)
    return float(m[-1]) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video'); ap.add_argument('brand', choices=['NDT', 'AMAZE'])
    ap.add_argument('repo'); ap.add_argument('out')
    ap.add_argument('--from', dest='start'); ap.add_argument('--date')
    ap.add_argument('--force', action='store_true', help='και αν η πηγή έχει ήδη μπει στην ουρά')
    a = ap.parse_args()
    # Η πηγή μπορεί να μείνει στο «ΝΕΑ REELS SMM» αν ο connector δεν μπορεί να τη μετακινήσει (αρχείο του SMM):
    # used_assets.txt «smm <id ουράς> md5=<md5 της πηγής>» → δεν ξαναμπαίνει στην ουρά.
    used = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'used_assets.txt')
    src_md5 = md5_of(a.video)
    if not a.force and os.path.exists(used):
        for line in open(used, encoding='utf-8'):
            if f'md5={src_md5}' in line:
                sys.exit(f'ΗΔΗ ΣΤΗΝ ΟΥΡΑ: η πηγή είναι το {line.split()[1]} (used_assets.txt). '
                         'Μην το ξαναβάλεις (ή --force αν πρέπει να ξαναμπεί).')
    taken = smm_fridays(a.repo, a.brand)
    # 17/12: και όσα reels αυτού του brand έχουν ήδη ετοιμαστεί στο <out> (πολλά βίντεο σε μία εκτέλεση, πριν το make_queue)
    if os.path.isdir(f'{a.out}/{a.brand}'):
        taken |= {f[:10] for f in os.listdir(f'{a.out}/{a.brand}') if f.endswith('_reel.mp4')}
    if a.date:
        d = date.fromisoformat(a.date)
        assert d.weekday() == 4, f'{d} δεν είναι Παρασκευή'
        assert d.isoformat() not in taken, f'{d}: υπάρχει ήδη reel SMM {a.brand}'
    else:
        d = next_friday(date.fromisoformat(a.start) if a.start else date.today(), taken)
    info = probe(a.video)
    loud = lufs(a.video) if info['acodec'] else None
    notes = []
    if info['w'] * 16 != info['h'] * 9:
        notes.append(f"όχι 9:16 ({info['w']}×{info['h']}): μπαίνει σε 1080×1920 με μαύρες λωρίδες")
    if not info['acodec']:
        notes.append('ΧΩΡΙΣ ήχο')
    need = (info['vcodec'] != 'h264' or info['acodec'] not in (None, 'aac') or (info['w'], info['h']) != (1080, 1920)
            or info['mb'] > MAX_MB or (loud is not None and not -17 <= loud <= -11))
    dst_dir = f'{a.out}/{a.brand}'
    os.makedirs(dst_dir, exist_ok=True)
    dst = f'{dst_dir}/{d.isoformat()}_reel.mp4'
    if need:
        # bitrate ώστε να χωράει στα 45 MB (με περιθώριο), αλλιώς ποιότητα crf 20
        kbps = int((MAX_MB * 8000 * 0.92) / max(info['dur'], 1)) - 128
        vf = 'scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30'
        cmd = ['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', a.video, '-vf', vf,
               '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-maxrate', f'{min(kbps, 12000)}k',
               '-bufsize', f'{2 * min(kbps, 12000)}k', '-pix_fmt', 'yuv420p', '-movflags', '+faststart']
        if info['acodec']:
            cmd += ['-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '128k', '-ar', '48000']
        subprocess.run(cmd + [dst], check=True)
        notes.append('ξανακωδικοποιήθηκε (1080×1920, H.264/AAC, -14 LUFS, ≤45 MB)')
    else:
        subprocess.run(['cp', a.video, dst], check=True)
    subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-ss', str(min(1.0, info['dur'] / 2)),
                    '-i', dst, '-frames:v', '1', '-q:v', '3', dst.replace('_reel.mp4', '_reel_cover.jpg')], check=True)
    out = probe(dst)
    res = {'date': d.isoformat(), 'brand': a.brand, 'file': dst, 'duration_s': round(out['dur'], 1),
           'mb': round(out['mb'], 1), 'source_lufs': loud, 'source_md5': src_md5, 'notes': notes,
           'used_assets_line': f'smm {a.brand}-{d.isoformat()}-post md5={src_md5}'}
    if out['dur'] > STORY_MAX_S:
        # 18/12 (αίτημα Πέτρου): κάθε reel βγαίνει ΚΑΙ σε story. Πάνω από 60″ (όριο story) → story από το
        # reel_story.py (πρώτα 56″ + κάρτα «ολόκληρο στο προφίλ»)· το make_queue.py το βάζει 15′ μετά το reel.
        res['story'] = False
        rs = dst.replace('_reel.mp4', '_reelstory.mp4')
        subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reel_story.py'),
                        dst, a.brand, rs], check=True)
        res['reelstory'] = rs
        notes.append(f'πάνω από {STORY_MAX_S}″: story = πρώτα 56″ + κάρτα ({os.path.basename(rs)})')
    if out['dur'] < 3:
        sys.exit('Κάτω από 3″: το Instagram δεν το δέχεται ως reel.')
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
