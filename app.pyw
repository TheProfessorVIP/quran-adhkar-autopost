"""برنامج صانع فيديوهات القرآن والأذكار — بتختار وبيعمل الفيديو لحاله."""
import json, os, queue, sys, threading, traceback
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tkinter import ttk, messagebox

import requests

import adhkar
import make_video as mv
import stories

CHAPTERS = mv.ROOT / "data" / "chapters.json"  # برا الكاش (متل الأذكار)
BG, FIELD, HOVER, GOLD, TEXT = "#0b2a33", "#12404b", "#1a5562", "#f3dfa6", "#eef6f4"
F = ("Segoe UI", 13)
ALL = "كل الأقسام"


def chapters():
    CHAPTERS.parent.mkdir(exist_ok=True); mv.CACHE.mkdir(exist_ok=True)
    if not CHAPTERS.exists():
        data = requests.get("https://api.quran.com/api/v4/chapters", timeout=60).json()["chapters"]
        CHAPTERS.write_text(json.dumps([(c["id"], c["name_arabic"], c["verses_count"]) for c in data],
                                       ensure_ascii=False), encoding="utf-8")
    return json.loads(CHAPTERS.read_text(encoding="utf-8"))


def dark(root):
    st = ttk.Style(root); st.theme_use("clam")
    st.configure(".", background=BG, foreground=TEXT, font=F, bordercolor=HOVER,
                 lightcolor=FIELD, darkcolor=FIELD, troughcolor=FIELD, focuscolor=GOLD)
    st.configure("TLabel", foreground=GOLD)
    for w in ("TCombobox", "TSpinbox"):
        st.configure(w, fieldbackground=FIELD, background=FIELD, foreground=TEXT, arrowcolor=GOLD,
                     selectbackground=FIELD, selectforeground=TEXT, insertcolor=TEXT)
        st.map(w, fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
               background=[("active", HOVER)], selectbackground=[("readonly", FIELD)])
    st.configure("TButton", background=FIELD, foreground=TEXT, font=("Segoe UI", 13, "bold"), padding=8)
    st.map("TButton", background=[("disabled", BG), ("active", HOVER)], foreground=[("disabled", "#5d7f86")])
    st.configure("Gold.TButton", background="#c9a24e", foreground="#0b2a33")
    st.map("Gold.TButton", background=[("disabled", BG), ("active", "#e0bb66")])
    st.configure("TProgressbar", background=GOLD)
    st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=0)
    st.configure("TNotebook.Tab", background=FIELD, foreground=TEXT, padding=(18, 8), font=("Segoe UI", 13, "bold"))
    st.map("TNotebook.Tab", background=[("selected", "#c9a24e")], foreground=[("selected", "#0b2a33")])
    st.configure("TFrame", background=BG)
    # القائمة اللي بتنزل من الكومبوبوكس
    for k, v in {"background": FIELD, "foreground": TEXT, "selectBackground": "#c9a24e",
                 "selectForeground": "#0b2a33", "font": F}.items():
        root.option_add(f"*TCombobox*Listbox.{k}", v)


