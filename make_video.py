"""صانع فيديوهات قرآن: طولية لتيكتوك (1080x1920) أو عرضية ليوتيوب/فيسبوك (1920x1080).

    py -3.11 make_video.py 55 1 13 --reciter alafasy --handle @myaccount

خلفية متحركة: حط ملفات mp4 (طبيعة، سما...) بمجلد backgrounds وبينختار واحد عشوائي؛
إذا المجلد فاضي بيستعمل مشهد الليل والهلال.
"""
import argparse, html, json, math, random, re, subprocess, sys, tempfile, wave
from pathlib import Path

import imageio_ffmpeg
import requests

# الإنترنت بينقطع أحياناً أو السيرفر بيسكّر الاتصال (10054) بنص تنزيل سورة طويلة:
# كل طلب GET (تنزيل بس، مش الطلبات المدفوعة) بيعيد المحاولة لحاله ٦ مرات مع انتظار متزايد.
_orig_request = requests.Session.request


def _request_with_retry(self, method, url, *a, **kw):
    if method.upper() != "GET":
        return _orig_request(self, method, url, *a, **kw)
    import time
    for attempt in range(6):
        try:
            r = _orig_request(self, method, url, *a, **kw)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 5:
                raise requests.ConnectionError(f"HTTP {r.status_code}")
            return r
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 5:
                raise
            time.sleep(2 * (attempt + 1))


requests.Session.request = _request_with_retry

ROOT = Path(__file__).parent
CACHE, OUT, BGS = ROOT / "cache", ROOT / "output", ROOT / "backgrounds"
HISTORY = ROOT / "history.json"  # كل الآيات اللي انعملت قبل (حتى لو انمسح الفيديو)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
def _find_renderer_browser():
    import os
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ):
        if Path(p).exists():
            return p
    return r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


EDGE = _find_renderer_browser()
W, H, FPS = 1080, 1920, 30
WW, WH = 1920, 1080  # الفيديو العرضي (wide)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # بلا نوافذ سوداء لما تشتغل من البرنامج

# رقم التلاوة على Quran.com — كل هالقرّاء عندهم توقيت دقيق لكل كلمة
# "mq" + رقم = mp3quran: صوت السورة كامل متواصل متل ما قرأها الشيخ + توقيت كل آية (الطريقة المعتمدة).
# رقم بس = Quran.com آية آية (بقي بس للي ما إله تسجيل متواصل مع توقيت).
RECITERS = {
    "alafasy": ("mq123", "مشاري راشد العفاسي"),
    "abdulbasit": ("mq53", "عبد الباسط عبد الصمد"),
    "abdulbasit_mujawwad": ("mq51", "عبد الباسط عبد الصمد (مجوّد)"),
    "minshawy": ("mq112", "محمد صديق المنشاوي"),
    "minshawy_mujawwad": (8, "محمد صديق المنشاوي (مجوّد)"),
    "husary": ("mq118", "محمود خليل الحصري"),
    "husary_mujawwad": ("mq119", "محمود خليل الحصري (مجوّد)"),
    "sudais": ("mq54", "عبد الرحمن السديس"),
    "maher": ("mq102", "ماهر المعيقلي"),
    "yasser": ("mq92", "ياسر الدوسري"),
    "bandar": ("mq217", "بندر بليلة"),
    "juhani": ("mq62", "عبد الله الجهني"),
    "shuraim": ("mq31", "سعود الشريم"),
    "khayyat": ("mq61", "عبد الله خياط"),
    "shatri": ("mq4", "أبو بكر الشاطري"),
    "rifai": ("mq89", "هاني الرفاعي"),
    "tablawi": ("mq106", "محمد الطبلاوي"),
}
# الطريقة القديمة (قبل ٢٠٢٦-١٠-٢٧): آية آية من Quran.com بتوقيت كل كلمة — بس للي إلهم تلاوة هناك
AYAH_IDS = {"alafasy": 7, "abdulbasit": 2, "abdulbasit_mujawwad": 1, "minshawy": 9, "minshawy_mujawwad": 8,
            "husary": 6, "sudais": 3, "shuraim": 10, "shatri": 4, "rifai": 5, "tablawi": 11}

FONTS = ('<link href="https://fonts.googleapis.com/css2?family=Amiri+Quran'
         '&family=Amiri:wght@700&family=Aref+Ruqaa:wght@700&display=block" rel="stylesheet">')


def ar_num(n):
    return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def mp3_ok(path):
    """الملف كامل؟ مدة الصوت اللي بينفك فعلاً لازم تساوي المدة المكتوبة براسه
    (تنزيل انقطع بالنص بيعطي ملف براسه ٦٠ ثانية وفيه ٤٧ بس)."""
    # -vn: بعض الملفات (mp3quran) فيها صورة غلاف كـ«فيديو» وقتها بيطلع time=0
    o = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path), "-vn", "-f", "null", "-"], capture_output=True,
                       text=True, errors="ignore", creationflags=NO_WINDOW).stderr
    head = re.search(r"Duration: (\d+):(\d+):([\d.]+)", o)
    got = re.findall(r"time=(\d+):(\d+):([\d.]+)", o)
    if not head or not got:
        return False
    sec = lambda m: int(m[0]) * 3600 + int(m[1]) * 60 + float(m[2])
    if "Estimating duration from bitrate" in o:  # المدة براسه تقديرية مش حقيقية (المعيقلي ٧٦) — الكمال بيتأكد من Content-Length
        return sec(got[-1]) > 0
    return abs(sec(head.groups()) - sec(got[-1])) < 0.5


def fetch(url, dest):
    if dest.exists() and (dest.suffix != ".mp3" or mp3_ok(dest)):
        return dest
    for attempt in range(4):
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        size = r.headers.get("Content-Length")
        tmp = dest.with_name(dest.name + ".part")
        tmp.write_bytes(r.content)
        if (not size or int(size) == len(r.content)) and (dest.suffix != ".mp3" or mp3_ok(tmp)):
            tmp.replace(dest)  # بس الملف الكامل بينحفظ باسمه
            return dest
        tmp.unlink(missing_ok=True)
    raise RuntimeError(f"الملف ما نزل كامل بعد ٤ محاولات (تأكد من الإنترنت): {url}")


def to_wav(mp3, wav, gap):
    """يفك الـmp3 لـWAV بمدة دقيقة: تلاشي خفيف بالطرفين (بلا طقطقة) + سكتة قصيرة بعد الآية."""
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(mp3), "-af",
                    f"afade=t=in:d=0.03,areverse,afade=t=in:d=0.08,areverse,apad=pad_dur={gap}",
                    "-ar", "44100", "-ac", "2", str(wav)], check=True, creationflags=NO_WINDOW)
    with wave.open(str(wav)) as w:
        return w.getnframes() / w.getframerate()


def skeleton(t):
    """حروف الآية بس (بلا تشكيل ولا فروق رسم الهمزة) للمقارنة بين مصدرين."""
    t = t.translate(str.maketrans({"ٱ": "ا", "أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و",
                                   "ئ": "ي", "ى": "ي", "ة": "ه"}))
    return re.sub(r"[^ا-غف-ي]", "", t)


# آيات رسمها مختلف بين المصدرين (فرق إملائي مش نقص): يَـٰصَـٰحِبَىِ / يَٰصَىٰحِبَىِ
SPELLING_VARIANTS = {"12:39", "12:41"}


