"""قصص الأنبياء: ملف نصي لكل حلقة (إنت بتكتب النص من الكتاب الموثوق)،
وصفحة قراءة سوداء للتسجيل فيها الآيات مكتوبة بخط المصحف، وفيديوهات الآيات للمونتاج.

صيغة ملف الحلقة:
    # سطر بيبلش بـ # ملاحظة لإلك، ما بينعرض
    المصدر: اسم الكتاب، الصفحة          ← بيطلع صغير ورمادي
    الدليل: رواه البخاري (٤٩٢٠)          ← نفس الشي، تحت الفقرة
    فقرة عادية...                        ← الكلام اللي بتقرأه
    [آية 12:4]   أو   [آية 12:4-6]      ← بتنعرض الآية من المصحف (بعد التحقق)
"""
import html, re, shutil
from pathlib import Path

import make_video as mv

STORIES = mv.ROOT / "stories"
# الأنبياء الـ٢٥ المذكورين بالقرآن، بالترتيب الزمني المشهور
PROPHETS = ["آدم", "إدريس", "نوح", "هود", "صالح", "إبراهيم", "لوط", "إسماعيل", "إسحاق", "يعقوب",
            "يوسف", "أيوب", "شعيب", "موسى", "هارون", "ذو الكفل", "داود", "سليمان", "إلياس", "اليسع",
            "يونس", "زكريا", "يحيى", "عيسى", "محمد ﷺ"]
AYAH = re.compile(r"^\[\s*آية\s+(\d+)\s*:\s*(\d+)(?:\s*-\s*(\d+))?\s*\]$")

TEMPLATE = """# حلقة جديدة — اكتب أو الصق النص من الكتاب الموثوق، واحفظ (Ctrl+S)
# الأسطر اللي بتبلش بـ # ملاحظات لإلك وما بتنعرض
# لعرض آية اكتب بسطر لحاله:  [آية 12:4]  أو لعدة آيات:  [آية 12:4-6]
المصدر: اسم الكتاب، الصفحة

اكتب هون أول فقرة...

[آية 12:4]

اكتب هون الفقرة التانية...
"""


def folder(prophet):
    f = STORIES / f"{PROPHETS.index(prophet) + 1:02d} {prophet}"
    f.mkdir(parents=True, exist_ok=True)
    return f


def episodes(prophet):
    num = lambda p: int(re.sub(r"\D", "", p.stem) or 0)
    return sorted(folder(prophet).glob("حلقة *.txt"), key=num)


def new_episode(prophet):
    p = folder(prophet) / f"حلقة {len(episodes(prophet)) + 1}.txt"
    p.write_text(TEMPLATE, encoding="utf-8")
    return p


def parse(path):
    """[(نوع، قيمة)]: ("text", فقرة) / ("source", نص) / ("ayah", (سورة، من، لـ))."""
    blocks, para = [], []
    flush = lambda: (blocks.append(("text", "\n".join(para))), para.clear()) if para else None
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("#"):
            continue
        m = AYAH.match(line)
        if not line or m or line.startswith(("المصدر", "الدليل")):
            flush()
        if m:
            s, a, b = int(m[1]), int(m[2]), int(m[3] or m[2])
            blocks.append(("ayah", (s, a, b)))
        elif line.startswith(("المصدر", "الدليل")):
            blocks.append(("source", line))
        elif line:
            para.append(line)
    flush()
    return blocks


def ayah_markers(path):
    return [v for k, v in parse(path) if k == "ayah"]