def label(parent, r, text):
    ttk.Label(parent, text=text).grid(row=r, column=1, sticky="e", pady=6, padx=(10, 0))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("صانع فيديوهات القرآن والأذكار")
        self.configure(bg=BG, padx=24, pady=18)
        self.resizable(True, True)
        self.q, self.last = queue.Queue(), None
        dark(self)

        ttk.Label(self, text="🌙 صانع فيديوهات القرآن والأذكار", font=("Segoe UI", 18, "bold")).pack(pady=(0, 10))
        nb = ttk.Notebook(self); nb.pack(fill="x")
        dh = ttk.Frame(nb, padding=(4, 12)); qt = ttk.Frame(nb, padding=(4, 12))
        st = ttk.Frame(nb, padding=(4, 12))
        nb.add(st, text="📜 قصص الأنبياء"); nb.add(dh, text="🤲 الأذكار والأدعية"); nb.add(qt, text="📖 القرآن")
        nb.select(qt)
        self.buttons = []
        self.quran_tab(qt)
        self.adhkar_tab(dh)
        self.stories_tab(st)

        self.bar = ttk.Progressbar(self, mode="indeterminate"); self.bar.pack(fill="x", pady=(12, 0))
        self.status = ttk.Label(self, text="نصيحة: أفضل طول للفيديو بين نص دقيقة ودقيقة", font=("Segoe UI", 11))
        self.status.pack(pady=8)
        btns = tk.Frame(self, bg=BG); btns.pack()
        self.play = ttk.Button(btns, text="▶ شغّل الفيديو", state="disabled", command=lambda: os.startfile(self.last))
        self.play.pack(side="right", padx=4)
        ttk.Button(btns, text="📂 مجلد الفيديوهات", command=lambda: (mv.OUT.mkdir(exist_ok=True), os.startfile(mv.OUT))).pack(side="right", padx=4)

    # ---------- القرآن ----------
    def quran_tab(self, t):
        self.chs = chapters()
        self.keys = list(mv.RECITERS)
        label(t, 1, "السورة")
        self.surah = ttk.Combobox(t, state="readonly", width=30, font=F, justify="right",
                                  values=[f"سورة {n} - {mv.ar_num(c)} آية" for i, n, c in self.chs])
        self.surah.grid(row=1, column=0, sticky="we"); self.surah.current(0)
        self.surah.bind("<<ComboboxSelected>>", self.on_surah)
        label(t, 2, "من آية")
        self.start = ttk.Spinbox(t, from_=1, to=7, width=8, font=F, justify="center")
        self.start.grid(row=2, column=0, sticky="e"); self.start.set(1)
        label(t, 3, "لآية")
        self.end = ttk.Spinbox(t, from_=1, to=7, width=8, font=F, justify="center")
        self.end.grid(row=3, column=0, sticky="e"); self.end.set(7)
        label(t, 4, "القارئ")
        self.reciter = ttk.Combobox(t, state="readonly", width=30, font=F, justify="right",
                                    values=[mv.RECITERS[k][1] for k in self.keys])
        self.reciter.grid(row=4, column=0, sticky="we"); self.reciter.current(0)
        label(t, 5, "طريقة الصوت")
        self.mode = ttk.Combobox(t, state="readonly", width=30, font=F, justify="right",
                                 values=["متواصل — السورة متل ما قرأها الشيخ", "آية آية — الطريقة القديمة"])
        self.mode.grid(row=5, column=0, sticky="we"); self.mode.current(0)
        self.mode.bind("<<ComboboxSelected>>", lambda _: self.mark_reciters())
        b1 = ttk.Button(t, text="🎬  اعمل الفيديو", command=self.run_quran)
        b1.grid(row=6, column=0, columnspan=2, sticky="we", pady=(14, 6))
        b2 = ttk.Button(t, text="🎲  آيات عشوائية جديدة (ما انعملت قبل)", style="Gold.TButton",
                        command=lambda: self.run_quran(random_pick=True))
        b2.grid(row=7, column=0, columnspan=2, sticky="we")
        b3 = ttk.Button(t, text="📖  السورة كاملة — فيديو عرضي ليوتيوب/فيسبوك", command=self.run_full_surah)
        b3.grid(row=8, column=0, columnspan=2, sticky="we", pady=(6, 0))
        b4 = ttk.Button(t, text="📚  القرآن كاملاً — كل سورة فيديو لحالها (من السورة المختارة)",
                        style="Gold.TButton", command=self.run_full_quran)
        b4.grid(row=9, column=0, columnspan=2, sticky="we", pady=(6, 0))
        # زر الإيقاف مش ضمن self.buttons حتى يضل شغّال وقت الشغل
        self.stop_btn = ttk.Button(t, text="⏹  وقّف بعد السورة الحالية", state="disabled",
                                   command=lambda: (setattr(self, "stop_all", True),
                                                    self.stop_btn.configure(state="disabled"),
                                                    self.status.configure(text="رح وقّف بعد ما تخلص السورة الحالية...")))
        self.stop_btn.grid(row=10, column=0, columnspan=2, sticky="we", pady=(6, 0))
        # النشر التلقائي: بس للسورة كاملة/القرآن كاملاً، وبس للسور اللي طلعت ✅ بالفحص (quran_build.py)
        # بينرفع «خاص» دايماً، وإنت بتخليه عام بإيدك من Studio
        self.publish = tk.BooleanVar()
        ttk.Checkbutton(t, text="📤 ارفع عيوتيوب (خاص) بعد الفحص ✅ — مع الغلاف وبمكانها بالقائمة",
                        variable=self.publish).grid(row=11, column=0, columnspan=2, sticky="e", pady=(10, 0))
        label(t, 12, "قائمة يوتيوب")
        row = ttk.Frame(t); row.grid(row=12, column=0, sticky="we")
        self.pl = ttk.Combobox(row, state="readonly", width=26, font=F, justify="right")
        self.pl.pack(side="right", fill="x", expand=True)
        ttk.Button(row, text="🔄", width=3, command=self.load_playlists).pack(side="left")
        self.buttons += [b1, b2, b3, b4]
        self.mark_reciters()

    def ayah_mode(self):
        return self.mode.current() == 1

    def mark_reciters(self):
        """القارئ اللي ما إله الطريقة المختارة بيطلع جنب اسمه بأي طريقة رح ينعمل."""
        i = self.reciter.current()
        ayah = self.ayah_mode()
        names = []
        for k in self.keys:
            name = mv.RECITERS[k][1]
            if ayah and k not in mv.AYAH_IDS:
                name += "   ⟳ متواصل بس"
            elif not ayah and not str(mv.RECITERS[k][0]).startswith("mq"):
                name += "   ▤ آية آية بس"
            names.append(name)
        self.reciter.configure(values=names); self.reciter.current(i)

    def on_surah(self, _=None, start=1, end=None):
        count = self.chs[self.surah.current()][2]
        self.start.configure(to=count); self.end.configure(to=count)
        self.start.set(start); self.end.set(end or min(count, 7))

    def run_full_surah(self):
        s, name, count = self.chs[self.surah.current()]
        rec, ayah = self.keys[self.reciter.current()], self.ayah_mode()
        if count > 60 and not messagebox.askyesno(
                "السورة كاملة", f"سورة {name} فيها {count} آية — الفيديو طويل وبياخد وقت ليجهز "
                "(ممكن نص ساعة أو أكتر). نبلش؟"):
            return
        self.on_surah(start=1, end=count)
        if self.publish.get():
            return self.publish_job(rec, s, s)
        self.start_job(lambda log: mv.make(s, 1, count, rec, log=log, wide=True, ayah=ayah))

    def run_full_quran(self):
        first = self.chs[self.surah.current()][0]
        rec, ayah = self.keys[self.reciter.current()], self.ayah_mode()
        name = mv.RECITERS[rec][1]
        if not messagebox.askyesno(
                "القرآن كاملاً", f"رح اعمل السور من سورة {self.chs[first - 1][1]} لآخر القرآن بصوت {name}، "
                "كل سورة فيديو عرضي لحالها مع وصفها وغلافها.\n\n"
                "السور اللي معمولة قبل بتنعدّى، فإذا وقّفت فيك تكمّل بعدين من نفس المكان.\n"
                "الشغل طويل كتير (ساعات). نبلش؟"):
            return
        self.stop_all = False
        self.stop_btn.configure(state="normal")
        if self.publish.get():
            return self.publish_job(rec, first, 114)

        def job(log):
            done, failed = [], []
            for s, sname, count in self.chs[first - 1:]:
                if self.stop_all:
                    break
                out = mv.out_path(s, 1, count, count, rec, True, ayah and rec in mv.AYAH_IDS)
                if out.exists() and out.with_name(out.stem + "_غلاف.png").exists():  # الغلاف آخر شي = خلصت كاملة
                    continue
                for attempt in (1, 2):  # إذا فشلت سورة (انقطاع طويل مثلاً) منعيدها مرة، وبعدين منكمّل
                    try:
                        mv.make(s, 1, count, rec, log=lambda m, s=s, n=sname: log(f"سورة {n} ({s}/114): {m}"),
                                wide=True, ayah=ayah)
                        done.append(sname); break
                    except Exception as e:
                        if attempt == 2:
                            failed.append(f"{sname}: {str(e)[:80]}")
            self.q.put(("pick", lambda: self.stop_btn.configure(state="disabled")))
            msg = f"خلصت {len(done)} سورة" + (" (وقّفت بطلبك)" if self.stop_all else "")
            if failed:
                msg += "\nما زبطت هدول (جرّبهن مرة تانية بعدين):\n" + "\n".join(failed)
            self.q.put(("pick", lambda: messagebox.showinfo("القرآن كاملاً", msg)))
            return mv.OUT
        self.start_job(job)

    def load_playlists(self):
        """بيجيب قوائم القناة من يوتيوب (أول مرة بيفتح المتصفح لتسجيل الدخول)."""
        if not (Path(__file__).parent / "client_secret.json").exists():
            return messagebox.showerror("النشر", "ناقص ملف client_secret.json بمجلد البرنامج")

        def job(log):
            import youtube_publish as yp
            log("عم جيب قوائم القناة...")
            names = yp.my_playlists()
            self.q.put(("pick", lambda: (self.pl.configure(values=names), names and self.pl.current(0))))
            return f"لقيت {len(names)} قائمة ✓ — اختار وحدة"
        self.start_job(job)

    def publish_job(self, rec, first, last):
        """بناء + فحص كل سورة + نشر الـ✅ عيوتيوب، عبر quran_build.py (التقرير بـoutput/تقرير_<القارئ>.md)."""
        if self.ayah_mode():
            return messagebox.showinfo("النشر", "النشر التلقائي بيشتغل بطريقة «متواصل» بس — غيّر طريقة الصوت.")
        if not (Path(__file__).parent / "client_secret.json").exists():
            return messagebox.showerror("النشر", "ناقص ملف client_secret.json بمجلد البرنامج")
        import subprocess
        if not self.pl.get():
            return messagebox.showinfo("النشر", "اختار قائمة يوتيوب أول (اضغط 🔄 لتجيب قوائم قناتك)")
        args = [sys.executable, "-W", "ignore", str(Path(__file__).parent / "quran_build.py"), rec, str(first),
                str(last), "--publish=private", "--playlist=" + self.pl.get()]

        def job(log):
            pr = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                  errors="ignore", cwd=Path(__file__).parent, creationflags=mv.NO_WINDOW)
            for line in pr.stdout:
                log(line.strip())
                if self.stop_all and line.startswith("سورة "):  # وقّف بعد السورة الحالية
                    pr.kill(); break
            pr.wait()
            self.q.put(("pick", lambda: self.stop_btn.configure(state="disabled")))
            return mv.OUT
        self.stop_all = False
        self.stop_btn.configure(state="normal")
        self.start_job(job)

    def run_quran(self, random_pick=False):
        rec, ayah = self.keys[self.reciter.current()], self.ayah_mode()
        if not random_pick:
            try:
                s, a, b = self.chs[self.surah.current()][0], int(self.start.get()), int(self.end.get())
            except ValueError:
                return messagebox.showerror("خطأ", "اكتب أرقام الآيات صح")
            if a > b:
                return messagebox.showerror("خطأ", "آية البداية لازم تكون قبل آية النهاية")

        def job(log):
            s_, a_, b_ = mv.pick_random(log) if random_pick else (s, a, b)
            if random_pick:
                self.q.put(("pick", lambda: (self.surah.current(s_ - 1), self.on_surah(start=a_, end=b_))))
            return mv.make(s_, a_, b_, rec, log=log, ayah=ayah)
        self.start_job(job)

    # ---------- الأذكار ----------
    def adhkar_tab(self, t):
        self.adhkar = [d for d in adhkar.load() if adhkar.usable(d)]
        self.sections = []
        for d in self.adhkar:
            if (d["chapter_id"], d["chapter"]) not in self.sections:
                self.sections.append((d["chapter_id"], d["chapter"]))
        label(t, 1, "القسم")
        self.section = ttk.Combobox(t, state="readonly", width=30, font=F, justify="right",
                                    values=[ALL] + [c for _, c in self.sections])
        self.section.grid(row=1, column=0, sticky="we")
        self.section.current(1 + next(i for i, (cid, _) in enumerate(self.sections) if cid == adhkar.MORNING_EVENING))
        self.section.bind("<<ComboboxSelected>>", self.on_section)
        label(t, 2, "الذكر")
        self.dhikr = ttk.Combobox(t, state="readonly", width=30, font=F, justify="right")
        self.dhikr.grid(row=2, column=0, sticky="we")
        self.on_section()
        ttk.Label(t, text=f"عندك {mv.ar_num(len(self.adhkar))} ذكر ودعاء من حصن المسلم",
                  font=("Segoe UI", 11)).grid(row=3, column=0, columnspan=2, pady=(6, 0))
        b1 = ttk.Button(t, text="🎬  اعمل فيديو الذكر", command=self.run_dhikr)
        b1.grid(row=5, column=0, columnspan=2, sticky="we", pady=(14, 6))
        b2 = ttk.Button(t, text="🎲  ذكر عشوائي جديد من هالقسم", style="Gold.TButton",
                        command=lambda: self.run_dhikr(random_pick=True))
        b2.grid(row=7, column=0, columnspan=2, sticky="we")
        self.buttons += [b1, b2]

    def section_id(self):
        i = self.section.current()
        return None if i == 0 else self.sections[i - 1][0]

    def on_section(self, _=None):
        cid = self.section_id()
        self.dhikr_list = [d for d in self.adhkar if cid is None or d["chapter_id"] == cid]
        done = {e[1] for e in mv.history() if e[0] == "dhikr"}
        self.dhikr["values"] = [("✓ " if d["id"] in done else "") + adhkar.clean(d)[0][:38] + "…"
                                for d in self.dhikr_list]
        self.dhikr.current(0)

    def run_dhikr(self, random_pick=False):
        cid, chosen = self.section_id(), self.dhikr_list[self.dhikr.current()]["id"]

        def job(log):
            did = adhkar.pick(cid, log) if random_pick else chosen
            return adhkar.make(did, log=log)
        self.start_job(job, after=self.on_section)

    # ---------- قصص الأنبياء ----------
    def stories_tab(self, t):
        for p in stories.PROPHETS:  # مجلد لكل نبي
            stories.folder(p)
        label(t, 1, "النبي")
        self.prophet = ttk.Combobox(t, state="readonly", width=30, font=F, justify="right",
                                    values=[f"{p} عليه السلام" if p != "محمد ﷺ" else p for p in stories.PROPHETS])
        self.prophet.grid(row=1, column=0, sticky="we"); self.prophet.current(0)
        self.prophet.bind("<<ComboboxSelected>>", lambda _: self.on_prophet())
        label(t, 2, "الحلقة")
        row = ttk.Frame(t); row.grid(row=2, column=0, sticky="we")
        self.episode = ttk.Combobox(row, state="readonly", width=20, font=F, justify="right")
        self.episode.pack(side="right", fill="x", expand=True)
        ttk.Button(row, text="➕ جديدة", command=self.new_episode).pack(side="left", padx=(0, 6))
        self.on_prophet()
        ttk.Label(t, text="طريقة الكتابة وعرض الآيات مشروحة جوّا ملف الحلقة",
                  font=("Segoe UI", 11)).grid(row=3, column=0, columnspan=2, pady=(6, 0))
        b0 = ttk.Button(t, text="✏️  اكتب / عدّل الحلقة", command=self.edit_episode)
        b0.grid(row=4, column=0, columnspan=2, sticky="we", pady=(12, 6))
        b1 = ttk.Button(t, text="📖  اقرأ للتسجيل (شاشة سوداء)", style="Gold.TButton", command=self.read_episode)
        b1.grid(row=5, column=0, columnspan=2, sticky="we", pady=(0, 6))
        b2 = ttk.Button(t, text="🎬  فيديوهات الآيات بهالحلقة (للمونتاج)", command=self.episode_videos)
        b2.grid(row=7, column=0, columnspan=2, sticky="we")
        self.buttons += [b0, b1, b2]

    def current_prophet(self):
        return stories.PROPHETS[self.prophet.current()]

    def on_prophet(self, select_last=False):
        self.eps = stories.episodes(self.current_prophet())
        self.episode["values"] = [p.stem for p in self.eps] or ["لا توجد حلقات بعد"]
        self.episode.current(len(self.eps) - 1 if select_last and self.eps else 0)

    def current_episode(self):
        if not self.eps:
            messagebox.showinfo("قصص الأنبياء", "ما في حلقات لهالنبي لسا — اكبس «➕ جديدة»")
            return None
        return self.eps[self.episode.current()]

    def new_episode(self):
        p = stories.new_episode(self.current_prophet())
        self.on_prophet(select_last=True)
        os.startfile(p)

    def edit_episode(self):
        p = self.current_episode()
        if p:
            os.startfile(p)

    def read_episode(self):
        p = self.current_episode()
        if p:
            self.start_job(lambda log: stories.reader_html(self.current_prophet(), p, log), open_result=True)

    def episode_videos(self):
        p = self.current_episode()
        if p:
            rec = self.keys[self.reciter.current()]
            self.start_job(lambda log: stories.ayah_videos(self.current_prophet(), p, rec, log), open_result=True)

    # ---------- تشغيل بالخلفية ----------
    def start_job(self, job, after=None, open_result=False):
        for w in self.buttons + [self.play]:
            w.configure(state="disabled")
        self.bar.start(12)
        self.after_job, self.open_result = after, open_result

        def work():
            log = lambda m: self.q.put(("log", m))
            try:
                self.q.put(("done", job(log)))
            except (ValueError, RuntimeError) as e:
                self.q.put(("err", str(e)))
            except Exception:
                self.q.put(("err", "صار خطأ (تأكد من الإنترنت):\n" + traceback.format_exc(limit=1)))
        threading.Thread(target=work, daemon=True).start()
        self.poll()

    def poll(self):
        while not self.q.empty():
            kind, val = self.q.get()
            if kind == "log":
                self.status.configure(text=val)
                continue
            if kind == "pick":  # نعرض اللي انختار بالخانات
                val()
                continue
            self.bar.stop()
            for w in self.buttons:
                w.configure(state="normal")
            if kind == "done":
                if isinstance(val, str):  # شغلة بلا ملف (مثل جلب قوائم يوتيوب): بس رسالة
                    self.status.configure(text=val)
                    return
                self.last = val
                self.status.configure(text=f"تم ✓ {val.name}")
                self.play.configure(state="normal")
                if self.open_result:  # صفحة القراءة أو مجلد فيديوهات الحلقة
                    os.startfile(val)
                if self.after_job:
                    self.after_job()
            else:
                self.status.configure(text="ما زبط ✗")
                messagebox.showerror("خطأ", val)
            return
        self.after(200, self.poll)


if __name__ == "__main__":
    App().mainloop()