def render(body, css, out, w=W, h=H, transparent=True):
    """يرسم HTML لصورة PNG عبر Edge (يدعم العربي والتشكيل صح)."""
    page = (f'<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">{FONTS}'
            f'<style>html,body{{margin:0;width:{w}px;height:{h}px;overflow:hidden;'
            f'background:{"transparent" if transparent else "#04121a"}}}{css}</style></head>'
            f'<body>{body}</body></html>')
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(page)
    cmd = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           f"--window-size={w},{h}", "--virtual-time-budget=6000", f"--screenshot={out}"]
    if transparent:
        cmd.append("--default-background-color=00000000")
    subprocess.run(cmd + [Path(f.name).as_uri()], capture_output=True, creationflags=NO_WINDOW)
    Path(f.name).unlink()
    if not Path(out).exists():
        raise RuntimeError(f"فشل رسم الصورة: {out}")
    return out


def scene_bg(wide=False):
    """مشهد الليل والهلال (أكبر من الإطار ليتحرك ببطء). العرضي بنفس تصميم بانر يوتيوب."""
    out = CACHE / ("scene_wide.png" if wide else "scene.png")
    if out.exists():
        return out
    if wide:
        sw, sh = 2112, 1188  # = بانر 2560×1440 × 0.825
        body = (f'<div class="s"><svg viewBox="0 0 2560 1440" width="{sw}" height="{sh}"><defs>'
                '<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff2c4"/>'
                '<stop offset="1" stop-color="#d9a94a"/></linearGradient>'
                '<mask id="m"><rect width="2560" height="1440" fill="#fff"/><circle cx="2215" cy="270" r="92" fill="#000"/></mask>'
                '</defs><g fill="#fff8e1">' + "".join(
                    f'<circle cx="{random.randint(30, 2530)}" cy="{random.randint(30, 900)}" r="{random.choice([1.5, 2, 2.5, 3])}" '
                    f'opacity="{random.choice([.35, .55, .8])}"/>' for _ in range(150)) +
                '</g><circle cx="2190" cy="285" r="108" fill="url(#g)" mask="url(#m)" opacity=".95"/>'
                '<g fill="#031016" transform="translate(0 260)">'
                '<path d="M0 1440V1150H120V1100H160V1150H260V1060H300V1150H420V1440z"/>'
                '<rect x="330" y="880" width="30" height="300"/><path d="M330 880l15-70 15 70z"/>'
                '<path d="M440 1440V1120H700V1440z"/><path d="M460 1125C460 1030 520 1000 570 975C620 1000 680 1030 680 1125z"/>'
                '<path d="M720 1440V1180H900V1130H950V1180H1060V1440z"/>'
                '<rect x="1080" y="820" width="34" height="360"/><path d="M1080 820l17-80 17 80z"/>'
                '<path d="M1130 1440V1100H1430V1440z"/>'
                '<path d="M1150 1105C1150 990 1220 950 1280 915C1340 950 1410 990 1410 1105z"/><rect x="1277" y="880" width="6" height="40"/>'
                '<rect x="1446" y="820" width="34" height="360"/><path d="M1446 820l17-80 17 80z"/>'
                '<path d="M1500 1440V1180H1610V1130H1660V1180H1840V1440z"/>'
                '<path d="M1860 1440V1120H2120V1440z"/><path d="M1880 1125C1880 1030 1940 1000 1990 975C2040 1000 2100 1030 2100 1125z"/>'
                '<rect x="2200" y="880" width="30" height="300"/><path d="M2200 880l15-70 15 70z"/>'
                '<path d="M2140 1440V1150H2260V1060H2300V1150H2400V1100H2440V1150H2560V1440z"/></g></svg></div>')
        css = (f'.s{{width:{sw}px;height:{sh}px;background:radial-gradient(ellipse 900px 380px at 50% 45%,'
               'rgba(232,200,120,.13) 0,rgba(232,200,120,0) 70%),radial-gradient(ellipse at 50% 125%,'
               '#0d4a4f 0%,#072a33 45%,#04121a 80%)}')
        return render(body, css, out, sw, sh, transparent=False)
    body = '''<div class="s"><svg viewBox="0 0 1200 2134" width="1200" height="2134">
      <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff2c4"/>
      <stop offset="1" stop-color="#d9a94a"/></linearGradient>
      <mask id="m"><rect width="1200" height="2134" fill="#fff"/><circle cx="660" cy="360" r="105" fill="#000"/></mask></defs>
      <g fill="#fff8e1">''' + "".join(
        f'<circle cx="{random.randint(40,1160)}" cy="{random.randint(40,1300)}" r="{random.choice([1.5,2,2.5,3])}" opacity="{random.choice([.4,.6,.8])}"/>'
        for _ in range(70)) + '''</g>
      <circle cx="600" cy="390" r="125" fill="url(#g)" mask="url(#m)"/>
      <g fill="#031016"><path d="M0 2134V1930H200V1860H245V1930H330V2134z"/>
      <rect x="280" y="1660" width="28" height="300"/><path d="M280 1660l14-60 14 60z"/>
      <rect x="892" y="1660" width="28" height="300"/><path d="M892 1660l14-60 14 60z"/>
      <path d="M420 2134V1900H780V2134z"/><path d="M440 1905C440 1790 520 1755 600 1720C680 1755 760 1790 760 1905z"/>
      <path d="M870 2134V1930H955V1860H1000V1930H1200V2134z"/></g></svg></div>'''
    css = ('.s{width:1200px;height:2134px;background:radial-gradient(circle at 50% 18%,rgba(232,200,120,.2) 0,'
           'rgba(232,200,120,0) 30%),radial-gradient(ellipse at 50% 105%,#0d4a4f 0%,#072a33 45%,#04121a 80%)}')
    return render(body, css, out, 1200, 2134, transparent=False)


WAQF = set("ۖۗۘۙۚۛۜ")  # علامات الوقف بالمصحف (ۜ = السكت)
PAGE_CHARS = 95  # الآية الأطول من هيك بتنقسم لأجزاء بتتبدّل مع التلاوة
PAGE_CHARS_WIDE = 150  # العرضي أعرض، فبيساع أكتر


def words_of(text):
    """كلمات الآية بترتيب Quran.com؛ علامة الوقف بتلزق بالكلمة اللي قبلها،
    وعلامة الحزب ۞ بتلزق بالكلمة اللي بعدها (مش كلمة، وإلا بيزيح توقيت الكلمات)."""
    out, lead = [], ""
    for tok in text.split():
        if tok == "۞":
            lead = tok + " "
        elif (tok in WAQF or tok == "۩") and out:  # ۩ علامة السجدة
            out[-1] += " " + tok
        else:
            out.append(lead + tok); lead = ""
    return out


assert words_of("۞ وَلَهُۥ مَا ۚ سَكَنَ") == ["۞ وَلَهُۥ", "مَا ۚ", "سَكَنَ"]
assert words_of("وَلَهُۥ يَسْجُدُونَ ۩") == ["وَلَهُۥ", "يَسْجُدُونَ ۩"]


def pages(words, PAGE_CHARS=PAGE_CHARS):
    """يقسم الكلمات لأجزاء (قوائم أرقام كلمات من 0) عند علامات الوقف أولاً."""
    if len(" ".join(words)) <= PAGE_CHARS:
        return [list(range(len(words)))]
    segs, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if w[-1] in WAQF:
            segs.append(cur); cur = []
    if cur:
        segs.append(cur)
    size = lambda g: len(" ".join(words[i] for i in g))
    out = []
    for g in segs:
        if size(g) > PAGE_CHARS * 1.4:  # مقطع طويل بلا وقف: نقسمه بالكلمات
            k = math.ceil(size(g) / PAGE_CHARS); n = math.ceil(len(g) / k)
            out += [g[i:i + n] for i in range(0, len(g), n)]
        elif out and size(out[-1]) + size(g) <= PAGE_CHARS:
            out[-1] += g
        else:
            out.append(g)
    return out


