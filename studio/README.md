# Studio: παραγωγή αναρτήσεων NDT & Amaze DJs

Τα εργαλεία με τα οποία ο Claude φτιάχνει posts, stories και reels. Οι κανόνες, οι αποφάσεις και η κατάσταση βρίσκονται στο Project «Social Media» του claude.ai (`claude/instagram-production.md`). Διάβασέ το πριν από κάθε παραγωγή.

Το repo είναι **δημόσιο**: εδώ μπαίνουν μόνο κώδικας, γραμματοσειρές (μέσω npm) και λογότυπα. Φωτογραφίες και βίντεο ΔΕΝ ανεβαίνουν εδώ αυτούσια. Πηγή υλικού είναι πάντα ο φάκελος Drive «ΥΛΙΚΟ SOCIAL MEDIA». Τα IDs των αρχείων του Drive δεν γράφονται εδώ, γιατί ο φάκελος είναι κοινόχρηστος με σύνδεσμο.

## Στήσιμο σε καθαρή συνεδρία
```bash
cd studio
pip install playwright imagehash --break-system-packages && python3 -m playwright install chromium
(cd fonts && npm install)
mkdir -p assets && cp logos/*.png assets/
```
Το `engine.py` βρίσκει μόνο του τον φάκελό του (ή `IG_ROOT`).

## Ροή μιας εβδομάδας / ενός μήνα
1. Υλικό από το Drive (Drive connector για αναζήτηση, κατέβασμα από `drive.usercontent.google.com/download?id=…&export=download&confirm=t`) → επιλεγμένες φωτογραφίες/stills στο `assets/` με περιγραφικό όνομα (`ndt_…`, `amaze_…`). Δες το `used_assets.txt` για να μην επαναλαμβάνονται.
2. Script περιεχομένου (πρότυπο: `examples/week4.py`) → `python3 weekN.py` → `out/weekN/{NDT,AMAZE}/` + `captions.json`.
3. Reels (πρότυπο: `examples/reel_week4.py`): ffmpeg, 1080×1920, ~20″, μουσική ΜΟΝΟ χωρίς πνευματικά δικαιώματα, όχι Παρασκευή.
4. Προεπισκόπηση: `python3 build_preview.py out/weekN previewN "<τίτλος>" "<υπότιτλος>" notes.html` → artifact για έγκριση.
5. Μετά την έγκριση: `python3 make_queue.py out/weekN .. auto` (με `noreels` αν τα reels περιμένουν) → commit & push του repo → έλεγχος ότι τα raw URLs απαντούν 200.
6. Ενημέρωση Sheet (artifact «Instagram 60 ημέρες») και του `claude/instagram-production.md`.

## Reels στο beat με το `beatreel.py` (2/12/2026)
Μοντάζ από clips και φωτογραφίες πάνω στη μουσική: κοπές ακριβώς στα beats, χτύπημα στο drop (punch-in + flash), slow-mo, speed ramps, split screen, τίτλοι λέξη-λέξη στο beat, end card με λογότυπο, iPhone HDR, −14 LUFS. Το χρησιμοποιεί το skill «beat-montage-reels» του claude.ai· δουλεύει και για πελάτες του okpublisher.

**NDT και AMAZE DJs: υπερισχύουν ΠΑΝΤΑ οι κανόνες της παραγωγής** (απόφαση Πέτρου 2/12/2026). Το `beatreel.py` και το skill είναι μόνο βοήθημα για το μοντάζ (ίσως δεν κρατηθούν). Σε κάθε παραγωγή αποφασίζουν οι κανόνες και ο σχεδιασμός του `claude/instagram-production.md` (Project «Social Media»): χρώματα, γραμματοσειρές, γλώσσα, κλείσιμο του reel, CTA, μουσική, διάρκεια, ώρες, λεζάντες. Από εδώ παίρνουμε μόνο την τεχνική (ανάλυση clips και μουσικής, κοπές στο beat, render, check). Όπου διαφωνούν, ισχύει η παραγωγή, π.χ.:
- Amaze: navy #212B49, χρυσό #C8A97E, ιβουάρ #F7F3EC, EB Garamond + Manrope (όχι ασημί). Το reel κλείνει με ένα από τα δύο outro (`logos/amaze_outro_1080x1920.mp4` / `logos/amaze_outro2_1080x1920.mp4`), εναλλάξ, χωρίς `--card` (βλ. `outro_seg` + `assemble` στο `examples/reel_2026_12b.py`).
- NDT: κείμενα στα ελληνικά, #0D0D0F + #FF6A00, Fira Sans Extra Condensed + Fira Sans.
- Reels ποτέ Παρασκευή, έως 5 hashtags, μουσική μόνο από το `music_library.json`.
```bash
pip install -q --break-system-packages librosa fonttools
python3 beatreel.py fonts                                  # ελληνικές γραμματοσειρές των brands
python3 beatreel.py footage <clips/φωτο> --out analysis    # βαθμολογίες + contact sheets
python3 beatreel.py music <mp3> --target 20 --out music.json
python3 beatreel.py plan --footage analysis/footage.json --music music.json --brand <brand.json> --card --out plan.json   # Amaze: χωρίς --card (outro)
python3 beatreel.py render plan.json [--scale 0.5]         # προεπισκόπηση / τελικό
python3 beatreel.py check reel.mp4 --plan plan.json        # LUFS, true peak, κοπές στο beat, κείμενο πάνω σε πρόσωπα
```
Μουσική μόνο από το `music_library.json`. Κανένα βίντεο ή ήχος στο repo.

