"""مشغّل ذكي للوحة التحكم (يعمل بدون أي مكتبات خارجية):
يفحص كل إصدارات بايثون عالجهاز؛ إذا لقي إصداراً جاهزاً (مثل 3.11) يشغّله فوراً،
وإذا كان بايثون جديداً (مثل 3.12) يثبّت المكتبات تلقائياً بنافذة انتظار أنيقة، ويعرض أي خطأ بوضوح بدلاً من الإغلاق الصامت!
"""
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from py_resolver import check_python_ready, discover_python_executables, install_packages_for

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def launch():
    all_pys = discover_python_executables()
    usable = []
    for py in all_pys:
        base_ok, ready_ok = check_python_ready(py)
        if ready_ok:
            # وجدنا إصدار بايثون جاهز بالكامل — نشغّل لوحة التحكم به مباشرة!
            pyw = py.with_name("pythonw.exe")
            runner = pyw if pyw.exists() else py
            subprocess.Popen([str(runner), str(ROOT / "control_panel.pyw")], cwd=str(ROOT))
            return
        if base_ok:
            usable.append(py)

    if not usable:
        rt = tk.Tk()
        rt.withdraw()
        messagebox.showerror(
            "بايثون غير متوافق",
            "لم يتم العثور على إصدار Python 3.10+ مع واجهة Tkinter على هذا الجهاز.\n"
            "يرجى تثبيت Python 3.11 أو 3.12 من الموقع الرسمي python.org.",
        )
        return

    # بايثون جديد (مثل 3.12) لم تُثبّت عليه المكتبات بعد → نفتح نافذة تحضير لطيفة ونثبتها تلقائياً!
    target_py = usable[0]
    win = tk.Tk()
    win.title("تجهيز تلقائي لنسخة بايثون الجديدة")
    win.configure(bg="#0b2a33", padx=24, pady=20)
    win.resizable(False, False)

    lbl_title = tk.Label(
        win,
        text="🌙 جاري التكيف مع إصدار بايثون على جهازك وتجهيز المكتبات...",
        font=("Segoe UI", 12, "bold"),
        bg="#0b2a33",
        fg="#f3dfa6",
    )
    lbl_title.pack(pady=(0, 10))

    lbl_sub = tk.Label(
        win,
        text=f"الإصدار المكتشف: {target_py}\nيرجى الانتظار دقيقة واحدة فقط (تُجرى لمرة واحدة)...",
        font=("Segoe UI", 10),
        bg="#0b2a33",
        fg="#eef6f4",
    )
    lbl_sub.pack(pady=(0, 12))

    bar = ttk.Progressbar(win, mode="indeterminate", length=420)
    bar.pack(pady=(0, 8))
    bar.start(12)

    result = {"ok": False, "err": ""}

    def _worker():
        try:
            result["ok"] = install_packages_for(target_py, log=lambda m: None)
        except Exception as e:
            result["err"] = f"{e}\n{traceback.format_exc(limit=2)}"
        win.after(0, win.destroy)

    threading.Thread(target=_worker, daemon=True).start()
    win.mainloop()

    if result["ok"]:
        pyw = target_py.with_name("pythonw.exe")
        runner = pyw if pyw.exists() else target_py
        subprocess.Popen([str(runner), str(ROOT / "control_panel.pyw")], cwd=str(ROOT))
    else:
        rt = tk.Tk()
        rt.withdraw()
        messagebox.showerror(
            "تعذّر تثبيت المكتبات تلقائياً",
            "تأكد من اتصال الجهاز بالإنترنت، أو شغّل ملف (تثبيت المتطلبات.bat).\n"
            + (f"\nتفاصيل: {result['err']}" if result["err"] else ""),
        )


if __name__ == "__main__":
    launch()