# تسجيلات الحرم بـQuran.com/everyayah مقصوصة آية آية بنص الصدى (بتتقطّع)، وقصّ الـmp3 نحنا بيطقطق
# → من mp3quran منحط صوت السورة كامل متل ما هو (ملف واحد) وتوقيت الآيات بس لتبديل الكتابة
MP3QURAN = {54: "abdulrahman-sudais/r1", 102: "maher-muaiqly/r1", 133: "maher-muaiqly/r3", 92: "yasser-dosari/r1",
            217: "bandar-baleela/r1", 62: "abdullah-juhani/r1", 31: "saud-shuraim/r1", 61: "abdullah-khayyat/r1",
            123: "mishary-alafasy/r1", 53: "abdulbasit-abdulsamad/r3", 51: "abdulbasit-abdulsamad/r1",
            112: "muhammad-minshawi/r1", 118: "mahmoud-husary/r1", 119: "mahmoud-husary/r2",
            4: "abubakr-shatri/r1", 89: "hani-rifai/r1", 106: "muhammad-tablawi/r1"}
END_PAD = 0.6  # سكتة بعد آخر آية


ASR_TIMING = {102}  # تسجيلات mp3quran بلا توقيت آيات → منطلّعه نحنا بالتعرّف على الكلام (Whisper محلي)


def word_start(heard, i):
    """بداية الكلمة i: Whisper بيلزق السكتة اللي قبل الكلمة الأولى بعد وقفة ببدايتها (أم@٤٢٣٦ وهي بـ٤٢٤٤)،
    فإذا الكلمة أطول من المعقول منقدّر بدايتها من بداية الكلمة اللي بعدها (~٠٫١٥ث للحرف)."""
    w, a, _ = heard[i]
    if i + 1 < len(heard) and heard[i + 1][1] - a > 3.0:  # بس إذا طويلة بشكل مش طبيعي (المدّ العادي ما منلمسه: «ربنا» ٢٫٧ث بـ٣:١٩٢)
        return max(a, heard[i + 1][1] - 0.15 * len(w) - 0.2)
    return a


def _asr_align(ayat, heard):
    """ayat: [(رقم، نص)]، heard: [(كلمة بلا تشكيل، بداية، نهاية)] → {رقم: (بداية بالثواني، نسبة التطابق)}.
    منطابق حروف المصحف مع حروف اللي انسمع، وبداية الآية = نص السكتة قبل أول حرف منها انلقى."""
    import difflib
    hs, ht = "", []  # حروف اللي انسمع + (بداية كلمته، نهاية الكلمة اللي قبلها) لكل حرف
    for i, (w, a, _) in enumerate(heard):
        hs += w; ht += [(word_start(heard, i), heard[i - 1][2] if i else a)] * len(w)
    ts, owner = "", []
    for n, v in ayat:
        w = skeleton(v); ts += w; owner += [n] * len(w)
    pos = {}
    for a, b, k in difflib.SequenceMatcher(None, ts, hs, autojunk=False).get_matching_blocks():
        for j in range(k):
            pos[a + j] = b + j
    out, i = {}, 0
    for n, v in ayat:
        size = len(skeleton(v))
        head = min(size, 25)  # الثقة بالبداية: كم حرف من أول الآية انلقى (هي اللي بتحدد وين بتبدا)
        hit = [pos[j] for j in range(i, i + size) if j in pos]
        i += size
        if hit:
            st, prev_end = ht[hit[0]]
            out[n] = (st - min(0.3, max(0.0, st - prev_end) / 2),  # الكتابة قبل القراءة بثلث ثانية ع الأكتر
                      round(sum(1 for j in range(i - size, i - size + head) if j in pos) / head, 2))
    return out


BASMALA = "بسم الله الرحمن الرحيم"


