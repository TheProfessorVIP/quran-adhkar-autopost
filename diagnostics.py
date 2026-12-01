"""الفاحص الذكي الشامل للجهاز والبيئة والجدولة وكشف الأخطاء (Smart Device & Schedule Doctor)."""
import datetime as dt
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from publishers import _find_browser_exe
from scheduler_daemon import DAEMON_LOG, HEARTBEAT_FILE, daemon_status, load_daily_state
from settings import LOGS_DIR, PROFILE_DIR, load_config, load_publish_log


def run_smart_diagnostics(root_window=None) -> tuple[bool, str]:
    """يفحص الجهاز بالكامل (النظام، بايثون، المكتبات، المتصفح، جلسة الدخول، المؤقّت، الإنترنت، والأخطاء) ويعيد تقريراً ذكياً واضحاً."""
    cfg = load_config()
    report = []
    problems = []

    now = dt.datetime.now()
    ampm = "صباحاً" if now.hour < 12 else "مساءً/عصراً"
    h12 = now.hour % 12 or 12
    report.append(f"🕒 ساعة الجهاز الآن: {now.strftime('%H:%M:%S')} بنظام ٢٤ ساعة ({h12}:{now.strftime('%M')} {ampm})")

    # 1. النظام والشاشة
    win_ver = f"Windows {platform.release()} ({platform.machine()})"
    scr_info = ""
    if root_window is not None:
        try:
            sw, sh = root_window.winfo_screenwidth(), root_window.winfo_screenheight()
            scr_info = f" | أبعاد الشاشة: {sw}×{sh}"
        except Exception:
            pass
    report.append(f"💻 الجهاز: {win_ver}{scr_info} | لغة النظام: {os.environ.get('LANG', 'Windows Default')}")

    # 2. بايثون والمكتبات الأساسية (ومكتشف تعدد إصدارات بايثون)
    py_ver = sys.version.split()[0]
    try:
        from py_resolver import discover_python_executables
        all_pys = discover_python_executables()
        pys_info = f" (مكتشف عالجهاز {len(all_pys)} إصدار بايثون — يعمل الآن عبر: {sys.executable})"
    except Exception:
        pys_info = f" ({sys.executable})"

    missing_pkgs = []
    for pkg, mod in (("requests", "requests"), ("imageio-ffmpeg", "imageio_ffmpeg"), ("playwright", "playwright")):
        try:
            __import__(mod)
        except Exception:
            missing_pkgs.append(pkg)

    if missing_pkgs:
        problems.append(f"❌ مكتبات ناقصة: {', '.join(missing_pkgs)} ← شغّل ملف (تثبيت المتطلبات.bat).")
        report.append(f"❌ بايثون {py_ver}: ناقص ({', '.join(missing_pkgs)})")
    else:
        report.append(f"✅ بايثون ({py_ver}) والمكتبات ومحرك المونتاج جاهزة{pys_info}.")

    # 3. المتصفح (Chrome / Edge)
    try:
        b_exe = _find_browser_exe(cfg.get("browser", "chrome"))
        report.append(f"✅ المتصفح المكتشف: {Path(b_exe).name} ({b_exe})")
    except Exception as e:
        problems.append(f"❌ المتصفح غير موجود: {e}")
        report.append(f"❌ المتصفح: غير موجود!")

    # 4. جلسة تسجيل الدخول وقفل المتصفح
    if not PROFILE_DIR.exists() or not any(PROFILE_DIR.iterdir()):
        problems.append("⚠️ لم يتم تسجيل الدخول للمنصات بعد ← اضغط زر (🔑 تسجيل الدخول للمنصات) أو استورد الجلسة.")
        report.append("⚠️ جلسة الحسابات (browser_profile): فارغة (بحاجة لتسجيل دخول أو استيراد).")
    else:
        lock_file = PROFILE_DIR / "SingletonLock"
        # فحص إذا كان هناك متصفح مفتوح على نفس البروفايل قد يمنع النشر التلقائي
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        ps_chk = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' OR Name='msedge.exe'\" | "
             "Where-Object { $_.CommandLine -like '*quran-autopost*browser_profile*' } | Measure-Object | Select-Object -ExpandProperty Count"],
            capture_output=True, text=True, creationflags=no_win
        )
        open_cnt = int((ps_chk.stdout or "0").strip() or "0")
        if open_cnt > 0:
            problems.append(f"⚠️ توجد نافذة متصفح مخصصة مفتوحة حالياً ({open_cnt} عملية) ← أغلق نافذة تسجيل الدخول حتى لا تمنع النشر التلقائي!")
            report.append("⚠️ جلسة الحسابات: محفوظة، لكن نافذة المتصفح المخصص لا تزال مفتوحة!")
        else:
            report.append("✅ جلسة الحسابات (browser_profile): محفوظة وجاهزة وغير مقفولة.")

    # 5. المؤقّت الخلفي الدائم والنبض الحي
    running, pid = daemon_status()
    hb_txt = ""
    if HEARTBEAT_FILE.exists():
        try:
            hb = json.loads(HEARTBEAT_FILE.read_text(encoding="utf-8"))
            hb_txt = f" | آخر نبضة: {hb.get('alive_at', '?')} | القادم: {hb.get('next_summary', '—')}"
        except Exception:
            pass

    if running:
        report.append(f"✅ المؤقّت الذكي الخلفي: شغّال بنشاط (PID={pid}){hb_txt}")
    else:
        problems.append("⚠️ المؤقّت التلقائي الخلفي غير شغّال حالياً ← اضغط زر (💾 حفظ الإعدادات وتفعيل الجدولة) لتشغيله فوراً.")
        report.append("⚠️ المؤقّت الذكي الخلفي: متوقف حالياً.")

    # 5b. فحص التشغيل التلقائي بعد إعادة تشغيل اللابتوب (Auto-Boot)
    try:
        from auto_pipeline import is_autostart_registered
        if is_autostart_registered():
            report.append("✅ التشغيل التلقائي بعد إعادة تشغيل اللابتوب: مفعّل في سجل ويندوز (يعمل تلقائياً وينتظر الـ Wi-Fi).")
        else:
            report.append("ℹ️ التشغيل التلقائي بعد إعادة تشغيل اللابتوب: غير مفعّل بعد (يُفعّل عند ضغط حفظ الإعدادات).")
    except Exception:
        pass

    # 6. فحص الاتصال بالإنترنت ومصدر القرآن
    try:
        import requests
        r = requests.get("https://api.quran.com/api/v4/chapters/1", timeout=6)
        if r.status_code == 200:
            report.append("✅ الاتصال بالإنترنت وخادم القرآن الكريم: ممتاز.")
        else:
            problems.append(f"⚠️ خادم القرآن أعاد رمز {r.status_code}.")
    except Exception:
        problems.append("❌ لا يوجد اتصال بالإنترنت حالياً على هذا الجهاز!")
        report.append("❌ الاتصال بالإنترنت: مقطوع!")

    # 7. فحص حالة مواعيد اليوم وآخر الأخطاء المسجلة
    today = now.strftime("%Y-%m-%d")
    day_runs = load_daily_state().get(today, {})
    if day_runs:
        report.append(f"📅 سجل مواعيد اليوم ({today}): {day_runs}")

    hist = load_publish_log()
    if hist:
        last = hist[-1]
        res = last.get("results", {})
        errs = [f"{k}: {v}" for k, v in res.items() if str(v).startswith("error")]
        if errs:
            problems.append("⚠️ آخر عملية نشر كان فيها خطأ بمنصة:\n   " + "\n   ".join(errs))

    if DAEMON_LOG.exists():
        try:
            tail = DAEMON_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-5:]
            err_lines = [ln for ln in tail if "error" in ln.lower() or "rc1" in ln.lower()]
            if err_lines:
                problems.append("⚠️ ملاحظة في سجل المؤقّت:\n   " + "\n   ".join(err_lines))
        except Exception:
            pass

    all_ok = len(problems) == 0
    header = "🎉 فحص الجهاز مكتمل: كل شيء سليم ١٠٠٪ وجاهز للعمل التلقائي!\n" if all_ok else "🔍 نتيجة الفحص الذكي — تنبيهات يجب الانتباه لها:\n"
    full_text = header + "\n" + "\n".join(report)
    if problems:
        full_text += "\n\n══════════════════════════\n🛠️ المشاكل المكتشفة وطريقة حلّها:\n" + "\n".join(problems)

    return all_ok, full_text