## Διπλότυπες φωτογραφίες
`python3 dedupe_check.py <φάκελος με τα κατεβασμένα>` βρίσκει την ίδια φωτογραφία ανεβασμένη δύο φορές, μετονομασμένη ή ξανασυμπιεσμένη (WhatsApp, εξαγωγή Instagram), και όσες μοιάζουν με ήδη χρησιμοποιημένες (`used_assets.txt`, πεδίο `phash=`). Κάθε νέα γραμμή στο `used_assets.txt`: `<παρτίδα> <όνομα asset> phash=<hash της πηγής>`. Τα ακριβή διπλότυπα στο ίδιο το Drive τα καθαρίζει κάθε βράδυ το `dedupeMaterial` του Apps Script (publisher/Tidy.gs).

## Stories με μουσική (απόφαση 20/11)
Κάθε στατικό story γίνεται σύντομο βίντεο με μουσική από το `music_library.json`:
`python3 story_video.py out/<φάκελος>/<BRAND>/<ημ/νία>_story_01.jpg <track_id> out/<φάκελος>/<BRAND>/<ημ/νία>_story_01.mp4 [12|15]`
(12″, ή 15″ για stories με πολύ κείμενο / λίστες / κριτικές). Το mp4 μπαίνει δίπλα στο jpg με το ίδιο όνομα· το `make_queue.py` το βάζει στο `video` του story (το jpg μένει για δοκιμές). Προαιρετικά `captions.json` '<BRAND>|<ημ/νία>|story_music' = «Τίτλος — Καλλιτέχνης». Ταίριαξε κομμάτι με ύφος (NDT house/chill/corporate· Amaze romantic/cocktail για γάμους και κριτικές, party για πάρτι) και μην επαναλαμβάνεις το ίδιο σε κοντινές μέρες. Ο ήχος κατεβαίνει σε cache εκτός repo (`MUSIC_CACHE`, προεπιλογή /tmp/music_cache)· ποτέ mp3 στο repo.

## LinkedIn (απόφαση 21/11)
Posts για το προσωπικό προφίλ του Πέτρου, μόνο για την NDT (το εταιρικό κοινό είναι εκεί· η Amaze όχι). 3 την εβδομάδα, Τρίτη–Πέμπτη 08:45.
1. Γράψε `studio/linkedin/<ημ/νία πρώτου>.json`: λίστα `{"date", "time", "from": "<id post Instagram της ουράς>", "text"}` (πρότυπο: `studio/linkedin/2026-11-24.json`). Χωρίς `from` = μόνο κείμενο· `slides` για υποσύνολο εικόνων· reel → βίντεο.
2. `python3 linkedin_queue.py linkedin/<αρχείο>.json ..` → γράφει στο `linkedin.json` (ποτέ στο `queue.json`) → commit & push.
Κείμενα: πρώτο πρόσωπο (ο Πέτρος, Event Director της NDT), πληθυντικός ευγενείας, άγκιστρο στις 2 πρώτες γραμμές, σύντομες παράγραφοι, λίστες με αριθμούς ή →, CTA ΠΑΝΤΑ με email («στείλτε μας email…»), ΠΟΤΕ «στείλτε μου μήνυμα» (ο Πέτρος δεν παρακολουθεί τα εισερχόμενα του LinkedIn, 21/11), 3–5 hashtags στο τέλος, χωρίς links και χωρίς @ στο κείμενο. Το `linkedin_queue.py` βάζει μόνο του την υπογραφή πριν τα hashtags: email info@newdjsteam.gr και link της σελίδας https://www.linkedin.com/company/newdjsteam. Όχι αντιγραφή της λεζάντας Instagram: πρακτική γνώση για HR / marketing / γραμματείες / agencies, case studies με κριτικές ΑΥΤΟΥΣΙΕΣ. Ποτέ τιμές, προσφορές ή «τελευταίες ημερομηνίες» που δεν έχει πει ο Πέτρος. Όριο 3000 χαρακτήρες (στόχος < 1300).