def asr_timing(full, s):
    """توقيت الآيات لتسجيل سورة كاملة بـWhisper (محلي ببلاش) + مطابقة حروف مع المصحف.
    مراجعة تانية: الآية اللي تطابقها < ٨٠٪، أو مدتها مش منطقية لطولها (صدى الحرم بيغلّط السمع بالسور الطويلة)،
    أو أول آية (البسملة قبلها) → منرجع نسمع مقطعها لحالو ومنصلّح بدايتها.
    بترجع [{"ayah", "start_time" (ms), "matched"}] بنفس شكل mp3quran."""
    import numpy as np
    from faster_whisper import WhisperModel
    model = WhisperModel("small", device="cpu", compute_type="int8")
    # condition_on_previous_text=False: بلاه Whisper بيجرّ غلطة لباقي السورة الطويلة.
    # العتبات None: بلاها بيتخطّى مقاطع كاملة لما يشكّ بالكلام (صدى الحرم) — ضاعت بدايات آيات بالبقرة
    listen = lambda audio, off=0.0: [(skeleton(w.word), off + w.start, off + w.end) for sg in
                                     model.transcribe(audio, language="ar", word_timestamps=True, beam_size=5,
                                                      condition_on_previous_text=False, no_speech_threshold=None,
                                                      log_prob_threshold=None, compression_ratio_threshold=None)[0]
                                     for w in sg.words]
    _, txt = verified(s, 1, requests.get(f"https://api.quran.com/api/v4/chapters/{s}", timeout=60).json()["chapter"]["verses_count"])
    ayat = [(int(k.split(":")[1]), v) for k, v in txt.items()]
    hf = Path(full).with_name(Path(full).stem + "_heard.json")  # اللي انسمع محفوظ: إعادة التوقيت بلا سماع من جديد
    if not hf.exists():
        hf.write_text(json.dumps(listen(str(full)), ensure_ascii=False), encoding="utf-8")
    clip = lambda a: listen(np.frombuffer(subprocess.run([FFMPEG, "-v", "error", "-ss", f"{a:.2f}", "-t", "30", "-i", str(full),
                                                          "-vn", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                                                         capture_output=True, creationflags=NO_WINDOW).stdout, np.int16).astype(np.float32) / 32768, a)
    # Whisper أحياناً بيتخطّى مقطع كامل (أول ~٣٠ث بعد البسملة بالنساء والمائدة) → كل فجوة > ٦ث منرجع نسمعها لحالها
    heard = [tuple(x) for x in json.loads(hf.read_text(encoding="utf-8"))]
    added = []
    for i in range(len(heard) - 1):
        a, b = heard[i][2], heard[i + 1][1]
        if b - a > 6:
            for c in range(int(max(0, a - 1)), int(b), 25):  # مقاطع ٣٠ث كل ٢٥ث: كل كلمة منوخدها من مقطع واحد بس
                added += [x for x in clip(c) if x[0] and a < x[1] < b and (x[1] < c + 25 or c + 25 >= b)]
    if added:
        hf.write_text(json.dumps(sorted(heard + added, key=lambda x: x[1]), ensure_ascii=False), encoding="utf-8")
    res = _asr_align(ayat, [tuple(x) for x in json.loads(hf.read_text(encoding="utf-8"))])
    for n, _ in ayat:
        if n not in res:
            raise RuntimeError(f"ما قدرت لاقي الآية {s}:{n} بالتسجيل")
    size = {n: len(skeleton(v)) for n, v in ayat}
    end = mp3_seconds(full)

    def med_rate():  # كم ثانية للحرف عادةً بهالتسجيل
        rates = sorted(((res[ayat[j + 1][0]][0] - res[m][0]) / size[m]) for j, (m, _) in enumerate(ayat[:-1]))
        return rates[len(rates) // 2] if rates else 0.15

    def odd(k):  # مدة الآية مش منطقية لعدد حروفها (الآيات القصيرة جداً السكتة بتغلب، منتركها)
        n = ayat[k][0]
        d = (res[ayat[k + 1][0]][0] if k + 1 < len(ayat) else end) - res[n][0]
        med = med_rate()
        return size[n] > 12 and not 0.45 * med < d / size[n] < 2.2 * med

    heard_all = [tuple(x) for x in json.loads(hf.read_text(encoding="utf-8"))]
    sk = {n: skeleton(v) for n, v in ayat}

    def head_of(k):  # أول حروف الآية — أطول إذا في آية تانية بتبدا بنفس الكلام («قالوا ادع لنا ربك يبين لنا ما...»)
        me = sk[ayat[k][0]]
        for L in range(20, 61, 5):
            if not any(o != ayat[k][0] and v[:L] == me[:L] for o, v in sk.items()):
                return me[:L]
        return me[:60]
    fixed = set()  # آيات بدايتها مؤكدة: ما منرجع نراجعها (مقطع بيبدا بفرق ٠٫٠١ث ممكن يسمع غير شي — ٣:٧١)
    if s not in (1, 9):  # التسجيل بيبدا بالبسملة؟ أول آية بتبدا بعد آخر كلمة منها (مهمّ للحروف المقطّعة «الم»)
        import difflib
        bsk, acc = skeleton(BASMALA), ""
        for i, (w, a, e) in enumerate(heard_all[:12]):
            acc += w
            if len(acc) >= len(bsk) - 2 and difflib.SequenceMatcher(None, bsk, acc[-len(bsk) - 2:]).ratio() >= 0.85:
                if i + 1 < len(heard_all):
                    st = heard_all[i + 1][1]
                    st = max(e, st - 0.3)
                    if st < res[ayat[1][0]][0] or st < 30:  # (المائدة: الآية ٢ بتبدا متل ١ وكانت مخربطة)
                        res[ayat[0][0]] = (st, 1.0)
                        fixed.add(ayat[0][0])
                break

    def heard_at(k):  # أول كلمات الآية مسموعة فعلاً عند بدايتها (±١٫٥ث)؟ (كشف رخيص من السماع الأول)
        st = res[ayat[k][0]][0]
        # من ٣ث قبل: إذا أول الآية مسموع أبكر من البداية اللي معنا (٣:١٩٢ «ربنا» قبل «إنك») بينكشف
        hit = _find_head(head_of(k), [x for x in heard_all if st - 3 <= x[1] <= st + 10], st - 3)
        return hit and hit[1] >= 0.85 and abs(hit[0] - st) < 1.0

    for _ in range(2):  # جولتين: تصليح آية بيكشف أحياناً غلط اللي بعدها
        for k, (n, _) in enumerate(ayat):
            first = k == 0 and s not in (1, 9)
            if size[n] < 6 or n in fixed:  # حروف مقطّعة (الم، حم، يس): بتنقرأ «ألف لام ميم» فما بتنطابق كلمات — منتركها
                continue
            if not (first or res[n][1] < 0.8 or odd(k) or (k and odd(k - 1)) or not heard_at(k)):
                continue
            # أول الآية بعينها: أول مكان بعد ما تبدا الآية اللي قبلها (+ أقصر مدة معقولة لها) بتنقرأ فيه كلماتها الأولى.
            # منسمع بمقاطع ٣٠ ثانية ورا بعض (بالمقاطع الأطول Whisper بيتخطّى أجزاء) لحد ما نلاقيها
            after = res[ayat[k - 1][0]][0] + 0.3 * med_rate() * size[ayat[k - 1][0]] if k else -1
            for w in range(24):  # مقاطع متداخلة كل ٥ث: حسب وين بيبلّش المقطع، Whisper أحياناً بيتخطّى آية كاملة (٨:٦٥)
                a = max(0.0, after - 3) + 5 * w
                if a >= end:
                    break
                hit = _find_head(head_of(k), clip(a), after)
                nxt = res[ayat[k + 1][0]][0] if k + 1 < len(ayat) else end
                # لاقيناها عأول المقطع؟ يمكن أولها انقصّ («أهل» بلا «يا» بـ٣:٧١) — المقطع اللي قبله كان لازم يلاقيها
                if hit and hit[1] >= 0.75 and not (a > 0 and hit[0] - a < 1.0):
                    if hit[0] < nxt or odd(k):  # لازم تضل قبل الآية اللي بعدها (إلا إذا اللي بعدها هي الغلط)
                        res[n] = hit
                        fixed.add(n)
                    break
    return [{"ayah": n, "start_time": int(1000 * res[n][0]), "matched": res[n][1]} for n, _ in ayat]


def _find_head(head, heard, after):
    """أول مكان (بعد after) بتبدا فيه الكلمات اللي حروفها بتشبه head (أول حروف الآية) بنسبة ≥ ٧٥٪.
    → (بداية بالثواني = نص السكتة قبلها، النسبة) أو None."""
    import difflib

    def score(i):
        cand = ""
        for x, _, _ in heard[i:]:
            cand += x
            if len(cand) >= len(head):
                break
        return round(difflib.SequenceMatcher(None, head, cand[:len(head) + 3], autojunk=False).ratio(), 2)

    best = None
    for i, (w, a, _) in enumerate(heard):
        if a <= after or not w:
            continue
        r = score(i)
        if r >= 0.75:
            # الكلمة اللي قبل الآية ممكن تعطي تطابق كافي هي كمان («مستقيم أم حسبتم») → منختار الأحسن من الجيران
            near = [j for j in range(i, len(heard)) if heard[j][0]][:6]  # أول ٦ كلمات مش فاضية («لا يخلف الميعاد إن الذين» ٣:١٠)
            # الكلمة اللي منبلّش منها لازم تشبه أول الآية نفسها («مستقيم» مش «أم حسبتم»)، ومن هدول منختار الأبكر
            # اللي تطابقه قريب من الأحسن («يا أهل الكتاب لم…» بيعطي تطابق أعلى شوي إذا بدينا من «لم»)
            starts = [j for j in near if difflib.SequenceMatcher(None, heard[j][0], head[:len(heard[j][0]) + 1]).ratio() >= 0.6]
            top = max(score(j) for j in (starts or near))
            i = next(j for j in (starts or near) if score(j) >= top - 0.08)
            r, a = score(i), word_start(heard, i)
            prev_end = heard[i - 1][2] if i else a
            return (a - min(0.3, max(0.0, a - prev_end) / 2), r)
        if not best or r > best[1]:
            best = (a, r)
    return best


def mq_plan(read, s, start, end, basmala):
    """(ملف السورة الكامل، من، لـ، [مدة كل عنصر]) — العناصر: البسملة (إذا basmala) وبعدها الآيات.
    كل آية من بدايتها لبداية اللي بعدها، فمجموع المدد = المقطع المتواصل [من، لـ] بالظبط."""
    full = fetch(f"https://cdn.mp3quran.net/audio/{MP3QURAN[read]}/{s:03d}.mp3", CACHE / f"mq{read}_{s}.mp3")
    tf = CACHE / f"mq{read}_{s}.json"
    if not tf.exists():
        tf.write_text(json.dumps(asr_timing(full, s)) if read in ASR_TIMING else
                      requests.get(f"https://www.mp3quran.net/api/v3/ayat_timing?surah={s}&read={read}",
                                   headers={"User-Agent": "Mozilla/5.0"}, timeout=60).text, encoding="utf-8")
    st = {x["ayah"]: x["start_time"] / 1000 for x in json.loads(tf.read_text(encoding="utf-8")) if x["ayah"] > 0}
    if sorted(st) != list(range(1, len(st) + 1)) or any(st[n] >= st[n + 1] for n in range(1, len(st))):
        raise RuntimeError(f"توقيت آيات سورة {s} مش سليم")
    a = 0.0 if start == 1 else st[start]  # من أول السورة: اللي قبل أول آية (بسملة/استعاذة) معها
    b = st.get(end + 1) or mp3_seconds(full)
    hf = full.with_name(full.stem + "_heard.json")  # اللي انسمع من التسجيل (للقرّاء اللي منطلّع توقيتهم)
    if basmala and hf.exists():  # منسمع: التسجيل بيبدا بالبسملة؟ (أدق من الحزر بالتوقيت — النساء طلعت بسملتين)
        head = "".join(w for w, a, _ in json.loads(hf.read_text(encoding="utf-8")) if a < st[1] + 3)
        import difflib  # تسامح بحرف أو حرفين لو السماع غلط بكلمة
        sk = skeleton(BASMALA)
        basmala = sum(b.size for b in difflib.SequenceMatcher(None, sk, head, autojunk=False)
                      .get_matching_blocks()) >= 0.75 * len(sk)
    else:  # بعض التسجيلات بتبدا بالآية الأولى بلا بسملة (ياسر الدوسري)
        basmala = basmala and st[1] >= 1.0
    points = [a] + ([st[1]] if basmala else []) + [st[n] for n in range(start + 1, end + 1)] + [b]
    return full, a, b, [y - x for x, y in zip(points, points[1:])], basmala


def mq_basmala(read):
    """البسملة بصوت نفس القارئ (الآية ١ من فاتحته) — للتسجيلات اللي بتبدا بلا بسملة."""
    out = CACHE / f"mq{read}_basmala.flac"
    if not out.exists():
        full, a, b, _, _ = mq_plan(read, 1, 1, 1, False)
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{a:.3f}", "-i", str(full), "-t", f"{b - a:.3f}",
                        "-vn", "-c:a", "flac", str(out)], check=True, creationflags=NO_WINDOW)
    return out


