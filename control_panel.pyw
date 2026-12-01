"""لوحة التحكم الشاملة للنشر التلقائي (متجاوبة وقابلة للتكبير والتصغير والتمرير على الشاشات الصغيرة)."""
import os
import queue
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

import make_video as mv
from auto_pipeline import (
    install_windows_tasks,
    query_tasks_status,
    remove_windows_tasks,
    retry_last,
    run_existing_video,
    run_slot,
)
from publishers import open_login_session
from settings import CONTENT_TYPES, LOGS_DIR, READY_DIR, load_config, load_publish_log, save_config

BG, CARD, FIELD, HOVER, GOLD, TEXT = "#0b2a33", "#0f3540", "#12404b", "#1a5562", "#f3dfa6", "#eef6f4"
F = ("Segoe UI", 10)
FB = ("Segoe UI", 10, "bold")


def apply_theme(root):
    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure(".", background=BG, foreground=TEXT, font=F, bordercolor=HOVER,
                 lightcolor=FIELD, darkcolor=FIELD, troughcolor=BG, focuscolor=GOLD)
    st.configure("TFrame", background=BG)
    st.configure("Card.TFrame", background=CARD, relief="solid", borderwidth=1)
    st.configure("TLabel", background=BG, foreground=GOLD, font=F)
    st.configure("Card.TLabel", background=CARD, foreground=TEXT, font=F)
    st.configure("GoldCard.TLabel", background=CARD, foreground=GOLD, font=FB)
    st.configure("TCheckbutton", background=CARD, foreground=TEXT, font=FB)
    st.map("TCheckbutton", background=[("active", CARD)])
    for w in ("TCombobox", "TSpinbox", "TEntry"):
        st.configure(w, fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                     arrowcolor=GOLD, insertcolor=TEXT)
        st.map(w, fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)])
    st.configure("TButton", background=FIELD, foreground=TEXT, font=FB, padding=(8, 5))
    st.map("TButton", background=[("disabled", BG), ("active", HOVER)], foreground=[("disabled", "#5d7f86")])
    st.configure("Gold.TButton", background="#c9a24e", foreground="#0b2a33", font=("Segoe UI", 11, "bold"), padding=(10, 6))
    st.map("Gold.TButton", background=[("disabled", BG), ("active", "#e0bb66")])
    st.configure("TProgressbar", background=GOLD)
    st.configure("Vertical.TScrollbar", background=FIELD, troughcolor=BG, arrowcolor=GOLD)
    for k, v in {"background": FIELD, "foreground": TEXT, "selectBackground": "#c9a24e",
                 "selectForeground": "#0b2a33", "font": F}.items():
        root.option_add(f"*TCombobox*Listbox.{k}", v)


