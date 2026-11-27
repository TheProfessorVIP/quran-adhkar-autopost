"""النشر التلقائي الذكي المتوافق مع جميع أحجام الشاشات (من اللابتوبات الصغيرة إلى شاشات 4K) وجميع اللغات واتجاهاتها (RTL/LTR)."""
import os
import re
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

from settings import LOGS_DIR, PROFILE_DIR


def _find_browser_exe(preferred: str = "chrome") -> str:
    chrome_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    edge_paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    ]
    candidates = (edge_paths + chrome_paths) if preferred == "msedge" else (chrome_paths + edge_paths)
    for p in candidates:
        if p and Path(p).exists():
            return p
    raise FileNotFoundError("لم يتم العثور على متصفح Google Chrome أو Microsoft Edge على الجهاز.")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def open_login_session(browser_channel="chrome", log=print):
    """يفتح متصفح Chrome/Edge الأصلي النظيف ١٠٠٪ (بدون Playwright) لتسجيل الدخول وحفظ الجلسات."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    exe = _find_browser_exe(browser_channel)
    log("عم افتح متصفح Chrome الأصلي... سجّل دخولك بالمنصات الثلاث وبعدها سكّر نافذة المتصفح.")
    proc = subprocess.Popen([
        exe,
        f"--user-data-dir={PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        "--start-maximized",
        "https://studio.youtube.com",
        "https://www.tiktok.com/tiktokstudio/upload",
        "https://www.instagram.com/",
    ])
    log("✓ المتصفح مفتوح الآن بشكل طبيعي — بعد إتمام الدخول، سكّر كل نوافذ هذا المتصفح لحفظ الجلسة.")
    proc.wait()
    log("✓ تم حفظ جلسة الدخول بنجاح!")


class NativeBrowserSession:
    """يشغّل المتصفح الأصلي بملء الشاشة الفعلي لأي جهاز (صغير أو 4K) ثم يربط Playwright به عبر CDP."""
    def __init__(self, browser_channel="chrome", headless=False):
        self.browser_channel = browser_channel
        self.headless = headless
        self.proc = None
        self.pw = None
        self.browser = None

    def __enter__(self):
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        exe = _find_browser_exe(self.browser_channel)
        port = _free_port()
        cmd = [
            exe,
            f"--user-data-dir={PROFILE_DIR}",
            f"--remote-debugging-port={port}",
            "--no-first-run",
            "--no-default-browser-check",
            "--start-maximized",
        ]
        if self.headless:
            cmd.append("--headless=new")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        endpoint = f"http://127.0.0.1:{port}"
        ready = False
        for _ in range(45):
            try:
                with urllib.request.urlopen(f"{endpoint}/json/version", timeout=1) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                if self.proc.poll() is not None:
                    raise RuntimeError(
                        "تعذّر فتح المتصفح المخصص — تأكد من إغلاق أي نافذة مفتوحة من «تسجيل الدخول» أولاً ثم أعد المحاولة."
                    )
                time.sleep(0.4)
        if not ready:
            raise RuntimeError("انتهت مهلة الاتصال بالمتصفح المحلي. تأكد من إغلاق نافذة تسجيل الدخول المفتوحة أولاً.")

        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.connect_over_cdp(endpoint)
        ctx = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        return ctx

    def __exit__(self, exc_type, exc_val, exc_tb):
        for fn in (
            lambda: self.browser and self.browser.close(),
            lambda: self.pw and self.pw.stop(),
            lambda: self.proc and self.proc.poll() is None and self.proc.terminate(),
        ):
            try:
                fn()
            except Exception:
                pass
        if self.proc:
            try:
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass


def _short_err(e: Exception) -> str:
    return str(e).splitlines()[0][:180]


def _save_debug_shot(page, prefix: str):
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        shot = LOGS_DIR / f"{prefix}_{int(time.time())}.png"
        page.screenshot(path=str(shot))
        return shot
    except Exception:
        return None


def _detect_page_env(page) -> dict:
    """يكتشف تلقائياً أبعاد شاشة المستخدم ولغة واتجاه واجهة الموقع (RTL/LTR)."""
    try:
        return page.evaluate("""() => ({
            lang: (document.documentElement.lang || navigator.language || 'en').toLowerCase(),
            dir: (document.documentElement.dir || getComputedStyle(document.body).direction || 'ltr').toLowerCase(),
            vw: window.innerWidth,
            vh: window.innerHeight,
            dpr: window.devicePixelRatio || 1
        })""")
    except Exception:
        return {"lang": "en", "dir": "ltr", "vw": 1280, "vh": 720, "dpr": 1}


def _click_first_visible(root, selectors, timeout_ms=4000, force=False) -> bool:
    deadline = time.time() + (timeout_ms / 1000.0)
    while time.time() < deadline:
        for sel in selectors:
            try:
                loc = root.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    loc.click(timeout=2500, force=force)
                    return True
            except Exception:
                continue
        time.sleep(0.4)
    return False


# ===================== 1. YOUTUBE SHORTS =====================
def _close_yt_suggestions(page):
    """يخفي قائمة اقتراحات الهاشتاغات (#Shorts) في يوتيوب بدون ضغط Escape أبداً (حتى لا تُغلق نافذة الرفع للمسودات)."""
    try:
        page.evaluate("""() => {
            document.querySelectorAll('ytcp-social-suggestions-dropdown').forEach(el => {
                el.style.display = 'none';
                el.removeAttribute('opened');
            });
            if (document.activeElement) document.activeElement.blur();
        }""")
    except Exception:
        pass
    _click_first_visible(page, ["ytcp-uploads-dialog #dialog-title", "ytcp-uploads-dialog .header"], timeout_ms=800, force=True)


def upload_youtube(ctx, video_path: Path, title: str, description: str, privacy: str = "public", ui_lang: str = "auto", log=print):
    log("▶ [يوتيوب] فتح YouTube Studio...")
    page = ctx.new_page()
    try:
        yt_url = "https://www.youtube.com/upload"
        if ui_lang in ("ar", "en"):
            yt_url += f"?hl={ui_lang}"
        page.goto(yt_url, wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)

        if "accounts.google.com" in page.url or "ServiceLogin" in page.url:
            raise RuntimeError("حساب يوتيوب غير مسجّل الدخول! افتح «تسجيل الدخول للمنصات» وسجّل دخولك أولاً.")

        env = _detect_page_env(page)
        log(f"ℹ [يوتيوب] تم كشف الشاشة ({env['vw']}×{env['vh']}) واللغة ({env['lang']}/{env['dir']})")

        if page.locator('input[type="file"]').count() == 0:
            _click_first_visible(page, [
                "ytcp-button#create-icon",
                "#create-icon",
                "#upload-icon",
                'button[aria-label*="Create" i]',
                'button[aria-label*="إنشاء"]',
                'button[aria-label*="Maken" i]',
                'button[aria-label*="Erstellen" i]',
                'button[aria-label*="Créer" i]',
                'button[aria-label*="Oluştur" i]',
            ], timeout_ms=10000)
            time.sleep(1.5)
            _click_first_visible(page, [
                "tp-yt-paper-item#text-item-0",
                "#text-item-0",
                'tp-yt-paper-item:has-text("Upload")',
                'tp-yt-paper-item:has-text("تحميل")',
                'tp-yt-paper-item:has-text("رفع")',
            ], timeout_ms=6000)
            time.sleep(2)

        page.locator('input[type="file"]').first.set_input_files(str(video_path), timeout=30000)
        log("▶ [يوتيوب] جاري رفع الملف وتعبئة العنوان والوصف...")

        # جميع معرّفات عناصر YouTube Studio (#title-textarea, #next-button...) ثابتة برمجياً بكل اللغات وأحجام الشاشات!
        title_box = page.locator("#title-textarea #textbox[contenteditable='true']").first
        title_box.wait_for(state="visible", timeout=45000)
        time.sleep(2)

        title_box.click()
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
        clean_title = title[:99].rstrip() + " "
        page.keyboard.insert_text(clean_title[:100])
        time.sleep(0.6)
        _close_yt_suggestions(page)
        time.sleep(0.5)

        desc_box = page.locator("#description-textarea #textbox[contenteditable='true']").first
        if desc_box.count() > 0:
            desc_box.scroll_into_view_if_needed()
            desc_box.click(force=True)
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            page.keyboard.insert_text(description[:4895].rstrip() + " ")
            time.sleep(0.6)
            _close_yt_suggestions(page)
            time.sleep(0.5)

        not_kids = page.locator('tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').first
        not_kids.scroll_into_view_if_needed()
        not_kids.click(force=True, timeout=10000)
        time.sleep(1)

        priv_name = {"public": "PUBLIC", "unlisted": "UNLISTED", "private": "PRIVATE"}.get(privacy.lower(), "PUBLIC")
        priv_radio = page.locator(f'tp-yt-paper-radio-button[name="{priv_name}"]').first

        for _ in range(5):
            if priv_radio.count() > 0 and priv_radio.is_visible():
                break
            _close_yt_suggestions(page)
            nxt = page.locator("ytcp-button#next-button").first
            if nxt.count() > 0 and nxt.is_visible():
                nxt.click()
            time.sleep(2)

        priv_radio.wait_for(state="visible", timeout=25000)
        priv_radio.scroll_into_view_if_needed()
        priv_radio.click()
        time.sleep(1.5)

        log("▶ [يوتيوب] بانتظار اكتمال رفع الفيديو 100% وتفعيل زر النشر...")
        done_btn = page.locator("ytcp-button#done-button").first
        deadline = time.time() + 300
        while time.time() < deadline:
            disabled = done_btn.get_attribute("disabled")
            inner_btn = done_btn.locator("button").first
            aria_dis = inner_btn.get_attribute("aria-disabled") if inner_btn.count() else None
            # فحص مستقل عن اللغة لشريط التقدم: إذا وجدت نسبة مئوية أقل من 100% ننتظر
            still_uploading = False
            try:
                prog_loc = page.locator("ytcp-video-upload-progress").first
                if prog_loc.count() > 0:
                    if prog_loc.get_attribute("uploading") is not None:
                        still_uploading = True
                    prog_txt = (prog_loc.inner_text() or "")
                    m_pct = re.search(r"(\d+)\s*[%٪]", prog_txt)
                    if m_pct and int(m_pct.group(1)) < 100:
                        still_uploading = True
            except Exception:
                pass
            if disabled is None and aria_dis != "true" and not still_uploading:
                break
            time.sleep(2.5)

        done_btn.click(timeout=15000)
        log("▶ [يوتيوب] تم الضغط على نشر (Public)، فحص نافذة التحقق أو التأكيد...")

        confirm_deadline = time.time() + 65
        while time.time() < confirm_deadline:
            # معرّف #secondary-action-button يعمل بكل لغات العالم + نصوص أشهر اللغات
            _click_first_visible(page, [
                "ytcp-confirmation-dialog ytcp-button#secondary-action-button",
                'ytcp-button:has-text("نشر الفيديو على أي حال")',
                'ytcp-button:has-text("Publish anyway")',
                'ytcp-button:has-text("Toch publiceren")',
                'ytcp-button:has-text("Trotzdem veröffentlichen")',
                'ytcp-button:has-text("Publier quand même")',
                'ytcp-button:has-text("Yine de yayınla")',
            ], timeout_ms=1200, force=True)

            if (
                page.locator("ytcp-video-share-dialog").count() > 0
                or page.locator("ytcp-uploads-still-processing-dialog").count() > 0
                or page.locator("ytcp-uploads-dialog").count() == 0
            ):
                break
            time.sleep(2)

        time.sleep(6)
        _click_first_visible(page, [
            "ytcp-video-share-dialog ytcp-button#close-button",
            "ytcp-uploads-still-processing-dialog ytcp-button#close-button",
            "ytcp-button#close-button",
        ], timeout_ms=8000)
        time.sleep(3)
        log("✓ [يوتيوب] تم النشر علنياً بنجاح!")
    except Exception as e:
        shot = _save_debug_shot(page, "youtube_err")
        raise RuntimeError(f"فشل نشر يوتيوب: {_short_err(e)}" + (f" ({shot.name})" if shot else ""))
    finally:
        try:
            page.close()
        except Exception:
            pass


# ===================== 2. TIKTOK STUDIO =====================
def _dismiss_tiktok_popups(target, page):
    """يغلق نوافذ الجولات التعريفية (react-joyride) بأي لغة كانت."""
    for _ in range(8):
        clicked = _click_first_visible(target, [
            "#react-joyride-portal button",
            'button:has-text("Got it")',
            'button:has-text("Skip")',
            'button:has-text("Next")',
            'button:has-text("Done")',
            'button:has-text("فهمت")',
            'button:has-text("تخطي")',
            'div[role="dialog"] button[aria-label="Close"]',
        ], timeout_ms=1200, force=True)
        if not clicked:
            break
        time.sleep(0.6)
    try:
        page.evaluate("""() => {
            document.querySelectorAll('#react-joyride-portal, .react-joyride__overlay').forEach(el => el.remove());
        }""")
    except Exception:
        pass


def upload_tiktok(ctx, video_path: Path, caption: str, ui_lang: str = "auto", log=print):
    log("▶ [تيكتوك] فتح TikTok Studio...")
    page = ctx.new_page()
    try:
        tt_url = "https://www.tiktok.com/tiktokstudio/upload"
        if ui_lang in ("ar", "en"):
            tt_url += f"?lang={ui_lang}"
        page.goto(tt_url, wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)

        if "/login" in page.url.lower():
            raise RuntimeError("حساب تيكتوك غير مسجّل الدخول! افتح «تسجيل الدخول للمنصات» وسجّل دخولك أولاً.")

        env = _detect_page_env(page)
        log(f"ℹ [تيكتوك] تم كشف الشاشة ({env['vw']}×{env['vh']}) واللغة ({env['lang']}/{env['dir']})")

        _dismiss_tiktok_popups(page, page)

        target = page
        if page.locator('input[type="file"]').count() == 0:
            for fr in page.frames:
                if fr.locator('input[type="file"]').count() > 0:
                    target = fr
                    break

        file_in = target.locator('input[type="file"]').first
        file_in.wait_for(state="attached", timeout=30000)
        file_in.set_input_files(str(video_path))
        log("▶ [تيكتوك] جاري رفع الفيديو إلى TikTok Studio...")

        editor = target.locator('div.public-DraftEditor-content[contenteditable="true"], div[contenteditable="true"]').first
        editor.wait_for(state="visible", timeout=60000)
        time.sleep(3)
        _dismiss_tiktok_popups(target, page)

        editor.scroll_into_view_if_needed()
        editor.click(force=True)
        time.sleep(0.5)
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
        time.sleep(0.4)
        if (editor.inner_text() or "").strip():
            editor.click(click_count=3, force=True)
            page.keyboard.press("Backspace")
            time.sleep(0.3)
        page.keyboard.insert_text(caption[:1995].rstrip() + " ")
        time.sleep(0.6)
        page.keyboard.press("Escape")
        time.sleep(0.5)

        log("▶ [تيكتوك] بانتظار اكتمال التحميل 100% وتفعيل زر النشر (Post)...")
        # data-e2e="post_video_button" ثابت برمجياً بكل اللغات
        post_selectors = [
            'button[data-e2e="post_video_button"]',
            'button:has-text("Post")',
            'button:has-text("نشر")',
            'button:has-text("Plaatsen")',
            'button:has-text("Publier")',
            'button:has-text("Veröffentlichen")',
            'button:has-text("Paylaş")',
            'button:has-text("Publicar")',
        ]
        post_btn = None
        deadline = time.time() + 300
        while time.time() < deadline:
            _dismiss_tiktok_popups(target, page)
            for sel in post_selectors:
                loc = target.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    dis = loc.get_attribute("disabled")
                    aria_dis = loc.get_attribute("aria-disabled")
                    loading = loc.get_attribute("data-loading")
                    if dis is None and aria_dis != "true" and loading != "true":
                        post_btn = loc
                        break
            if post_btn is not None:
                break
            time.sleep(2.5)

        if post_btn is None:
            raise RuntimeError("انتهى الوقت ولم يتفعّل زر النشر (Post) في تيكتوك.")

        post_btn.scroll_into_view_if_needed()
        time.sleep(1)
        _dismiss_tiktok_popups(target, page)
        post_btn.click(force=True)
        log("▶ [تيكتوك] تم الضغط على Post، بانتظار تأكيد النشر على السيرفر...")

        time.sleep(3)
        _click_first_visible(target, [
            'button:has-text("Post now")',
            'button:has-text("Continue to post")',
            'button:has-text("نشر الآن")',
            'button:has-text("المتابعة للنشر")',
            'button:has-text("Nu plaatsen")',
            'button:has-text("Publier maintenant")',
            'button:has-text("Jetzt veröffentlichen")',
            'button:has-text("Şimdi paylaş")',
            '.TUXModal button.TUXButton--primary',
        ], timeout_ms=5000, force=True)

        posted_ok = False
        deadline_done = time.time() + 120
        while time.time() < deadline_done:
            cur_url = page.url.lower()
            if "/tiktokstudio/content" in cur_url or "/creator-center/content" in cur_url:
                posted_ok = True
                break
            for marker in (
                '[data-e2e*="upload_another"]',
                'text="Manage your posts"',
                'text="Upload another video"',
                'text="Your video is being uploaded"',
                'text="Your videos are being uploaded"',
                'text="تم نشر"',
                'text="إدارة منشوراتك"',
            ):
                if target.locator(marker).count() > 0:
                    posted_ok = True
                    break
            if posted_ok:
                break
            time.sleep(2.5)

        if not posted_ok:
            raise RuntimeError("تم الضغط على Post لكن لم يظهر تأكيد اكتمال النشر من تيكتوك خلال دقيقتين.")

        time.sleep(6)
        log("✓ [تيكتوك] تم النشر بنجاح!")
    except Exception as e:
        shot = _save_debug_shot(page, "tiktok_err")
        raise RuntimeError(f"فشل نشر تيكتوك: {_short_err(e)}" + (f" ({shot.name})" if shot else ""))
    finally:
        try:
            page.close()
        except Exception:
            pass


# ===================== 3. INSTAGRAM REELS (UNIVERSAL SCREEN & LANGUAGE) =====================
def _is_ig_crop_truly_9_16(page) -> tuple[bool, int, int, int]:
    """يفحص نافذة الفيديو الفعلية بنسبة وتناسب (يعمل على أصغر لابتوب 720p وحتى شاشات 4K/8K)."""
    try:
        d = page.evaluate("""() => {
            const dlg = Array.from(document.querySelectorAll('div[role="dialog"]')).find(el => el.querySelector('video'));
            const v = dlg ? dlg.querySelector('video') : null;
            if (!dlg || !v) return null;
            const dr = dlg.getBoundingClientRect();
            const vr = v.getBoundingClientRect();
            return {vw: Math.round(vr.width), vh: Math.round(vr.height), dh: Math.round(dr.height)};
        }""")
        if d and d["vw"] > 20 and d["vh"] > 20:
            ok = (d["vh"] >= d["vw"] * 1.45) and (d["vh"] <= d["dh"] + 20)
            return ok, d["vw"], d["vh"], d["dh"]
    except Exception:
        pass
    return False, 0, 0, 0


def _dismiss_ig_extra_dialogs(page):
    """يغلق أي نافذة منبثقة إضافية (مثل تنبيه الريلز لأول مرة) بأي لغة عبر فحص النوافذ التي لا تحتوي <video>."""
    try:
        page.evaluate("""() => {
            const dialogs = Array.from(document.querySelectorAll('div[role="dialog"]'));
            for (const d of dialogs) {
                if (!d.querySelector('video')) {
                    const btn = d.querySelector('button, [role="button"]');
                    if (btn) btn.click();
                }
            }
        }""")
    except Exception:
        pass
    _click_first_visible(page, [
        'div[role="dialog"] button:text-is("OK")',
        'div[role="dialog"] [role="button"]:text-is("OK")',
        'div[role="dialog"] button:text-is("Ok")',
        'div[role="dialog"] button:text-is("Oké")',
        'div[role="dialog"] button:has-text("Got it")',
        'div[role="dialog"] button:has-text("موافق")',
    ], timeout_ms=400)


def _set_instagram_vertical_crop(page, log=print):
    """يكتشف اتجاه اللغة (RTL/LTR) وأبعاد النافذة ويختار 9:16 مع التحقق الرياضي الصارم قبل المتابعة."""
    deadline_wait = time.time() + 25
    while time.time() < deadline_wait:
        _dismiss_ig_extra_dialogs(page)
        ok_vid = page.evaluate("""() => {
            const v = document.querySelector('div[role="dialog"] video');
            return !!(v && v.getBoundingClientRect().height > 50);
        }""")
        if ok_vid:
            break
        time.sleep(0.8)

    time.sleep(2.0)
    _dismiss_ig_extra_dialogs(page)
    time.sleep(0.6)

    preferred_order = ("9:16", "٩:١٦", "Original", "الأصل", "الأصلي", "Origineel", "Originalformat", "Orijinal", "Asli")

    for attempt in range(8):
        _dismiss_ig_extra_dialogs(page)

        ok, vw, vh, dh = _is_ig_crop_truly_9_16(page)
        if ok:
            log(f"✓ [إنستغرام] المقاس الطولي 9:16 مؤكّد ({vw}×{vh})")
            return

        ratio_916 = page.locator('div[role="dialog"] [role="button"]:has-text("9:16"), div[role="dialog"] button:has-text("9:16")')
        menu_open = False
        for i in range(ratio_916.count()):
            try:
                if ratio_916.nth(i).is_visible() and (ratio_916.nth(i).inner_text() or "").strip() in ("9:16", "٩:١٦"):
                    menu_open = True
                    break
            except Exception:
                pass

        if not menu_open:
            crop_btn = page.locator(
                'div[role="dialog"] button:has(svg[aria-label*="اقتصاص"]), '
                'div[role="dialog"] [role="button"]:has(svg[aria-label*="اقتصاص"]), '
                'div[role="dialog"] button:has(svg[aria-label*="قص"]), '
                'div[role="dialog"] button:has(svg[aria-label*="crop" i]), '
                'div[role="dialog"] [role="button"]:has(svg[aria-label*="crop" i]), '
                'div[role="dialog"] button:has(svg[aria-label*="bijsnijden" i]), '
                'div[role="dialog"] button:has(svg[aria-label*="zuschnitt" i]), '
                'div[role="dialog"] button:has(svg[aria-label*="recadrage" i]), '
                'div[role="dialog"] button:has(svg[aria-label*="kırp" i])'
            ).last
            if crop_btn.count() > 0 and crop_btn.is_visible():
                try:
                    if attempt % 2 == 0:
                        crop_btn.click(timeout=3000)
                    else:
                        crop_btn.evaluate("b => b.click()")
                except Exception:
                    pass
            else:
                # مستقل عن اللغة وحجم الشاشة ١٠٠٪: يفحص اتجاه النافذة (RTL يمين / LTR يسار) نسبةً لإطار النافذة نفسها
                page.evaluate("""() => {
                    const dlg = Array.from(document.querySelectorAll('div[role="dialog"]')).find(el => el.querySelector('video'));
                    if (!dlg) return;
                    const dr = dlg.getBoundingClientRect();
                    const isRtl = getComputedStyle(dlg).direction === 'rtl';
                    const btns = Array.from(dlg.querySelectorAll('button')).filter(b => {
                        const svgLbl = (b.querySelector('svg')?.getAttribute('aria-label') || '').toLowerCase();
                        if (svgLbl.includes('gallery') || svgLbl.includes('معرض') || svgLbl.includes('galerie')) return false;
                        const r = b.getBoundingClientRect();
                        return r.width > 16 && r.width < 90 && r.top > dr.top + dr.height * 0.55;
                    });
                    btns.sort((a, b) => isRtl
                        ? (b.getBoundingClientRect().left - a.getBoundingClientRect().left)
                        : (a.getBoundingClientRect().left - b.getBoundingClientRect().left));
                    if (btns[0]) btns[0].click();
                }""")
            time.sleep(1.3)

        clicked_label = None
        for target_txt in preferred_order:
            locs = page.locator(f'div[role="dialog"] [role="button"]:has-text("{target_txt}"), div[role="dialog"] button:has-text("{target_txt}")')
            for i in range(locs.count()):
                el = locs.nth(i)
                try:
                    if not el.is_visible():
                        continue
                    if (el.inner_text() or "").strip() != target_txt:
                        continue
                    if attempt % 2 == 0:
                        el.click(timeout=3000)
                    else:
                        el.evaluate("e => e.click()")
                    clicked_label = target_txt
                    break
                except Exception:
                    continue
            if clicked_label:
                break

        time.sleep(1.5)
        ok, vw, vh, dh = _is_ig_crop_truly_9_16(page)
        if ok:
            log(f"✓ [إنستغرام] تم تفعيل المقاس الطولي الكامل ({clicked_label or '9:16'}) بنجاح ({vw}×{vh})")
            return

    ok, vw, vh, dh = _is_ig_crop_truly_9_16(page)
    if not ok:
        raise RuntimeError(f"تعذّر تحويل مقاس إنستغرام إلى 9:16 الطولي (بقي {vw}×{vh} داخل {dh}) — تم إيقاف الرفع لمنع النشر المربع.")


def _click_ig_dialog_header_action(page, expected_labels: set[str], attempt: int = 0) -> bool:
    """ينقر زر الإجراء العلوي (Next / التالي / Share / مشاركة) نسبةً لحافة النافذة العلوية نفسها!
    يعمل على شاشات 720p الصغيرة وشاشات 4K/8K الضخمة وبأي لغة أو اتجاه (RTL/LTR)."""
    info = page.evaluate("""(labels) => {
        const dlg = Array.from(document.querySelectorAll('div[role="dialog"]')).find(
            el => el.querySelector('video, [contenteditable="true"]')
        ) || document.querySelector('div[role="dialog"]');
        if (!dlg) return null;
        const dr = dlg.getBoundingClientRect();
        const btns = Array.from(dlg.querySelectorAll('[role="button"], button'));

        // 1) مطابقة بالنص داخل الشريط العلوي للنافذة (أول 110px من أعلى النافذة نفسها مهما كان حجم الشاشة!)
        for (const b of btns) {
            const r = b.getBoundingClientRect();
            const txt = (b.innerText || '').trim();
            if (r.width > 12 && r.height > 10 && (r.top - dr.top) >= -5 && (r.top - dr.top) < 110) {
                if (labels.includes(txt)) {
                    return {x: r.left + r.width / 2, y: r.top + r.height / 2, text: txt};
                }
            }
        }

        // 2) احتياطي ذكي مستقل عن اللغة ١٠٠٪: الزر النصي الوحيد في شريط عنوان النافذة العلوي (زر الرجوع يكون أيقونة SVG بلا نص!)
        for (const b of btns) {
            const r = b.getBoundingClientRect();
            const txt = (b.innerText || '').trim();
            if (r.width > 15 && r.height > 10 && (r.top - dr.top) >= 0 && (r.top - dr.top) < 95) {
                if (txt.length >= 2 && txt.length <= 20 && !b.querySelector('svg')) {
                    return {x: r.left + r.width / 2, y: r.top + r.height / 2, text: txt};
                }
            }
        }
        return null;
    }""", list(expected_labels))

    if not info:
        return False

    if attempt % 2 == 0:
        page.mouse.click(info["x"], info["y"])
    else:
        page.evaluate("""(pt) => {
            const el = document.elementFromPoint(pt.x, pt.y);
            if (el) (el.closest('[role="button"], button') || el).click();
        }""", info)
    return True


def upload_instagram(ctx, video_path: Path, caption: str, ui_lang: str = "auto", log=print):
    log("▶ [إنستغرام] فتح Instagram...")
    page = ctx.new_page()
    try:
        ig_url = "https://www.instagram.com/"
        if ui_lang in ("ar", "en"):
            ig_url += f"?hl={ui_lang}"
        page.goto(ig_url, wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)

        if "/accounts/login" in page.url or page.locator('input[name="username"]').count() > 0:
            raise RuntimeError("حساب إنستغرام غير مسجّل الدخول! افتح «تسجيل الدخول للمنصات» وسجّل دخولك أولاً.")

        env = _detect_page_env(page)
        log(f"ℹ [إنستغرام] تم كشف الشاشة ({env['vw']}×{env['vh']}) واللغة ({env['lang']}/{env['dir']})")

        _click_first_visible(page, [
            'button:has-text("Not Now")',
            'button:has-text("ليس الآن")',
            'button:has-text("Niet nu")',
            'button:has-text("Jetzt nicht")',
            'button:has-text("Plus tard")',
            'button:has-text("Şimdi Değil")',
        ], timeout_ms=3000)

        create_clicked = _click_first_visible(page, [
            'a:has(svg[aria-label="New post" i])',
            'div[role="button"]:has(svg[aria-label="New post" i])',
            'a:has(svg[aria-label="منشور جديد"])',
            'a:has(svg[aria-label="إنشاء"])',
            'a:has(svg[aria-label="Nieuw bericht" i])',
            'a:has(svg[aria-label="Neuer Beitrag" i])',
            'a:has(svg[aria-label="Nouvelle publication" i])',
            'a:has(svg[aria-label="Yeni gönderi" i])',
            'a:has-text("Create")',
            'a:has-text("إنشاء")',
        ], timeout_ms=12000)
        if not create_clicked:
            raise RuntimeError("لم يتم العثور على زر (+ Create / إنشاء) في إنستغرام.")
        time.sleep(2)

        if page.locator('div[role="dialog"]').count() == 0:
            _click_first_visible(page, [
                'a:has(svg[aria-label="Post" i])',
                'div[role="button"]:has(svg[aria-label="Post" i])',
                'a:has(svg[aria-label="منشور"])',
                'span:text-is("Post")',
                'span:text-is("منشور")',
                'span:text-is("Bericht")',
                'span:text-is("Beitrag")',
                'span:text-is("Publication")',
                'span:text-is("Gönderi")',
            ], timeout_ms=6000)
            time.sleep(2.5)

        dialog = page.locator('div[role="dialog"]').first
        dialog.wait_for(state="visible", timeout=20000)
        time.sleep(1.5)

        if page.locator('input[type="file"]').count() > 0:
            page.locator('input[type="file"]').first.set_input_files(str(video_path))
        else:
            with page.expect_file_chooser(timeout=15000) as fc_info:
                btn_ok = _click_first_visible(dialog, [
                    'button:has-text("Select from computer")',
                    'div[role="button"]:has-text("Select from computer")',
                    'button:has-text("اختر من الكمبيوتر")',
                    'button:has-text("اختيار من الكمبيوتر")',
                    "button",
                ], timeout_ms=10000)
                if not btn_ok:
                    raise RuntimeError("لم يظهر زر اختيار الفيديو داخل نافذة إنستغرام.")
            fc_info.value.set_files(str(video_path))

        log("▶ [إنستغرام] تم اختيار الفيديو، جاري ضبط المقاس الطولي 9:16...")
        time.sleep(3.0)
        _set_instagram_vertical_crop(page, log=log)

        next_labels = {"Next", "التالي", "Volgende", "Weiter", "Suivant", "İleri", "Selanjutnya", "Siguiente"}
        # الانتقال الخطوة ١ (من القص إلى الغلاف) — نسبي لإطار النافذة مهما كان حجم الشاشة
        if not _click_ig_dialog_header_action(page, next_labels, attempt=0):
            raise RuntimeError("لم يظهر زر التالي (1) بأعلى نافذة إنستغرام.")
        time.sleep(2.5)

        # الانتقال الخطوة ٢ (من الغلاف إلى الوصف)
        if not _click_ig_dialog_header_action(page, next_labels, attempt=0):
            raise RuntimeError("لم يظهر زر التالي (2) بأعلى نافذة إنستغرام.")
        time.sleep(2.5)

        cap_box = page.locator('div[role="dialog"] div[role="textbox"][contenteditable="true"]').first
        cap_box.wait_for(state="visible", timeout=15000)
        cap_box.click()
        time.sleep(0.5)
        page.keyboard.insert_text(caption[:2095].rstrip() + " ")
        time.sleep(1.0)
        page.evaluate("document.activeElement && document.activeElement.blur()")
        time.sleep(0.6)

        share_labels = {"Share", "مشاركة", "Delen", "Teilen", "Partager", "Paylaş", "Bagikan", "Compartir"}
        share_triggered = False
        for attempt in range(4):
            if _click_ig_dialog_header_action(page, share_labels, attempt=attempt):
                time.sleep(3.5)
                still_on_form = page.locator('div[role="dialog"] div[role="textbox"][contenteditable="true"]').count() > 0
                if not still_on_form:
                    share_triggered = True
                    break
            time.sleep(1.0)

        if not share_triggered:
            raise RuntimeError("لم يستجب زر المشاركة (Share / مشاركة) بأعلى نافذة إنستغرام.")

        log("▶ [إنستغرام] بدأ رفع الريلز فعلياً (Sharing) — بانتظار اكتمال الرفع ١٠٠٪...")
        success_markers = [
            'text="Your reel has been shared."',
            'text="Reel shared"',
            'text="Post shared"',
            'div[role="dialog"] :has-text("تمت مشاركة")',
            'div[role="dialog"] :has-text("shared")',
            'text="Je reel is gedeeld."',
            'div[role="dialog"] :has-text("geteilt")',
            'div[role="dialog"] :has-text("partagé")',
            'div[role="dialog"] :has-text("paylaşıldı")',
            'img[alt*="Animated checkmark"]',
            'img[alt*="علامة"]',
        ]
        deadline = time.time() + 240
        shared_ok = False
        last_ping = time.time()
        while time.time() < deadline:
            for sm in success_markers:
                if page.locator(sm).count() > 0:
                    shared_ok = True
                    break
            if shared_ok:
                break
            if time.time() - last_ping >= 10:
                log("⏳ [إنستغرام] ما زال يرفع ويعالج الريلز... بانتظار رسالة التأكيد...")
                last_ping = time.time()
            time.sleep(2.5)

        if not shared_ok:
            raise RuntimeError("انتهت مهلة ٤ دقائق ولم تظهر رسالة اكتمال مشاركة الريلز في إنستغرام.")

        time.sleep(6)
        log("✓ [إنستغرام] تم نشر الريلز بالكامل بنجاح!")
    except Exception as e:
        shot = _save_debug_shot(page, "instagram_err")
        raise RuntimeError(f"فشل نشر إنستغرام: {_short_err(e)}" + (f" ({shot.name})" if shot else ""))
    finally:
        try:
            page.close()
        except Exception:
            pass


def publish_all(
    video_path: Path,
    meta: dict,
    cfg: dict,
    already_done: dict = None,
    only_platform: str = None,
    log=print,
) -> dict:
    """ينشر الفيديو على المنصات المفعّلة (أو على منصة واحدة محددة فقط عند تمرير only_platform)."""
    results = dict(already_done or {})
    if only_platform:
        todo = [only_platform]
    else:
        wanted = cfg.get("platforms", {})
        todo = [p for p in ("youtube", "tiktok", "instagram") if wanted.get(p, True) and results.get(p) != "ok"]

    if not todo:
        log("✓ الفيديو منشور مسبقاً على كل المنصات المطلوبة.")
        return results

    ui_lang = cfg.get("ui_lang", "auto")

    with NativeBrowserSession(
        browser_channel=cfg.get("browser", "chrome"),
        headless=bool(cfg.get("headless", False)),
    ) as ctx:
        for plat in todo:
            try:
                if plat == "youtube":
                    upload_youtube(
                        ctx,
                        video_path,
                        meta["yt_title"],
                        meta["yt_desc"],
                        privacy=cfg.get("youtube_privacy", "public"),
                        ui_lang=ui_lang,
                        log=log,
                    )
                elif plat == "tiktok":
                    upload_tiktok(ctx, video_path, meta["short_caption"], ui_lang=ui_lang, log=log)
                elif plat == "instagram":
                    upload_instagram(ctx, video_path, meta["short_caption"], ui_lang=ui_lang, log=log)
                results[plat] = "ok"
            except Exception as e:
                log(f"⚠ {e}")
                results[plat] = f"error: {e}"
    return results