def mq_wav(full, a, b, wav):
    """المقطع [من، لـ] من السورة بفكّة وحدة (بلا قصّ بالنص) + تلاشي بالآخر وسكتة END_PAD."""
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{a:.3f}", "-i", str(full), "-t", f"{b - a:.3f}",
                    "-vn", "-af", f"afade=t=in:d=0.03,areverse,afade=t=in:d=0.3,areverse,apad=pad_dur={END_PAD}",
                    "-ar", "44100", "-ac", "2", str(wav)], check=True, creationflags=NO_WINDOW)
    return wav


def ayah_audio(rec_id, key):
    """صوت الآية + توقيت كل كلمة [(رقم الكلمة من 0، بداية، نهاية) بالثواني] من Quran.com."""
    f = CACHE / f"qc{rec_id}_{key.replace(':', '_')}"
    meta = f.with_suffix(".json")
    if not meta.exists():
        d = requests.get(f"https://api.quran.com/api/v4/recitations/{rec_id}/by_ayah/{key}?fields=segments",
                         timeout=60).json()["audio_files"][0]
        meta.write_text(json.dumps(d), encoding="utf-8")
    d = json.loads(meta.read_text(encoding="utf-8"))
    url = d["url"]
    url = "https:" + url if url.startswith("//") else url if url.startswith("http") else "https://verses.quran.com/" + url
    segs = []
    for sg in d.get("segments") or []:
        sg = [int(x) for x in sg]
        if len(sg) >= 4:
            segs.append((sg[1] - 1, sg[2] / 1000, sg[3] / 1000))
        elif len(sg) == 3:
            segs.append((sg[0] - 1, sg[1] / 1000, sg[2] / 1000))
    ea = f.with_name(f.name + "_ea.mp3")
    if ea.exists():  # الآية أصلها مقطوعة بـQuran.com وصار عنا بديلها الكامل
        return ea, segs
    try:
        return fetch(url, f.with_suffix(".mp3")), segs
    except RuntimeError:
        # ملف Quran.com نفسه مقطوع بالمصدر (متل ١٤:٢٢ للعفاسي) → نفس التلاوة كاملة من everyayah،
        # وبنتأكد إنها نفس التسجيل: لازم تنتهي بعد آخر كلمة بالتوقيت بشوي، مش أقصر ولا أطول بكتير
        folder = EVERYAYAH.get(rec_id)
        if not folder:
            raise
        s, n = (int(x) for x in key.split(":"))
        alt = fetch(f"https://everyayah.com/data/{folder}/{s:03d}{n:03d}.mp3", ea)
        last = max((e for _, _, e in segs), default=0)
        if not last - 0.3 <= mp3_seconds(alt) <= last + 3:
            alt.unlink(missing_ok=True)
            raise RuntimeError(f"صوت الآية {key} مقطوع بالمصدر، والنسخة البديلة مش نفس التسجيل")
        return alt, segs


def mp3_seconds(path):
    o = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       errors="ignore", creationflags=NO_WINDOW).stderr
    if "Estimating duration from bitrate" in o:  # المدة براسه تقديرية (المعيقلي ٧٦: ٧:٢٨ وهي ٥:٠٠) → منفكّه ومنعدّ
        o = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path), "-vn", "-f", "null", "-"], capture_output=True,
                           text=True, errors="ignore", creationflags=NO_WINDOW).stderr
        m = re.findall(r"time=(\d+):(\d+):([\d.]+)", o)[-1]
        return int(m[0]) * 3600 + int(m[1]) * 60 + float(m[2])
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", o)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


# نفس تلاوات Quran.com على everyayah.com (بديل إذا ملف آية مقطوع بالمصدر)
EVERYAYAH = {7: "Alafasy_128kbps", 2: "Abdul_Basit_Murattal_192kbps", 1: "Abdul_Basit_Mujawwad_128kbps",
             9: "Minshawy_Murattal_128kbps", 8: "Minshawy_Mujawwad_192kbps", 6: "Husary_128kbps",
             3: "Abdurrahmaan_As-Sudais_192kbps", 10: "Saood_ash-Shuraym_128kbps",
             4: "Abu_Bakr_Ash-Shaatree_128kbps", 5: "Hani_Rifai_192kbps", 11: "Mohammad_al_Tablaway_128kbps"}


def schedule(groups, segs, n_words, dur):
    """متى يبيّن كل جزء: بنمشي على كلمات القارئ بالترتيب؛ أول ما يقرأ كلمة من جزء تاني
    منقلب عليه (ولو رجع يعيد كلمات من جزء قبل، منرجع معه). بترجع [(رقم الجزء، بداية)]
    أو None إذا التوقيت ناقص/مش مطابق للنص — وقتها منعرض الآية كاملة بدون تقسيم."""
    if not segs or max(w for w, _, _ in segs) >= n_words or max(e for _, _, e in segs) > dur + 0.5:
        return None
    page_of = {w: g for g, ws in enumerate(groups) for w in ws}
    runs = []
    for w, st, _ in sorted(segs, key=lambda x: x[1]):
        g = page_of[w]
        if not runs or runs[-1][0] != g:
            runs.append((g, st))
    if {g for g, _ in runs} != set(range(len(groups))):
        return None
    runs[0] = (runs[0][0], 0.0)
    return runs


def verified(surah, start, end):
    """نص الآيات من Quran.com (رسم المصحف المدني) بعد ما نطابقه حرفاً حرفاً مع alquran.cloud (Tanzil).
    بترجع (معلومات السورة، {"س:آ": النص}) أو بترفع ValueError إذا في أي اختلاف."""
    get = lambda url: requests.get(url, timeout=60).json()
    if not 1 <= surah <= 114:
        raise ValueError(f"ما في سورة رقمها {surah} — السور من ١ لـ ١١٤")
    ch = get(f"https://api.quran.com/api/v4/chapters/{surah}")["chapter"]
    if not 1 <= start <= end <= ch["verses_count"]:
        raise ValueError(f"سورة {ch['name_arabic']} فيها {ch['verses_count']} آية بس")
    main_txt = {v["verse_key"]: v["text_uthmani"] for v in
                get(f"https://api.quran.com/api/v4/quran/verses/uthmani?chapter_number={surah}")["verses"]}
    check = get(f"https://api.alquran.cloud/v1/surah/{surah}/quran-uthmani")["data"]["ayahs"]
    for n in range(start, end + 1):
        key, other = f"{surah}:{n}", check[n - 1]["text"].lstrip("﻿")
        if n == 1 and surah != 1 and skeleton(" ".join(other.split()[:4])) == "بسماللهالرحمنالرحيم":
            other = " ".join(other.split()[4:])  # المصدر الثاني بيلصق البسملة بأول آية
        if skeleton(main_txt[key]) != skeleton(other) and key not in SPELLING_VARIANTS:
            raise ValueError(f"نص الآية {key} مختلف بين المصدرين")
    return ch, main_txt


