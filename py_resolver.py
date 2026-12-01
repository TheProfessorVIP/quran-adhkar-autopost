"""مكتشف ومجهّز بايثون الذكي (Multi-Python Resolver & Auto-Installer):
يعمل بدون أي مكتبات خارجية (Standard Library فقط):
1) يبحث في كل إصدارات بايثون المثبتة على الجهاز (عبر py -0p والمسارات القياسية 3.10 / 3.11 / 3.12 / 3.13+).
2) يختار تلقائياً الإصدار الجاهز الذي يحتوي على المكتبات (مثل 3.11 إن وُجد مع 3.12 فارغ!).
3) إذا لم تكن المكتبات مثبتة على أي إصدار، يثبّتها تلقائياً مع دعم --user لتفادي مشكلة صلاحيات C:\\Program Files\\Python312!
"""
import glob
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CORE_PACKAGES = ["requests>=2.31.0", "imageio-ffmpeg>=0.5.1", "playwright>=1.45.0"]
OPTIONAL_PACKAGES = ["numpy>=1.26.0", "faster-whisper>=1.0.3"]


def discover_python_executables() -> list[Path]:
    """يجمع كل مسارات python.exe المثبتة على الجهاز بترتيب ذكي."""
    candidates: list[Path] = []

    def _add(p_str: str):
        if not p_str:
            return
        p = Path(p_str.strip().strip('"'))
        if p.name.lower() == "pythonw.exe":
            p = p.with_name("python.exe")
        if p.exists() and p.name.lower() == "python.exe":
            rp = p.resolve()
            if rp not in candidates:
                candidates.append(rp)

    # 1) فحص كل الإصدارات المسجلة في Windows Python Launcher (py -0p)
    try:
        r = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=8, creationflags=NO_WINDOW)
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                m = re.search(r"([A-Za-z]:\\[^\r\n]+pythonw?\.exe)", line, re.I)
                if m:
                    _add(m.group(1))
    except Exception:
        pass

    # 2) المفسر الحالي
    _add(sys.executable)

    # 3) المسارات الشائعة في ويندوز (المستخدم المحلي + Program Files)
    patterns = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\Python3*\python.exe"),
        r"C:\Program Files\Python3*\python.exe",
        r"C:\Program Files (x86)\Python3*\python.exe",
        r"C:\Python3*\python.exe",
    ]
    for pat in patterns:
        for hit in sorted(glob.glob(pat), reverse=True):
            _add(hit)

    return candidates


def check_python_ready(py_exe: Path) -> tuple[bool, bool]:
    """يرجّع (هل_يدعم_tkinter_وإصدار_حديث, هل_المكتبات_الأساسية_جاهزة)."""
    code = (
        "import sys, tkinter; "
        "assert sys.version_info >= (3, 10); "
        "import requests, imageio_ffmpeg, playwright; "
        "print('READY_ALL')"
    )
    try:
        r = subprocess.run([str(py_exe), "-c", code], capture_output=True, text=True, timeout=12, creationflags=NO_WINDOW)
        if r.returncode == 0 and "READY_ALL" in r.stdout:
            return True, True
    except Exception:
        pass

    # فحص هل يدعم بايثون 3.10+ و tkinter فقط (صالح لتثبيت المكتبات عليه)
    code_base = "import sys, tkinter; assert sys.version_info >= (3, 10); print('BASE_OK')"
    try:
        r2 = subprocess.run([str(py_exe), "-c", code_base], capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
        if r2.returncode == 0 and "BASE_OK" in r2.stdout:
            return True, False
    except Exception:
        pass
    return False, False


def install_packages_for(py_exe: Path, log=print) -> bool:
    """يثبّت المكتبات الأساسية بأمان (يجرب عادي ثم --user تلقائياً إذا كان بايثون داخل C:\\Program Files)."""
    log(f"📦 جاري تجهيز المكتبات الأساسية على ({py_exe})...")
    cmd_normal = [str(py_exe), "-m", "pip", "install", "--disable-pip-version-check", *CORE_PACKAGES]
    r = subprocess.run(cmd_normal, capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode != 0:
        log("ℹ المجلد محمي بصلاحيات النظام (Program Files) — جاري التثبيت بوضع المستخدم (--user)...")
        cmd_user = [str(py_exe), "-m", "pip", "install", "--user", "--disable-pip-version-check", *CORE_PACKAGES]
        r = subprocess.run(cmd_user, capture_output=True, text=True, creationflags=NO_WINDOW)
        if r.returncode != 0:
            log(f"✗ تعذّر تثبيت المكتبات: {(r.stderr or r.stdout)[-300:]}")
            return False

    # المكتبات الاختيارية (لتوقيت المعيقلي المحلي) نثبتها بهدوء دون إيقاف البرنامج إن لم تتوفر لإصدار بايثون حديث جداً
    for extra_flags in ([], ["--user"]):
        r_opt = subprocess.run(
            [str(py_exe), "-m", "pip", "install", *extra_flags, "--disable-pip-version-check", *OPTIONAL_PACKAGES],
            capture_output=True, text=True, creationflags=NO_WINDOW,
        )
        if r_opt.returncode == 0:
            break

    _, ready = check_python_ready(py_exe)
    return ready


def resolve_python(auto_install: bool = True, log=print) -> tuple[Path, Path]:
    """يعيد (python.exe, pythonw.exe) الأفضل والجاهز ١٠٠٪ للعمل مهما تعددت إصدارات بايثون على الجهاز!"""
    all_pys = discover_python_executables()
    usable_Without_pkgs: list[Path] = []

    # أولاً: إذا وجدنا أي بايثون عالجهاز مكتباته جاهزة مسبقاً (مثلاً 3.11 جاهز بجانب 3.12 جديد) نستخدمه فوراً!
    for py in all_pys:
        base_ok, ready_ok = check_python_ready(py)
        if ready_ok:
            pyw = py.with_name("pythonw.exe")
            return py, (pyw if pyw.exists() else py)
        if base_ok:
            usable_Without_pkgs.append(py)

    # ثانياً: إذا لم يكن أي إصدار جاهزاً بعد، نثبّت المكتبات تلقائياً على أحدث بايثون صالح (مثل 3.12.8)!
    if auto_install and usable_Without_pkgs:
        target = usable_Without_pkgs[0]
        if install_packages_for(target, log=log):
            pyw = target.with_name("pythonw.exe")
            return target, (pyw if pyw.exists() else target)

    # احتياطي أخير
    fallback = Path(sys.executable)
    if fallback.name.lower() == "pythonw.exe":
        fb_py = fallback.with_name("python.exe")
        return (fb_py if fb_py.exists() else fallback), fallback
    fb_pyw = fallback.with_name("pythonw.exe")
    return fallback, (fb_pyw if fb_pyw.exists() else fallback)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    py_c, py_w = resolve_python(auto_install=("--install" in sys.argv))
    mode = "--pyw" if "--pyw" in sys.argv else "--py"
    print(str(py_w if mode == "--pyw" else py_c))