class AutoPostPanel(tk.Tk):
    def __init__(self, default_handle="@your_account", default_channel="القرآن الكريم"):
        super().__init__()
        self.default_handle = default_handle
        self.default_channel = default_channel
        self.title("لوحة النشر التلقائي اليومي (يوتيوب • تيكتوك • إنستا)")
        self.configure(bg=BG)
        # السماح بتكبير وتصغير النافذة بحرية تامة وتوسيطها بما يناسب الشاشات الصغيرة
        self.resizable(True, True)
        self.minsize(680, 480)
        apply_theme(self)

        self.cfg = load_config()
        self.q = queue.Queue()
        self.action_buttons = []

        self.reciter_keys = list(mv.RECITERS.keys()) + ["random"]
        self.reciter_labels = [mv.RECITERS[k][1] for k in mv.RECITERS] + ["🎲 عشوائي (ينوّع بين القراء)"]

        self.ctype_keys = list(CONTENT_TYPES.keys())
        self.ctype_labels = [CONTENT_TYPES[k] for k in self.ctype_keys]

        # إطار قابل للتمرير (Scrollable Canvas) حتى تظهر كل الأزرار على أصغر شاشة لابتوب
        outer = ttk.Frame(self)
        outer.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
        self.vscroll = ttk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vscroll.set)

        self.vscroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.body = ttk.Frame(self.canvas, padding=(16, 12))
        self.canvas_win = self.canvas.create_window((0, 0), window=self.body, anchor="nw")

        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.canvas_win, width=e.width))
        self.bind_all("<MouseWheel>", self._on_mousewheel)

        self._build_ui(self.body)
        self._refresh_task_badge()
        self._refresh_last_video_badge()
        self._fit_screen()

    def _fit_screen(self):
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        req_w = max(830, self.body.winfo_reqwidth() + 28)
        req_h = self.body.winfo_reqheight() + 20
        w = min(req_w, sw - 40)
        h = min(req_h, sh - 80)
        x = max(10, (sw - w) // 2)
        y = max(10, (sh - h) // 2 - 15)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _on_mousewheel(self, event):
        try:
            # لا نمرر الشاشة إذا المؤشر فوق قائمة منسدلة مفتوحة
            if isinstance(event.widget, tk.Listbox):
                return
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except Exception:
            pass

    def _build_ui(self, parent):
        ttk.Label(parent, text="🌙 مدير النشر التلقائي (تيكتوك + إنستا + يوتيوب)",
                  font=("Segoe UI", 14, "bold")).pack(pady=(0, 6))

        # ===== 1. إعدادات الصوت والقارئ =====
        c1 = ttk.Frame(parent, style="Card.TFrame", padding=9)
        c1.pack(fill="x", pady=3)
        c1.columnconfigure(0, weight=1)
        c1.columnconfigure(2, weight=1)
        ttk.Label(c1, text="🎙️ إعدادات القارئ والقناة", style="GoldCard.TLabel").grid(row=0, column=0, columnspan=4, sticky="e", pady=(0, 5))

        ttk.Label(c1, text="القارئ الافتراضي:", style="Card.TLabel").grid(row=1, column=3, sticky="e", padx=5, pady=3)
        self.reciter_cb = ttk.Combobox(c1, state="readonly", width=26, values=self.reciter_labels, justify="right")
        cur_rec = self.cfg.get("reciter", "alafasy")
        self.reciter_cb.current(self.reciter_keys.index(cur_rec) if cur_rec in self.reciter_keys else 0)
        self.reciter_cb.grid(row=1, column=2, sticky="we", padx=5, pady=3)

        ttk.Label(c1, text="طريقة التلاوة:", style="Card.TLabel").grid(row=1, column=1, sticky="e", padx=5, pady=3)
        self.mode_cb = ttk.Combobox(c1, state="readonly", width=20,
                                    values=["متواصل (السورة كاملة)", "آية آية (Quran.com)"], justify="right")
        self.mode_cb.current(1 if self.cfg.get("audio_mode") == "ayah" else 0)
        self.mode_cb.grid(row=1, column=0, sticky="we", padx=5, pady=3)

        ttk.Label(c1, text="معرّف الحساب:", style="Card.TLabel").grid(row=2, column=3, sticky="e", padx=5, pady=3)
        self.handle_ent = ttk.Entry(c1, width=20, justify="left")
        self.handle_ent.insert(0, self.cfg.get("handle", self.default_handle))
        self.handle_ent.grid(row=2, column=2, sticky="we", padx=5, pady=3)

        ttk.Label(c1, text="اسم القناة:", style="Card.TLabel").grid(row=2, column=1, sticky="e", padx=5, pady=3)
        self.channel_ent = ttk.Entry(c1, width=20, justify="center")
        self.channel_ent.insert(0, self.cfg.get("channel", self.default_channel))
        self.channel_ent.grid(row=2, column=0, sticky="we", padx=5, pady=3)

        # ===== 2. جدول المواعيد الثلاثة ومحتوى كل وقت =====
        c2 = ttk.Frame(parent, style="Card.TFrame", padding=9)
        c2.pack(fill="x", pady=3)
        c2.columnconfigure(0, weight=1)

        head_c2 = ttk.Frame(c2, style="Card.TFrame")
        head_c2.grid(row=0, column=0, columnspan=4, sticky="we", pady=(0, 5))
        ttk.Label(head_c2, text="⏰ جدول النشر اليومي (بنظام ٢٤ ساعة — مثال: ٤ العصر = 16:00)",
                  style="GoldCard.TLabel").pack(side="right")
        self.live_clock_lbl = ttk.Label(head_c2, text="", style="Card.TLabel", font=("Segoe UI", 9, "bold"))
        self.live_clock_lbl.pack(side="left")

        self.slot_widgets = []
        for idx, slot in enumerate(self.cfg.get("slots", []), start=1):
            en_var = tk.BooleanVar(value=slot.get("enabled", True))
            chk = ttk.Checkbutton(c2, text=slot.get("label", slot["id"]), variable=en_var)
            chk.grid(row=idx, column=3, sticky="e", padx=6, pady=3)

            t_frame = ttk.Frame(c2, style="Card.TFrame")
            t_frame.grid(row=idx, column=2, padx=6, pady=3)
            hh, mm = (slot.get("time", "08:00").split(":") + ["00"])[:2]
            h_sp = ttk.Spinbox(t_frame, from_=0, to=23, width=3, format="%02.0f", justify="center", font=FB)
            m_sp = ttk.Spinbox(t_frame, from_=0, to=59, width=3, format="%02.0f", justify="center", font=FB)
            h_sp.set(f"{int(hh):02d}")
            m_sp.set(f"{int(mm):02d}")
            h_sp.pack(side="left")
            ttk.Label(t_frame, text=":", style="Card.TLabel").pack(side="left", padx=2)
            m_sp.pack(side="left")
            ampm_lbl = ttk.Label(t_frame, text="", style="Card.TLabel", font=("Segoe UI", 8))
            ampm_lbl.pack(side="left", padx=(5, 0))

            ct_cb = ttk.Combobox(c2, state="readonly", width=42, values=self.ctype_labels, justify="right")
            ct_key = slot.get("content_type", "quran_random")
            ct_cb.current(self.ctype_keys.index(ct_key) if ct_key in self.ctype_keys else 0)
            ct_cb.grid(row=idx, column=0, columnspan=2, sticky="we", padx=5, pady=3)

            self.slot_widgets.append((slot["id"], slot.get("label", slot["id"]), en_var, h_sp, m_sp, ct_cb, ampm_lbl))

        self.sched_status_lbl = ttk.Label(c2, text="", style="Card.TLabel", font=("Segoe UI", 9))
        self.sched_status_lbl.grid(row=5, column=0, columnspan=4, sticky="e", pady=(4, 0))

        # ===== 3. المنصات الافتراضية بالجدولة والمتصفح واللغة =====
        c3 = ttk.Frame(parent, style="Card.TFrame", padding=9)
        c3.pack(fill="x", pady=3)
        ttk.Label(c3, text="🌐 المنصات المفعّلة، المتصفح، ولغة واجهة المواقع", style="GoldCard.TLabel").grid(
            row=0, column=0, columnspan=6, sticky="e", pady=(0, 5))

        plats = self.cfg.get("platforms", {})
        self.yt_var = tk.BooleanVar(value=plats.get("youtube", True))
        self.tt_var = tk.BooleanVar(value=plats.get("tiktok", True))
        self.ig_var = tk.BooleanVar(value=plats.get("instagram", True))

        ttk.Checkbutton(c3, text="▶️ يوتيوب Shorts", variable=self.yt_var).grid(row=1, column=5, padx=6, sticky="e")
        ttk.Checkbutton(c3, text="🎵 تيكتوك", variable=self.tt_var).grid(row=1, column=4, padx=6, sticky="e")
        ttk.Checkbutton(c3, text="📸 إنستغرام Reels", variable=self.ig_var).grid(row=1, column=3, padx=6, sticky="e")

        ttk.Label(c3, text="لغة المواقع:", style="Card.TLabel").grid(row=1, column=2, padx=4, sticky="e")
        self.lang_keys = ["auto", "ar", "en"]
        self.lang_labels = ["تلقائي (يكتشف لحاله)", "العربية (إجباري)", "English (إجباري)"]
        self.lang_cb = ttk.Combobox(c3, state="readonly", width=18, values=self.lang_labels, justify="right")
        cur_lang = self.cfg.get("ui_lang", "auto")
        self.lang_cb.current(self.lang_keys.index(cur_lang) if cur_lang in self.lang_keys else 0)
        self.lang_cb.grid(row=1, column=1, padx=4)

        self.browser_cb = ttk.Combobox(c3, state="readonly", width=9, values=["chrome", "msedge"], justify="center")
        self.browser_cb.set(self.cfg.get("browser", "chrome"))
        self.browser_cb.grid(row=1, column=0, padx=4)

        self.autoboot_var = tk.BooleanVar(value=self.cfg.get("auto_start_boot", True))
        ttk.Checkbutton(
            c3,
            text="🔄 تشغيل تلقائي بعد كل إعادة تشغيل للابتوب (يعمل فور فتح الويندوز وينتظر اتصال الـ Wi-Fi)",
            variable=self.autoboot_var,
        ).grid(row=2, column=0, columnspan=6, sticky="e", padx=6, pady=(6, 0))

        # ===== 4. الأزرار الرئيسية (الحفظ وتسجيل الدخول) =====
        b_save = ttk.Button(parent, text="💾 حفظ الإعدادات وتفعيل الجدولة اليومية تلقائياً في ويندوز",
                            style="Gold.TButton", command=self.save_and_schedule)
        b_save.pack(fill="x", pady=(5, 3))

        row_login = ttk.Frame(parent)
        row_login.pack(fill="x", pady=2)
        b_login = ttk.Button(row_login, text="🔑 ١. تسجيل الدخول للمنصات الـ٣ بالمتصفح (أول مرة فقط)",
                             command=self.do_login)
        b_login.pack(side="right", fill="x", expand=True, padx=(4, 0))
        b_stop_sched = ttk.Button(row_login, text="⏹ إيقاف الجدولة اليومية", command=self.do_remove_tasks)
        b_stop_sched.pack(side="left")

        # ===== 5. توليد جديد فوري =====
        c4 = ttk.Frame(parent, style="Card.TFrame", padding=8)
        c4.pack(fill="x", pady=3)
        ttk.Label(c4, text="🎬 توليد جديد الآن:", style="GoldCard.TLabel").pack(side="right", padx=5)
        self.test_slot_cb = ttk.Combobox(c4, state="readonly", width=14,
                                         values=["نشرة الصباح", "نشرة الظهر", "نشرة المساء"], justify="right")
        self.test_slot_cb.current(0)
        self.test_slot_cb.pack(side="right", padx=4)

        b_run_now = ttk.Button(c4, text="🚀 توليد + نشر عالكل", command=lambda: self.do_run_now(dry=False))
        b_run_now.pack(side="right", padx=3)
        b_dry = ttk.Button(c4, text="🎞️ توليد فقط", command=lambda: self.do_run_now(dry=True))
        b_dry.pack(side="right", padx=3)
        b_pick_file = ttk.Button(c4, text="📤 اختر ملف .mp4 وانشره...", command=self.do_pick_and_publish)
        b_pick_file.pack(side="left", padx=3)

        # ===== 6. إعادة النشر المنفصل لكل منصة لحالها =====
        c5 = ttk.Frame(parent, style="Card.TFrame", padding=9)
        c5.pack(fill="x", pady=3)
        top_c5 = ttk.Frame(c5, style="Card.TFrame")
        top_c5.pack(fill="x", pady=(0, 5))
        ttk.Label(top_c5, text="🎯 إعادة نشر آخر فيديو على منصة لحالها:", style="GoldCard.TLabel").pack(side="right")
        self.last_vid_lbl = ttk.Label(top_c5, text="", style="Card.TLabel", font=("Segoe UI", 9))
        self.last_vid_lbl.pack(side="left")

        row_single = ttk.Frame(c5, style="Card.TFrame")
        row_single.pack(fill="x")
        b_only_yt = ttk.Button(row_single, text="▶️ انشر عيوتيوب بس", command=lambda: self.do_retry("youtube"))
        b_only_yt.pack(side="right", expand=True, fill="x", padx=2)
        b_only_tt = ttk.Button(row_single, text="🎵 انشر عتيكتوك بس", command=lambda: self.do_retry("tiktok"))
        b_only_tt.pack(side="right", expand=True, fill="x", padx=2)
        b_only_ig = ttk.Button(row_single, text="📸 انشر عإنستا بس", command=lambda: self.do_retry("instagram"))
        b_only_ig.pack(side="right", expand=True, fill="x", padx=2)
        b_retry_failed = ttk.Button(row_single, text="🔄 أعد المنصات الفاشلة فقط", style="Gold.TButton",
                                    command=lambda: self.do_retry(None))
        b_retry_failed.pack(side="left", expand=True, fill="x", padx=2)

        # روابط سريعة للمجلدات + الفحص الذكي للجهاز
        row_dirs = ttk.Frame(parent)
        row_dirs.pack(fill="x", pady=(4, 0))
        b_diag = ttk.Button(row_dirs, text="🩺 فحص ذكي للجهاز والأخطاء", style="Gold.TButton",
                            command=self.do_smart_check)
        b_diag.pack(side="right", padx=2)
        ttk.Button(row_dirs, text="📂 مجلد ready_videos",
                   command=lambda: (READY_DIR.mkdir(exist_ok=True), os.startfile(READY_DIR))).pack(side="right", padx=2)
        ttk.Button(row_dirs, text="🎞️ الفيديوهات المنتجة",
                   command=lambda: (mv.OUT.mkdir(exist_ok=True), os.startfile(mv.OUT))).pack(side="right", padx=2)
        ttk.Button(row_dirs, text="📜 سجل النشر",
                   command=self.show_history).pack(side="right", padx=2)
        ttk.Button(row_dirs, text="🎨 صانع الفيديو اليدوي",
                   command=lambda: subprocess.Popen([sys.executable, str(ROOT / "app.pyw")], cwd=ROOT)).pack(side="left", padx=2)

        self.bar = ttk.Progressbar(parent, mode="indeterminate")
        self.bar.pack(fill="x", pady=(6, 3))
        self.status_lbl = ttk.Label(parent, text="جاهز ✓ — اضغط (🩺 فحص ذكي للجهاز) للتأكد من سلامة كل شيء.",
                                    font=("Segoe UI", 9))
        self.status_lbl.pack()

        self.action_buttons = [
            b_save, b_login, b_stop_sched, b_run_now, b_dry, b_pick_file,
            b_only_yt, b_only_tt, b_only_ig, b_retry_failed, b_diag,
        ]
        self._tick_live_clock()

    @staticmethod
    def _clean_int(val, default=0) -> int:
        s = str(val or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
        try:
            return int(float(s))
        except Exception:
            return default

    def _tick_live_clock(self):
        import datetime as dt
        import json
        now = dt.datetime.now()
        h12 = now.hour % 12 or 12
        ap = "ص" if now.hour < 12 else "م"
        self.live_clock_lbl.configure(text=f"🕒 الساعة الآن: {now.strftime('%H:%M:%S')} ({h12}:{now.strftime('%M')} {ap})")

        for _, _, _, h_sp, m_sp, _, ampm_lbl in self.slot_widgets:
            hh = max(0, min(23, self._clean_int(h_sp.get(), 8)))
            mm = max(0, min(59, self._clean_int(m_sp.get(), 0)))
            sh12 = hh % 12 or 12
            sap = "صباحاً" if hh < 12 else "مساءً"
            ampm_lbl.configure(text=f"({sh12}:{mm:02d} {sap})")

        # قراءة نبضة المؤقّت الخلفي الحية
        hb_file = LOGS_DIR / "heartbeat.json"
        if hb_file.exists():
            try:
                from scheduler_daemon import daemon_status
                running, _ = daemon_status()
                if running:
                    hb = json.loads(hb_file.read_text(encoding="utf-8"))
                    self.sched_status_lbl.configure(
                        text=f"🟢 المؤقّت الذكي نشط بالخلفية (نبضة: {hb.get('alive_at', '')})  |  ⏳ القادم: {hb.get('next_summary', '')}"
                    )
            except Exception:
                pass

        self.after(2000, self._tick_live_clock)

    def do_smart_check(self):
        def job(log):
            log("🩺 جاري فحص الجهاز والمتصفح والمؤقّت والاتصال...")
            import importlib, diagnostics
            importlib.reload(diagnostics)
            _, rep = diagnostics.run_smart_diagnostics(self)
            return rep

        self._run_bg(job, after=self._refresh_task_badge, popup_done=True)

    def _collect_config(self, check_ampm_mistake: bool = False) -> dict:
        import datetime as dt
        cfg = load_config()
        cfg["reciter"] = self.reciter_keys[self.reciter_cb.current()]
        cfg["audio_mode"] = "ayah" if self.mode_cb.current() == 1 else "continuous"
        cfg["handle"] = self.handle_ent.get().strip() or self.default_handle
        cfg["channel"] = self.channel_ent.get().strip() or self.default_channel
        cfg["browser"] = self.browser_cb.get().strip() or "chrome"
        cfg["ui_lang"] = self.lang_keys[self.lang_cb.current()]
        cfg["auto_start_boot"] = bool(self.autoboot_var.get())
        cfg["platforms"] = {
            "youtube": bool(self.yt_var.get()),
            "tiktok": bool(self.tt_var.get()),
            "instagram": bool(self.ig_var.get()),
        }
        now = dt.datetime.now()
        now_mins = now.hour * 60 + now.minute
        new_slots = []
        for sid, slabel, en_var, h_sp, m_sp, ct_cb, _ in self.slot_widgets:
            hh = max(0, min(23, self._clean_int(h_sp.get(), 0)))
            mm = max(0, min(59, self._clean_int(m_sp.get(), 0)))

            # كشف ذكي لفخ ١٢/٢٤ ساعة: إذا الوقت الحالي عصراً/مساءً والمستخدم كتب 04:35 بدل 16:35 لتجربتها قريباً!
            if check_ampm_mistake and en_var.get() and now.hour >= 12 and 1 <= hh <= 11:
                pm_mins = (hh + 12) * 60 + mm
                if now_mins <= pm_mins <= now_mins + 120:
                    if messagebox.askyesno(
                        "تنبيه ذكي لنظام ٢٤ ساعة 💡",
                        f"في «{slabel}» كتبت الساعة {hh:02d}:{mm:02d} (وهذه تعني {hh}:{mm:02d} الفجر/الصباح غداً!).\n\n"
                        f"ساعة جهازك الآن {now.strftime('%H:%M')} مساءً — هل تقصد {hh + 12:02d}:{mm:02d} ({hh}:{mm:02d} مساءً اليوم)؟",
                    ):
                        hh += 12
                        h_sp.set(f"{hh:02d}")

            new_slots.append({
                "id": sid,
                "label": slabel,
                "time": f"{hh:02d}:{mm:02d}",
                "enabled": bool(en_var.get()),
                "content_type": self.ctype_keys[ct_cb.current()],
            })
        cfg["slots"] = new_slots
        return cfg

    def _refresh_task_badge(self):
        try:
            st = query_tasks_status()
            txt = "  |  ".join(f"{s['label']}: {st.get(s['id'], 'غير مفعّل')}" for s in self.cfg.get("slots", []))
            self.sched_status_lbl.configure(text=txt)
        except Exception:
            pass

    def _refresh_last_video_badge(self):
        try:
            hist = load_publish_log()
            if not hist:
                self.last_vid_lbl.configure(text="لا يوجد فيديو سابق بعد")
                return
            last = hist[-1]
            vname = Path(last.get("video", "")).name
            res = last.get("results", {})
            icons = []
            for p, ar in (("youtube", "يوتيوب"), ("tiktok", "تيكتوك"), ("instagram", "إنستا")):
                if p in res:
                    icons.append(f"{ar}: {'✅' if res[p] == 'ok' else '❌'}")
            self.last_vid_lbl.configure(text=f"آخر فيديو: {vname}  ({' | '.join(icons)})")
        except Exception:
            pass

    def save_and_schedule(self):
        try:
            self.cfg = self._collect_config(check_ampm_mistake=True)
            save_config(self.cfg)
            self._reload_modules()
            from auto_pipeline import install_windows_tasks as _install
        except Exception as e:
            return messagebox.showerror("خطأ بالإعدادات", str(e))

        def job(log):
            installed = _install(log=log)
            return "تم حفظ الإعدادات وتشغيل المؤقّت التلقائي بالخلفية ✓\n(" + ("، ".join(installed) if installed else "لا مواعيد مفعّلة") + ")"

        self._run_bg(job, after=self._refresh_task_badge, popup_done=True)

    def do_remove_tasks(self):
        if not messagebox.askyesno("إيقاف الجدولة", "متأكد بدك توقف المؤقّت التلقائي والمواعيد مؤقتاً؟"):
            return
        self._reload_modules()
        from auto_pipeline import remove_windows_tasks as _remove
        self._run_bg(lambda log: (_remove(log=log), "تم إيقاف المؤقّت التلقائي والمواعيد بنجاح.")[1],
                     after=self._refresh_task_badge)

    def do_login(self):
        self.cfg = self._collect_config()
        save_config(self.cfg)
        messagebox.showinfo(
            "تسجيل الدخول",
            "رح يفتح متصفح Chrome الأصلي بـ 3 تبويبات:\n"
            "1) YouTube Studio\n2) TikTok Studio\n3) Instagram\n\n"
            "سجّل دخولك وتأكد إنهم فاتحين، وبعدها سكّر نافذة المتصفح بالكامل (X).",
        )
        self._run_bg(lambda log: (open_login_session(self.cfg["browser"], log=log), "تم حفظ جلسة المتصفح بنجاح ✓")[1])

    def _reload_modules(self):
        import importlib
        import publishers, content_maker, scheduler_daemon, auto_pipeline
        importlib.reload(publishers)
        importlib.reload(content_maker)
        importlib.reload(scheduler_daemon)
        importlib.reload(auto_pipeline)

    def do_run_now(self, dry=False):
        self.cfg = self._collect_config()
        save_config(self.cfg)
        self._reload_modules()
        from auto_pipeline import run_slot
        slot_id = ["morning", "afternoon", "evening"][self.test_slot_cb.current()]

        def job(log):
            vid, res = run_slot(slot_id, dry_run=dry, log=log)
            return f"انتهى ✓ ({vid.name})\n{res}"

        self._run_bg(job, after=self._refresh_last_video_badge, popup_done=True)

    def do_retry(self, only_platform=None):
        self.cfg = self._collect_config()
        save_config(self.cfg)
        self._reload_modules()
        from auto_pipeline import retry_last
        ar_name = {"youtube": "يوتيوب", "tiktok": "تيكتوك", "instagram": "إنستغرام"}.get(only_platform, "المنصات الفاشلة")

        def job(log):
            vid, res = retry_last(only_platform=only_platform, log=log)
            status = res.get(only_platform, res) if only_platform else res
            return f"اكتملت محاولة ({ar_name}) للفيديو {vid.name}:\n{status}"

        self._run_bg(job, after=self._refresh_last_video_badge, popup_done=True)

    def do_pick_and_publish(self):
        path = filedialog.askopenfilename(
            title="اختر ملف فيديو .mp4 لنشره",
            initialdir=str(mv.OUT if mv.OUT.exists() else ROOT),
            filetypes=[("MP4 Video", "*.mp4")],
        )
        if not path:
            return
        win = tk.Toplevel(self)
        win.title("اختر وجهة النشر")
        win.configure(bg=CARD, padx=20, pady=16)
        win.resizable(False, False)
        ttk.Label(win, text=f"وين بدك تنشر ({Path(path).name})؟", style="GoldCard.TLabel").pack(pady=(0, 10))

        def _go(plat):
            win.destroy()
            self.cfg = self._collect_config()
            save_config(self.cfg)
            self._run_bg(
                lambda log: f"النتيجة:\n{run_existing_video(Path(path), only_platform=plat, log=log)}",
                after=self._refresh_last_video_badge,
                popup_done=True,
            )

        ttk.Button(win, text="🌐 كل المنصات المفعّلة", style="Gold.TButton", command=lambda: _go(None)).pack(fill="x", pady=3)
        ttk.Button(win, text="▶️ يوتيوب Shorts فقط", command=lambda: _go("youtube")).pack(fill="x", pady=3)
        ttk.Button(win, text="🎵 تيكتوك فقط", command=lambda: _go("tiktok")).pack(fill="x", pady=3)
        ttk.Button(win, text="📸 إنستغرام Reels فقط", command=lambda: _go("instagram")).pack(fill="x", pady=3)

    def show_history(self):
        hist = load_publish_log()
        if not hist:
            return messagebox.showinfo("سجل النشر", "لا توجد عمليات نشر مسجّلة بعد.")
        lines = []
        for e in hist[-10:][::-1]:
            lines.append(f"🕒 {e.get('timestamp')} | {e.get('slot')}\n"
                         f"   🎬 {Path(e.get('video', '')).name}\n"
                         f"   📊 النتيجة: {e.get('results')}\n")
        messagebox.showinfo("آخر ١٠ عمليات نشر", "\n".join(lines))

    def _run_bg(self, fn, after=None, popup_done=False):
        for b in self.action_buttons:
            b.configure(state="disabled")
        self.bar.start(12)

        def worker():
            log = lambda m: self.q.put(("log", m))
            try:
                res = fn(log)
                self.q.put(("done", (res, after, popup_done)))
            except Exception as e:
                self.q.put(("err", f"{e}\n\n{traceback.format_exc(limit=2)}"))

        threading.Thread(target=worker, daemon=True).start()
        self._poll()

    def _poll(self):
        while not self.q.empty():
            kind, payload = self.q.get()
            if kind == "log":
                self.status_lbl.configure(text=str(payload).splitlines()[0][:115])
                continue
            self.bar.stop()
            for b in self.action_buttons:
                b.configure(state="normal")
            if kind == "done":
                msg, after, popup_done = payload
                self.status_lbl.configure(text=str(msg).splitlines()[0][:115])
                if after:
                    after()
                if popup_done:
                    messagebox.showinfo("النتيجة", str(msg))
            else:
                self.status_lbl.configure(text="حدث خطأ ✗")
                if after:
                    after()
                messagebox.showerror("خطأ", str(payload))
            return
        self.after(200, self._poll)


if __name__ == "__main__":
    AutoPostPanel().mainloop()