def out_path(surah, start, end, count, reciter, wide=False, ayah=False):
    full = start == 1 and end == count
    return OUT / (f"surah{surah}_{'full' if full else f'{start}-{end}'}_{reciter}{'_ayah' if ayah else ''}"
                  f"{'_wide' if wide else ''}.mp4")


def make(surah, start, end, reciter="alafasy", handle="@your_account", channel="القرآن الكريم", log=print, wide=False,
         ayah=False):
    """ayah=True: الطريقة القديمة آية آية (Quran.com) للقرّاء اللي إلهم ياها؛ الباقي بيضلّ متواصل."""
    CACHE.mkdir(exist_ok=True); OUT.mkdir(exist_ok=True); BGS.mkdir(exist_ok=True)
    rec_id, reciter_ar = RECITERS[reciter]
    ayah = ayah and reciter in AYAH_IDS
    if ayah:
        rec_id = AYAH_IDS[reciter]

    get = lambda url: requests.get(url, timeout=60).json()
    log("عم جيب الآيات والصوت...")
    ch, main_txt = verified(surah, start, end)
    log(f"✓ تحققت من {end - start + 1} آية حرفاً حرفاً مع مصدر ثاني")

    # (النص، ملف الصوت، رقم الآية أو None للبسملة، ملاحظة، توقيت الكلمات)
    items = []
    keys = ([("1:1", None)] if start == 1 and surah not in (1, 9) else []) + \
           [(f"{surah}:{n}", n) for n in range(start, end + 1)]
    texts = dict(main_txt)
    if keys[0][0] == "1:1" and "1:1" not in texts:
        texts["1:1"] = get("https://api.quran.com/api/v4/quran/verses/uthmani?verse_key=1:1")["verses"][0]["text_uthmani"]
    mq = mq_plan(int(rec_id[2:]), surah, start, end, keys[0][1] is None) if str(rec_id).startswith("mq") else None
    bas = mq and keys[0][1] is None and not mq[4] and mq_basmala(int(rec_id[2:]))  # تسجيل بلا بسملة
    for key, n in keys:
        mp3, segs = (None, []) if mq else ayah_audio(rec_id, key)
        items.append((texts[key], mp3, n, "", segs))

    # ملفات الشغل (WAV السورة كلها + صور الآيات، ممكن نص غيغا) بتنمسح بعد التركيب
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        log("عم ارسم الآيات...")
        frame = frame_png(f"سورة {ch['name_arabic']}", f"بصوت القارئ {reciter_ar}", handle, channel, work, wide=wide)
        starts = {}
        bas_wav = work / "basmala.wav"
        durs = mq and (([to_wav(bas, bas_wav, 0.3)] if bas else []) + mq[3])
        slides, wavs, total = build_slides(items, work, ayah_marks=True, wide=wide, log=log, starts=starts,
                                           durs=durs)
        if mq:  # صوت السورة كامل ملف واحد متواصل (وقبله البسملة إذا انضافت)
            wavs = ([bas_wav] if bas else []) + [mq_wav(*mq[:3], work / "surah.wav")]
        out = out_path(surah, start, end, ch["verses_count"], reciter, wide, ayah)
        compose(frame, slides, wavs, total, out, log, wide=wide)
    log("عم اكتب العنوان والوصف وصورة الغلاف...")
    write_meta(out, ch, start, end, reciter, starts, wide, handle=handle, channel=channel)
    # العرضي (يوتيوب/فيسبوك) ما بيمنع نفس الآيات من فيديوهات تيكتوك العشوائية
    remember([surah, start, end, reciter] + (["wide"] if wide else []))
    log(f"تم ✓ {out.name}")
    return out


def fmt_time(sec):
    sec = int(sec)
    h, m, s_ = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s_:02d}" if h else f"{m:02d}:{s_:02d}"


def write_meta(video, ch, start, end, reciter, starts, wide, handle="@your_account", channel="القرآن الكريم"):
    """جنب الفيديو: ملف .txt فيه العنوان والوصف لكل منصة (مع أقسام يوتيوب)، وللعرضي صورة غلاف."""
    name, en = ch["name_arabic"], ch["name_simple"]
    reciter_ar = RECITERS[reciter][1]
    short = reciter_ar.replace(" (مجوّد)", "").split()[-1]
    full = start == 1 and end == ch["verses_count"]
    rng = "كاملة" if full else f"الآيات {ar_num(start)}–{ar_num(end)}"
    tags = (f"#سورة_{name.replace(' ', '_')} #قرآن_كريم #{short} #تلاوة_خاشعة #قرآن "
            f"#Quran #Surah{en.replace(' ', '').replace('-', '')}")
    footer = (f"قناة {channel}: قرآن، أذكار، وأدعية من المصادر الموثوقة.\n"
              "🔔 اشترك في القناة وفعّل الجرس ليصلك كل جديد\n"
              "📤 شارك الفيديو، فالدال على الخير كفاعله\n"
              "🤲 لا تنسونا من صالح دعائكم" + (f"\n\n{handle}" if handle else ""))

    # أقسام يوتيوب: بداية كل ركوع (لازم ٣ أقسام عالأقل، وأول واحد 00:00)
    chapters = []
    rows = [r for r in quran_index() if r[0] == ch["id"] and start <= r[1] <= end]
    firsts, seen = [], set()
    for _, n, ruku, _ in rows:
        if ruku not in seen:
            seen.add(ruku); firsts.append(n)
    if len(firsts) >= 3:
        bounds = firsts + [end + 1]
        for i, n in enumerate(firsts):
            t = 0 if i == 0 else starts[n]
            chapters.append(f"{fmt_time(t)} الآيات {ar_num(n)} – {ar_num(bounds[i + 1] - 1)}")

    yt_title = f"سورة {name} {rng} | {reciter_ar} | تلاوة خاشعة مع الآيات Surah {en}"
    yt_desc = (f"سورة {name} {rng} بصوت الشيخ {reciter_ar}، مع عرض الآيات بالرسم العثماني "
               "متزامنة مع التلاوة كلمة بكلمة.\n\n"
               + ("⏱️ أقسام السورة:\n" + "\n".join(chapters) + "\n\n" if chapters else "")
               + "📖 نص الآيات من المصحف (رواية حفص عن عاصم)، والتلاوة من Quran.com\n\n"
               + footer + "\n\n" + tags)
    short_caption = (f"سورة {name} ({rng}) 🤍 بصوت {reciter_ar}\n"
                     "تابعنا لآيات وأذكار كل يوم 🌙 ولا تنسونا من دعائكم 🤲\n\n"
                     f"#قرآن #تلاوة_خاشعة #سورة_{name.replace(' ', '_')} #راحة_نفسية #اسلام")
    text = ("════════ يوتيوب ════════\n"
            f"العنوان:\n{yt_title}\n\nالوصف:\n{yt_desc}\n\n")
    if not wide:
        text += ("════════ تيكتوك / إنستا / فيسبوك ════════\n" + short_caption + "\n")
    video.with_suffix(".txt").write_text(text, encoding="utf-8")
    if wide:
        thumbnail(video.with_name(video.stem + "_غلاف.png"), name, rng, reciter_ar, handle=handle, channel=channel)