def reader_html(prophet, path, log=print):
    """صفحة قراءة سوداء بخط كبير، والآيات من المصحف بعد التحقق — بتنفتح بالمتصفح."""
    parts = []
    for kind, val in parse(path):
        if kind == "text":
            parts.append(f'<p>{html.escape(val)}</p>')
        elif kind == "source":
            parts.append(f'<p class="src">{html.escape(val)}</p>')
        else:
            s, a, b = val
            log(f"عم جيب وتحقق من سورة {s} آية {a}-{b}...")
            try:
                ch, txt = mv.verified(s, a, b)
                ayat = " ".join(f'{txt[f"{s}:{n}"]} <span class="n">﴿{mv.ar_num(n)}﴾</span>' for n in range(a, b + 1))
                ref = f"سورة {ch['name_arabic']} {mv.ar_num(a)}" + (f"–{mv.ar_num(b)}" if b > a else "")
                parts.append(f'<div class="ayah"><div class="q">{ayat}</div><div class="ref">{ref}</div></div>')
            except Exception as e:
                parts.append(f'<div class="err">⚠ [آية {s}:{a}-{b}] ما قدرت اعرضها: {html.escape(str(e))}</div>')
    title = f"قصة {prophet} — {Path(path).stem}"
    page = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
{mv.FONTS}
<style>
  :root{{--size:46px}}
  html,body{{margin:0;background:#000;color:#f5f5f5}}
  body{{font-family:'Amiri',serif;font-size:var(--size);line-height:2;padding:30vh 9vw 70vh}}
  h1{{font-family:'Aref Ruqaa',serif;color:#f3dfa6;text-align:center;font-size:1.3em;margin:0 0 1em}}
  p{{margin:0 0 1.1em;white-space:pre-line}}
  .src{{color:#8a8a8a;font-size:.55em}}
  .ayah{{border:2px solid #c9a24e;border-radius:18px;padding:.4em .8em;margin:0 0 1.2em;background:#0d0a02}}
  .q{{font-family:'Amiri Quran',serif;color:#f3dfa6;text-align:center;line-height:2.2}}
  .n{{color:#c9a24e}} .ref{{text-align:center;color:#c9a24e;font-size:.5em}}
  .err{{color:#ff8a80;font-size:.6em}}
  .bar{{position:fixed;top:0;left:0;right:0;background:#111c;color:#999;font:15px sans-serif;
        padding:8px 14px;direction:rtl;text-align:center;transition:opacity .4s}}
  .line{{position:fixed;top:30vh;left:0;width:1.2vw;height:4px;background:#c9a24e}}
</style></head><body>
<div class="bar" id="bar">مسافة = تشغيل/إيقاف التمرير · ↑ ↓ = السرعة · + − = حجم الخط · F11 = شاشة كاملة · العجلة = تمرير يدوي</div>
<div class="line"></div>
<h1>{html.escape(title)}</h1>
{''.join(parts)}
<script>
  let run=false, speed=1.0, size=46, acc=0, last=null;
  const bar=document.getElementById('bar');
  const show=t=>{{bar.textContent=t; bar.style.opacity=1; clearTimeout(window._h); window._h=setTimeout(()=>bar.style.opacity=.25,1800)}};
  function tick(ts){{ if(last!==null && run){{ acc+=speed*(ts-last)/16; const d=Math.floor(acc); if(d){{scrollBy(0,d); acc-=d}} }} last=ts; requestAnimationFrame(tick) }}
  requestAnimationFrame(tick);
  addEventListener('keydown',e=>{{
    if(e.code==='Space'){{run=!run; e.preventDefault(); show(run?'▶ تمرير تلقائي':'⏸ متوقف')}}
    if(e.key==='ArrowUp'){{speed=Math.min(6,speed+.25); e.preventDefault(); show('السرعة '+speed.toFixed(2))}}
    if(e.key==='ArrowDown'){{speed=Math.max(.25,speed-.25); e.preventDefault(); show('السرعة '+speed.toFixed(2))}}
    if(e.key==='+'||e.key==='='){{size+=4; document.documentElement.style.setProperty('--size',size+'px'); show('الخط '+size)}}
    if(e.key==='-'){{size=Math.max(24,size-4); document.documentElement.style.setProperty('--size',size+'px'); show('الخط '+size)}}
  }});
  setTimeout(()=>bar.style.opacity=.25,4000);
</script></body></html>"""
    out = mv.CACHE / "reader.html"
    mv.CACHE.mkdir(exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


def ayah_videos(prophet, path, reciter, log=print):
    """فيديو لكل [آية] بالحلقة (نفس ستايل القناة) بمجلد الحلقة — جاهزين للمونتاج."""
    marks = ayah_markers(path)
    if not marks:
        raise ValueError("ما في ولا [آية ...] بهالحلقة")
    dest = mv.OUT / "stories" / folder(prophet).name / Path(path).stem
    dest.mkdir(parents=True, exist_ok=True)
    for i, (s, a, b) in enumerate(marks, 1):
        log(f"آية {i} من {len(marks)}: سورة {s} ({a}-{b})")
        v = mv.make(s, a, b, reciter, log=log)
        shutil.copy(v, dest / f"{i:02d} - سورة {s} آية {a}-{b}.mp4")
    return dest