## Reels του social media manager (απόφαση 21/11)
Ο SMM ανεβάζει τελικά reels στο Drive «ΥΛΙΚΟ SOCIAL MEDIA/ΝΕΑ REELS SMM/NDT» ή «…/AMAZE» (9:16, έως 60″ για να μπαίνουν και σε story, μουσική χωρίς πνευματικά δικαιώματα μέσα στο αρχείο). Κάθε Παρασκευή είναι ενός brand εναλλάξ (NDT 18/12/2026, AMAZE 25/12, NDT 1/1/2027 …) και το reel του SMM παίρνει τη θέση του post της ημέρας για εκείνο το brand και βγαίνει ΠΑΝΤΑ στις 15:00, και στα δύο brands (απόφαση Πέτρου 21/11· το make_queue.py βάζει μόνο του την ώρα για "source": "smm")· το story της ημέρας μένει στις :05 του κανονικού ωραρίου (NDT 20:05 / AMAZE 21:05) και το άλλο brand έχει το κανονικό του post. Δικά μας reels ποτέ Παρασκευή.
1. Κατέβασμα από το Drive → `python3 smm_reel.py <mp4> <NDT|AMAZE> .. <out> [--from ΗΗ] [--date ΗΗ]`: διαλέγει την επόμενη ελεύθερη Παρασκευή του brand, ξανακωδικοποιεί μόνο αν χρειάζεται (H.264/AAC, 1080×1920, ≤45 MB, -14 LUFS) και βγάζει cover.
2. `captions.json` στο `<out>`: '<BRAND>|<ημ/νία>' = λεζάντα (γραμμένη από εμάς, με βάση το βίντεο και το .txt του SMM αν υπάρχει) και '<BRAND>|<ημ/νία>|reel' = {"source": "smm", title, yt_title, yt_description, tiktok_caption, yt_tags} (+ "story": false αν > 60″).
3. Μετά την έγκριση του Πέτρου: `python3 make_queue.py <out> .. auto` (αντικαθιστά το post <BRAND>-<ημ/νία>-post) → η γραμμή `used_assets_line` που τύπωσε το smm_reel.py στο `used_assets.txt` → commit & push. Η πηγή ΜΕΝΕΙ στο «ΝΕΑ REELS SMM» (απόφαση Πέτρου 1/12/2026: δεν μετακινούμε χρησιμοποιημένα αρχεία)· το smm_reel.py τη σταματά με «ΗΔΗ ΣΤΗΝ ΟΥΡΑ» (md5 στο `used_assets.txt`), οπότε δεν ξαναμπαίνει. Το ίδιο για φωτογραφίες (phash) και clips (`reelclip_<όνομα> md5=`): μένουν στον κύριο φάκελο, η σήμανση στο `used_assets.txt` αρκεί.
Το Apps Script κάνει τα υπόλοιπα όπως σε κάθε reel: Facebook, story 15′ μετά, αντίγραφο με κείμενα/ετικέτες στο «REELS» για YouTube/TikTok (τα προγραμματίζει ο SMM).

## Ώρες κοινού (απόφαση Πέτρου 26/11)
Το Apps Script γράφει κάθε μέρα στην καρτέλα «Ώρες κοινού» του Sheet «IG Publisher» την καλύτερη ώρα ανά brand και μέρα της εβδομάδας. Στο μηνιαίο πακέτο: Google Sheets connector → `get_values` στο «Ώρες κοινού»!A1:G15 → σώσε το αποτέλεσμα ως JSON → `python3 audience_times.py <values.json> <out_dir>/times.json`. Το `make_queue.py` και το `build_preview.py` διαβάζουν μόνα τους το `<out_dir>/times.json`: post στην ώρα της μέρας, story 5′ μετά· ό,τι λείπει → σταθερές ώρες (`TIMES`). Τα reels του SMM μένουν 15:00. Αν δεν υπάρχει η καρτέλα ή είναι κενή, συνέχισε χωρίς `times.json` και γράψε το στις σημειώσεις της προεπισκόπησης.