def thumbnail(out, name, rng, reciter_ar, handle="@your_account", channel="القرآن الكريم"):
    """صورة غلاف يوتيوب 1280×720 بنفس ستايل القناة."""
    bg = scene_bg(True).as_uri()
    brand = " | ".join(x for x in (channel, handle) if x)
    return render(
        f'<img class="bg" src="{bg}"><div class="v"></div>'
        f'<div class="t">سورة {html.escape(name)}</div>'
        f'<div class="r">{html.escape(rng)}</div>'
        f'<div class="q">بصوت {html.escape(reciter_ar)}</div>'
        + (f'<div class="h">{html.escape(brand)}</div>' if brand else ""),
        ".bg{position:absolute;left:-40px;top:-30px;width:1360px;height:765px;object-fit:cover}"
        ".v{position:absolute;inset:0;background:radial-gradient(ellipse 700px 330px at 50% 46%,rgba(0,0,0,.45),rgba(0,0,0,0) 75%)}"
        ".t,.r,.q,.h{position:absolute;left:0;right:0;text-align:center}"
        ".t{top:150px;font:700 170px 'Aref Ruqaa',serif;color:#f3dfa6;text-shadow:0 6px 18px rgba(0,0,0,.8);line-height:1.2}"
        ".r{top:395px;font:700 64px 'Amiri',serif;color:#fffaf0;text-shadow:0 4px 12px #000}"
        ".q{top:490px;font:700 44px 'Amiri',serif;color:#bfe3dc;text-shadow:0 3px 10px #000}"
        ".h{bottom:22px;font:700 26px sans-serif;color:#ffffffcc;direction:ltr;text-shadow:0 2px 6px #000}",
        out, 1280, 720, transparent=False)


def remember(entry):
    done = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    HISTORY.write_text(json.dumps(done + [entry], ensure_ascii=False), encoding="utf-8")


def history():
    return json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []


def frame_png(title, subtitle, handle, channel, work, title_size=80, wide=False):
    """الإطار الثابت: العنوان فوق، والقارئ واسم القناة تحت."""
    brand = " | ".join(x for x in (channel, handle) if x)
    if wide:
        return render(
            f'<div class="t">{html.escape(title)}</div><div class="b">{html.escape(subtitle)}</div>'
            + (f'<div class="h">{html.escape(brand)}</div>' if brand else ""),
            ".t,.b,.h{position:absolute;left:60px;right:60px;text-align:center;color:#f3dfa6}"
            ".t{top:34px;font:700 62px 'Aref Ruqaa',serif}"
            ".b{bottom:62px;font:700 34px 'Amiri',serif;color:#bfe3dc;text-shadow:0 2px 8px #000}"
            ".h{bottom:22px;font:700 24px sans-serif;color:#ffffffaa;direction:ltr}",
            work / "frame.png", WW, WH)
    return render(
        f'<div class="t">{html.escape(title)}</div>'
        f'<div class="b">{html.escape(subtitle)}</div>'
        + (f'<div class="h">{html.escape(brand)}</div>' if brand else ""),
        ".t,.b,.h{position:absolute;left:40px;right:40px;text-align:center;color:#f3dfa6}"
        f".t{{top:600px;font:700 {title_size}px 'Aref Ruqaa',serif}}"
        ".b{bottom:330px;font:700 42px 'Amiri',serif;color:#bfe3dc}"
        ".h{bottom:260px;font:700 34px sans-serif;color:#ffffffaa;direction:ltr}",
        work / "frame.png")


def text_png(inner_html, out, font="'Amiri Quran',serif", note="", wide=False):
    """صورة شفافة للنص بالنص، والخط بيصغر لحاله لحتى ينعرض كامل جوّا المربع."""
    if wide:
        return render(
            f'<div class="box"><div class="a">{inner_html}</div></div>'
            + (f'<div class="note">{html.escape(note)}</div>' if note else "")
            + "<script>document.fonts.ready.then(()=>{const b=document.querySelector('.box'),"
            "a=document.querySelector('.a');let s=80;a.style.fontSize=s+'px';"
            "while(a.scrollHeight>b.clientHeight&&s>20){s-=2;a.style.fontSize=s+'px'}})</script>",
            f".box{{position:absolute;top:140px;bottom:{220 if note else 150}px;left:150px;right:150px;display:flex;"
            "align-items:center;justify-content:center}"
            f".a{{text-align:center;font-family:{font};line-height:2;"
            "color:#fffaf0;text-shadow:0 3px 14px rgba(0,0,0,.9)}.n{color:#f3dfa6}"
            ".note{position:absolute;left:150px;right:150px;bottom:150px;text-align:center;line-height:1.5;"
            "font:700 30px 'Amiri',serif;color:#f3dfa6;text-shadow:0 2px 8px rgba(0,0,0,.8)}",
            out, WW, WH)
    return render(
        f'<div class="box"><div class="a">{inner_html}</div></div>'
        + (f'<div class="note">{html.escape(note)}</div>' if note else "")
        + "<script>document.fonts.ready.then(()=>{const b=document.querySelector('.box'),"
        "a=document.querySelector('.a');let s=92;a.style.fontSize=s+'px';"
        "while(a.scrollHeight>b.clientHeight&&s>20){s-=2;a.style.fontSize=s+'px'}})</script>",
        f".box{{position:absolute;top:720px;bottom:{560 if note else 400}px;left:80px;right:80px;display:flex;"
        "align-items:center;justify-content:center}"
        f".a{{text-align:center;font-family:{font};line-height:2;"
        "color:#fffaf0;text-shadow:0 3px 14px rgba(0,0,0,.85)}.n{color:#f3dfa6}"
        ".note{position:absolute;left:90px;right:90px;bottom:420px;text-align:center;line-height:1.5;"
        "font:700 32px 'Amiri',serif;color:#f3dfa6;text-shadow:0 2px 8px rgba(0,0,0,.8)}",
        out)


def build_slides(items, work, ayah_marks=False, font="'Amiri Quran',serif", wide=False, log=print, starts=None,
                 durs=None):
    """items: [(النص، ملف الصوت، رقم الآية/None، ملاحظة، توقيت الكلمات/None)]
    → شرائح متزامنة مع الصوت. بدون توقيت كلمات: النص كامل على الشاشة طول مدة صوته.
    durs: مدد جاهزة (صوت السورة متواصل بملف واحد) — وقتها ما في ملفات صوت للآيات."""
    slides, wavs, t0 = [], [], 0.0  # slides: (png, بداية, مدة)
    for i, (text, mp3, n, note, segs) in enumerate(items):
        if starts is not None:
            starts[n] = t0  # بداية الآية n بالفيديو (None = البسملة)
        last = i == len(items) - 1
        if durs:
            dur = durs[i] + (END_PAD if last else 0)
        else:
            wav = work / f"a{i}.wav"
            dur = to_wav(mp3, wav, 0.6 if last else 0.35)
            wavs.append(wav)
        words = words_of(text)
        if len(items) > 20 and i % 10 == 0:
            log(f"عم ارسم الآيات... {i}/{len(items)}")
        groups = pages(words, PAGE_CHARS_WIDE if wide else PAGE_CHARS) if segs or durs else [list(range(len(words)))]
        if durs and len(groups) > 1:  # بلا توقيت كلمات: الآية الطويلة بتتقسم على وقتها حسب طول كل جزء
            size = [sum(len(words[w]) for w in g) for g in groups]
            runs = [(g, durs[i] * sum(size[:g]) / sum(size)) for g in range(len(groups))]
        else:
            runs = schedule(groups, segs, len(words), dur) if len(groups) > 1 else None
        if runs is None:
            groups, runs = [list(range(len(words)))], [(0, 0.0)]
        pngs = {}
        for r, (g, st) in enumerate(runs):
            if g not in pngs:
                last = g == len(groups) - 1
                mark = f' <span class="n">﴿{ar_num(n)}﴾</span>' if ayah_marks and n and last else ""
                body = html.escape(" ".join(words[w] for w in groups[g])) + mark
                pngs[g] = text_png(body, work / f"a{i}_{g}.png", font, note if last else "", wide=wide)
            end_t = runs[r + 1][1] if r + 1 < len(runs) else dur
            slides.append((pngs[g], t0 + st, end_t - st))
        t0 += dur
    return slides, wavs, t0


def slide_entries(png, d, chunk=4.0):
    """شريحة بملف concat، مقسومة لقطع قصيرة: فلتر fps بيولّد إطارات الشريحة كلها دفعة وحدة بالذاكرة،
    فشريحة طويلة (دقيقة ونص) لحالها بتاكل عشرات الجيجات وبتوقّع ffmpeg. مجموع القطع = d بالضبط."""
    d, n = round(d, 3), max(1, int(d // chunk) + (d % chunk > 0))
    part = round(d / n, 3)
    return "".join(f"file '{Path(png).as_posix()}'\nduration {part if i < n - 1 else round(d - part * (n - 1), 3):.3f}\n"
                   for i in range(n))


def compose(frame, slides, wavs, total, out, log=print, wide=False):
    """يركّب الخلفية المتحركة + الإطار + الشرائح + الصوت بفيديو MP4 (طولي أو عرضي)."""
    w, h = (WW, WH) if wide else (W, H)
    lst = Path(frame).parent / "list.txt"
    lst.write_text("".join(f"file '{w.as_posix()}'\n" for w in wavs), encoding="utf-8")

    videos = list(BGS.glob("*.mp4"))
    if videos:
        bg_in = ["-stream_loop", "-1", "-i", str(random.choice(videos))]
        bg = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
              f"fps={FPS},eq=brightness=-0.12:saturation=0.85[bg]")
    else:
        bg_in = ["-loop", "1", "-framerate", str(FPS), "-i", str(scene_bg(wide))]
        # حركة بطيئة للخلفية (الصورة أكبر من الإطار بشوي)
        mx, my = (96, 54) if wide else (60, 107)
        bg = f"[0:v]crop={w}:{h}:x='{mx}+{mx}*sin(t/9)':y='{my}+{my}*sin(t/13)',format=rgba[bg]"

    inputs = bg_in + ["-loop", "1", "-framerate", str(FPS), "-i", str(frame)]
    chain = [bg, "[bg][1:v]overlay=format=auto[v0]"]
    if len(slides) > 60:
        # فيديو طويل (سورة كاملة): الشرائح كلها بمدخل واحد متسلسل بدل مئات المدخلات
        # (بلا تلاشي — الشرائح متلاصقة وبتغطي الوقت كله بالضبط)
        sl = Path(frame).parent / "slides.txt"
        sl.write_text("".join(slide_entries(png, d) for png, _, d in slides)
                      + f"file '{Path(slides[-1][0]).as_posix()}'\n", encoding="utf-8")
        inputs += ["-f", "concat", "-safe", "0", "-i", str(sl)]
        chain += [f"[2:v]fps={FPS},format=rgba[txt]", "[v0][txt]overlay=eof_action=pass[v1]", "[v1]format=yuv420p[out]"]
        slides_inputs = 1
    else:
        slides_inputs = len(slides)
    for i, (png, st, d) in (enumerate(slides) if len(slides) <= 60 else []):
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", str(png)]
        f = min(0.35, d / 4)
        chain.append(f"[{i + 2}:v]format=rgba,fade=t=in:st=0:d={f}:alpha=1,"
                     f"fade=t=out:st={d - f:.3f}:d={f}:alpha=1,setpts=PTS-STARTPTS+{st:.3f}/TB[t{i}]")
        chain.append(f"[v{i}][t{i}]overlay=eof_action=pass:enable='between(t,{st:.3f},{st + d:.3f})'[v{i + 1}]")
    if len(slides) <= 60:
        chain.append(f"[v{len(slides)}]format=yuv420p[out]")

    inputs += ["-f", "concat", "-safe", "0", "-i", str(lst)]
    out.parent.mkdir(parents=True, exist_ok=True)
    log(f"عم اركّب الفيديو ({total:.0f} ثانية)...")
    r = subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *inputs,
                        "-filter_complex", ";".join(chain), "-map", "[out]", "-map", f"{slides_inputs + 2}:a",
                        "-t", f"{total:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast" if len(slides) <= 60 else "superfast",
                        "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode:
        raise RuntimeError("فشل تركيب الفيديو: " + r.stderr[-300:])


def quran_index(log=print):
    """فهرس القرآن: [سورة، آية، رقم الركوع، عدد الحروف] — بينجاب مرة وحدة وبيتخزّن."""
    f = CACHE / "index.json"
    if not f.exists():
        CACHE.mkdir(exist_ok=True)
        rows = []
        for ch in range(1, 115):
            log(f"عم جهّز فهرس القرآن (مرة وحدة بس)... {ch}/114")
            page = 1
            while page:
                d = requests.get(f"https://api.quran.com/api/v4/verses/by_chapter/{ch}?per_page=50&page={page}"
                                 "&fields=text_uthmani", timeout=60).json()
                rows += [[ch, v["verse_number"], v["ruku_number"], len(skeleton(v["text_uthmani"]))]
                         for v in d["verses"]]
                page = d["pagination"]["next_page"]
        f.write_text(json.dumps(rows), encoding="utf-8")
    return json.loads(f.read_text(encoding="utf-8"))


def pick_random(log=print):
    """يختار مقطع آيات عشوائي (٣٠–٦٠ ثانية تقريباً) ما انعمل قبل.
    المقطع بيبلش من أول ركوع (مقطع موضوعي بالمصحف) أو يكمّل من وين وقف اللي قبله."""
    done = set()
    for s_, a_, b_, *_ in (e for e in history() if isinstance(e[0], int) and "wide" not in e):
        done.update((s_, n) for n in range(a_, b_ + 1))
    chunks, cur = [], []
    rows = quran_index(log)
    for i, (s_, n, ruku, letters) in enumerate(rows):
        cur.append((s_, n, letters))
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        total = sum(x[2] for x in cur)
        # القرّاء بيقروا ~٢٫٥–٣٫٥ حرف بالثانية: ٩٠–١٧٠ حرف ≈ ٣٠–٦٥ ثانية
        if not nxt or nxt[0] != s_ or nxt[2] != ruku or total >= 90 or total + nxt[3] > 170:
            prev = chunks[-1] if chunks else None
            if total < 40 and prev and prev[0][0] == s_ and sum(x[2] for x in prev) + total <= 220:
                prev += cur  # بقية صغيرة بآخر الركوع: منلزقها باللي قبلها
            else:
                chunks.append(cur)
            cur = []
    # منتجاهل المقاطع الأطول من ~٨٠ ثانية (آيات طويلة كتير مثل آية الدَّين)
    fresh = [c for c in chunks if 35 <= sum(x[2] for x in c) <= 220
             and not any((s_, n) in done for s_, n, _ in c)]
    if not fresh:
        raise ValueError("خلصت كل الآيات! ما في شي جديد")
    c = random.choice(fresh)
    return c[0][0], c[0][1], c[-1][1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("surah", type=int)
    p.add_argument("start", type=int)
    p.add_argument("end", type=int)
    p.add_argument("--reciter", default="alafasy", choices=RECITERS)
    p.add_argument("--handle", default="@your_account")
    p.add_argument("--channel", default="القرآن الكريم")
    p.add_argument("--wide", action="store_true", help="فيديو عرضي 1920x1080 ليوتيوب/فيسبوك")
    a = p.parse_args()
    try:
        make(a.surah, a.start, a.end, a.reciter, a.handle, a.channel, wide=a.wide)
    except (ValueError, RuntimeError) as e:
        sys.exit(f"⚠ {e}")


if __name__ == "__main__":
    main()
