"""
note_checker_ai_full.py

All-in-one desktop app for checking banknote serials and images.
Features:
 - customtkinter GUI (desktop, not browser)
 - user-entered OpenAI API key (used for analysis if provided)
 - image upload, batch folder analyze
 - country selector & currency conversion (demo rates)
 - note condition selector (affects estimated value)
 - heuristic fallback analyzer when OpenAI not available
 - export: JSON, PNG report, PDF
 - history panel with favorites & export
 - simulated market trend chart export
 - image rotate before analyze
 - session autosave/restore
 - undo last action, mark favorites, keyboard shortcuts, help panel
 - threaded analysis so UI remains responsive

Install:
    pip install customtkinter pillow openai pyperclip reportlab

Run:
    python note_checker_ai_full.py
"""

import os
import io
import json
import random
import threading
import time
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageTk, ImageDraw, ImageFont

try:
    import openai
except Exception:
    openai = None  # If not installed, app will still work with heuristics

import customtkinter as ctk
from tkinter import filedialog, messagebox
import pyperclip
import webbrowser

# -------------------------
# Configuration / Globals
# -------------------------
APP_TITLE = "💵 Rare Note Checker — Desktop AI"
SESSION_FILE = "note_checker_session.json"
HISTORY_FILE = "note_checker_history.json"
REPORTS_DIR = "note_reports"

# Demo/static currency rates (USD base). Replace with live API if you want up-to-date rates.
CURRENCY_RATES = {
    "United States": ("USD", 1.00),
    "United Kingdom": ("GBP", 0.78),
    "Eurozone": ("EUR", 0.92),
    "India": ("INR", 83.5),
    "Nepal": ("NPR", 131.0),
    "Japan": ("JPY", 156.0),
    "Australia": ("AUD", 1.5),
    "Canada": ("CAD", 1.35),
    "China": ("CNY", 7.3),
    "Brazil": ("BRL", 5.1)
}
COUNTRY_LIST = list(CURRENCY_RATES.keys())

RARITY_LEVELS = ["Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythical"]
NOTE_CONDITIONS = ["Mint", "Near Mint", "Circulated", "Damaged"]

history = []  # in-memory history (list of dicts)
undo_stack = []  # store last states for undo

# -------------------------
# Helper: persistence
# -------------------------
def save_session(session_data):
    try:
        with open(SESSION_FILE, "w", encoding="utf-8") as f:
            json.dump(session_data, f, indent=2)
    except Exception:
        pass

def load_session():
    if not os.path.exists(SESSION_FILE):
        return None
    try:
        with open(SESSION_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def save_history_file():
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except Exception:
        pass

# -------------------------
# Analysis functions
# -------------------------
def heuristic_analyze(note_number: str, country: str, condition: str, image_path: str):
    """Local heuristic estimator: returns structured dict."""
    score = 30
    if note_number:
        score += (len(note_number) * 2) % 50
        # sequential numbers / repeated patterns boost score
        if any(note_number.count(ch) > max(2, len(note_number)//6) for ch in set(note_number)):
            score += 8
        # patterns like AAAA or repeating blocks
        if len(set(note_number)) < max(3, len(note_number)//3):
            score += 6
    if condition == "Mint":
        score += 18
    elif condition == "Damaged":
        score -= 12
    if image_path:
        try:
            size = os.path.getsize(image_path)
            if size > 300_000:
                score += 6
            elif size < 40_000:
                score -= 4
        except Exception:
            pass
    # country modifier (demo)
    if country in ["United States", "United Kingdom", "Eurozone"]:
        score += 4
    elif country in ["Nepal", "India", "Brazil"]:
        score -= 2

    score = int(max(0, min(100, score + random.randint(-6, 8))))
    idx = (score * len(RARITY_LEVELS)) // 101
    idx = min(len(RARITY_LEVELS)-1, idx)
    rarity = RARITY_LEVELS[idx]
    # value heuristic
    base = random.randint(10, 200)
    multiplier = idx + 1
    estimated_usd = int(base * multiplier + (len(note_number) % 10) * 2 if note_number else base * multiplier)
    confidence = int(max(10, min(98, score + random.randint(-10, 10))))

    suggested_channel = random.choice(["Online auction", "Specialist dealer", "Collector marketplace", "Local fair"])
    explanation = "Heuristic analysis (no remote AI). Conservative estimate."

    return {
        "rarity": rarity,
        "rarity_score": score,
        "estimated_usd": estimated_usd,
        "confidence": confidence,
        "suggested_channel": suggested_channel,
        "explanation": explanation,
        "analysis_source": "heuristic"
    }

def openai_analyze_text(note_number: str, country: str, condition: str, image_path: str, model="gpt-4o-mini"):
    """
    Attempt to call OpenAI ChatCompletion to get JSON analysis.
    NOTE: this function sends text-only prompts. Full image understanding via OpenAI vision models
    requires an image-capable model & SDK support — this code does not assume that is present.
    If openai module or key is missing, raise RuntimeError.
    """
    if openai is None:
        raise RuntimeError("OpenAI SDK not installed.")
    if not getattr(openai, "api_key", None):
        raise RuntimeError("OpenAI API key not set in session.")
    # Build prompt asking for JSON only
    prompt = (
        "You are an expert numismatist and banknote evaluator.\n"
        "Given the inputs, return a JSON object (no extra text) with keys:\n"
        "rarity (text), rarity_score (0-100), estimated_usd (integer), confidence (0-100), suggested_channel (text), explanation (text).\n"
        "Inputs:\n"
        f"- Note serial/number: {note_number or '<none>'}\n"
        f"- Country: {country}\n"
        f"- Condition: {condition}\n"
        f"- Image provided: {'yes' if image_path else 'no'}\n"
        "If an image is provided but you can't view it, say so in explanation and give conservative estimates.\n"
        "Be concise. Output valid JSON only."
    )
    try:
        # ChatCompletion usage (older/newer APIs vary) — use ChatCompletion if available
        # We'll handle both possibilities: openai.ChatCompletion.create or openai.Completion (fallback).
        resp = None
        if hasattr(openai, "ChatCompletion"):
            # Some users may need to change model to one available in their account.
            resp = openai.ChatCompletion.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=300,
                temperature=0.2
            )
            text = resp.choices[0].message.content.strip()
        else:
            # fallback to Completion endpoint
            resp = openai.Completion.create(
                engine=model,
                prompt=prompt,
                max_tokens=300,
                temperature=0.2
            )
            text = resp.choices[0].text.strip()

        # extract first JSON-looking substring
        import re, json as _json
        m = re.search(r"(\{[\s\S]*\})", text)
        json_text = m.group(1) if m else text
        data = _json.loads(json_text)
        # normalize fields
        data["rarity_score"] = int(data.get("rarity_score", 50))
        data["estimated_usd"] = int(data.get("estimated_usd", 0))
        data["confidence"] = int(data.get("confidence", 50))
        data["analysis_source"] = "openai"
        return data
    except Exception as e:
        # bubble up to caller to allow fallback
        raise RuntimeError(f"OpenAI analysis failed: {e}")

# -------------------------
# Report generation
# -------------------------
def export_report_png(result: dict, image_path: str, out_path: str):
    """Generate a report PNG combining text and the note image (if available)."""
    W, H = 1000, 600
    bg = Image.new("RGB", (W, H), (12, 18, 30))
    draw = ImageDraw.Draw(bg)
    try:
        f_title = ImageFont.truetype("DejaVuSans-Bold.ttf", 26)
        f_body = ImageFont.truetype("DejaVuSans.ttf", 16)
    except Exception:
        f_title = ImageFont.load_default()
        f_body = ImageFont.load_default()

    draw.text((24, 18), "Rare Note Checker — Report", font=f_title, fill=(255, 215, 0))
    draw.text((24, 52), f"Generated: {datetime.utcnow().isoformat()} UTC", font=f_body, fill=(200, 200, 200))
    y = 92
    left_x = 24
    for k in ["note_number", "country", "condition", "rarity", "rarity_score", "estimated_usd", "estimated_local", "confidence", "suggested_channel"]:
        if k in result:
            draw.text((left_x, y), f"{k}: {result.get(k)}", font=f_body, fill=(230, 230, 230))
            y += 22
    y += 8
    draw.text((left_x, y), "Explanation:", font=f_body, fill=(230, 230, 230))
    y += 18
    explanation = result.get("explanation", "")
    # naive wrap
    wrap = 70
    for i in range(0, len(explanation), wrap):
        draw.text((left_x, y), explanation[i:i+wrap], font=f_body, fill=(200, 200, 200))
        y += 18

    # image on right
    if image_path and os.path.exists(image_path):
        try:
            im = Image.open(image_path).convert("RGB")
            im.thumbnail((420, 420))
            bg.paste(im, (W - im.width - 24, 120))
        except Exception:
            pass

    bg.save(out_path)

def export_trend_chart(result: dict, out_path: str):
    """Create a small simulated price trend chart (PNG) — demo only."""
    W, H = 600, 320
    bg = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(bg)
    try:
        f = ImageFont.truetype("DejaVuSans.ttf", 12)
    except Exception:
        f = ImageFont.load_default()

    # simulate 12 months of price based on estimated_usd with volatility
    base = result.get("estimated_usd", 50)
    points = []
    for m in range(12):
        noise = random.uniform(-0.15, 0.2)
        val = max(1, base * (1 + noise) * (1 + 0.05 * (m/11)))
        points.append(val)
    # map to plot
    minv, maxv = min(points), max(points)
    pad = 40
    def mapx(i): return pad + i * (W - 2*pad) / 11
    def mapy(v): return H - pad - (v - minv) * (H - 2*pad) / (maxv - minv + 1e-6)
    # axes
    draw.line((pad, pad, pad, H-pad), fill=(0,0,0))
    draw.line((pad, H-pad, W-pad, H-pad), fill=(0,0,0))
    # line
    for i in range(11):
        draw.line((mapx(i), mapy(points[i]), mapx(i+1), mapy(points[i+1])), fill=(255,0,0), width=2)
    # labels
    draw.text((10, 6), "Price trend (simulated)", font=f, fill=(0,0,0))
    draw.text((W-110, H-24), f"Est: ${base}", font=f, fill=(0,0,0))
    bg.save(out_path)

# -------------------------
# Utility
# -------------------------
def ensure_reports_dir():
    Path(REPORTS_DIR).mkdir(exist_ok=True)

def auto_detect_country_from_serial(serial: str):
    """Very naive heuristic to guess country from serial patterns (demo)."""
    if not serial:
        return None
    s = serial.upper()
    # some USD notes often have letters+numbers; euro digits only? naive
    if any(ch.isalpha() for ch in s) and any(ch.isdigit() for ch in s):
        return "United States"
    if s.startswith("INR") or "RS" in s:
        return "India"
    if s.startswith("NPR"):
        return "Nepal"
    if s.startswith("JP"):
        return "Japan"
    return None

# -------------------------
# GUI App
# -------------------------
class NoteCheckerApp:
    def __init__(self, root):
        self.root = root
        root.title(APP_TITLE)
        root.geometry("1100x720")
        root.minsize(980, 620)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")

        # session state
        self.openai_key_session = None  # in-memory only
        self.last_result = None
        self.current_image_path = None
        self.batch_paths = []

        # top frame (inputs)
        topf = ctk.CTkFrame(root)
        topf.pack(fill="x", padx=12, pady=(12,6))

        self.label_title = ctk.CTkLabel(topf, text="💵 Rare Note Checker (Desktop AI)", font=("Arial", 22, "bold"))
        self.label_title.grid(row=0, column=0, columnspan=6, sticky="w", padx=6)

        self.entry_serial = ctk.CTkEntry(topf, placeholder_text="Enter note serial/number (optional)", width=420)
        self.entry_serial.grid(row=1, column=0, columnspan=2, padx=6, pady=6, sticky="w")

        self.btn_detect = ctk.CTkButton(topf, text="Detect Country", width=140, command=self.detect_country_from_serial)
        self.btn_detect.grid(row=1, column=2, padx=6, pady=6)

        self.country_var = ctk.StringVar(value=COUNTRY_LIST[0])
        self.combo_country = ctk.CTkComboBox(topf, values=COUNTRY_LIST, variable=self.country_var, width=200)
        self.combo_country.grid(row=1, column=3, padx=6, pady=6)

        self.cond_var = ctk.StringVar(value=NOTE_CONDITIONS[0])
        self.combo_cond = ctk.CTkComboBox(topf, values=NOTE_CONDITIONS, variable=self.cond_var, width=160)
        self.combo_cond.grid(row=1, column=4, padx=6, pady=6)

        self.btn_upload = ctk.CTkButton(topf, text="Upload Image", command=self.upload_image, width=140)
        self.btn_upload.grid(row=1, column=5, padx=6, pady=6)

        # image preview + rotate
        self.preview_label = ctk.CTkLabel(topf, text="No image", width=200, height=120, corner_radius=8)
        self.preview_label.grid(row=2, column=0, rowspan=2, padx=6, pady=6)

        self.btn_rotate = ctk.CTkButton(topf, text="Rotate Image", command=self.rotate_image, width=140)
        self.btn_rotate.grid(row=2, column=1, padx=6, pady=6, sticky="w")

        # analyze controls
        self.btn_analyze = ctk.CTkButton(topf, text="Analyze (AI)", command=self.start_analysis, width=160)
        self.btn_analyze.grid(row=2, column=3, padx=6, pady=6)

        self.btn_analyze_noai = ctk.CTkButton(topf, text="Analyze (Heuristic)", command=lambda: self.start_analysis(use_openai=False), width=160)
        self.btn_analyze_noai.grid(row=2, column=4, padx=6, pady=6)

        self.progress = ctk.CTkProgressBar(topf, width=420)
        self.progress.grid(row=3, column=1, columnspan=4, padx=6, pady=6)
        self.progress.set(0.0)

        # left main: results
        leftf = ctk.CTkFrame(root, corner_radius=8)
        leftf.pack(side="left", fill="both", expand=True, padx=(12,6), pady=(6,12))

        self.results_title = ctk.CTkLabel(leftf, text="Results", font=("Arial", 18, "bold"))
        self.results_title.pack(anchor="nw", padx=8, pady=(8,4))

        self.results_box = ctk.CTkTextbox(leftf, width=640, height=420)
        self.results_box.pack(padx=8, pady=6)

        # confidence visual
        self.conf_label = ctk.CTkLabel(leftf, text="Confidence:")
        self.conf_label.pack(anchor="w", padx=8, pady=(6,2))
        self.conf_bar = ctk.CTkProgressBar(leftf, width=420)
        self.conf_bar.pack(anchor="w", padx=8)

        # result actions
        actionf = ctk.CTkFrame(leftf)
        actionf.pack(fill="x", padx=8, pady=8)
        self.btn_save_json = ctk.CTkButton(actionf, text="Save JSON", command=self.save_last_json)
        self.btn_save_png = ctk.CTkButton(actionf, text="Export PNG", command=self.export_last_png)
        self.btn_export_pdf = ctk.CTkButton(actionf, text="Export PDF", command=self.export_last_pdf)
        self.btn_copy_summary = ctk.CTkButton(actionf, text="Copy Summary", command=self.copy_summary)
        self.btn_email_share = ctk.CTkButton(actionf, text="Share (Email)", command=self.share_email)
        for i,btn in enumerate([self.btn_save_json, self.btn_save_png, self.btn_export_pdf, self.btn_copy_summary, self.btn_email_share]):
            btn.grid(row=0, column=i, padx=6, pady=6)

        # right panel: controls & history
        rightf = ctk.CTkFrame(root, width=360, corner_radius=8)
        rightf.pack(side="right", fill="y", padx=(6,12), pady=(6,12))

        # API key entry
        api_frame = ctk.CTkFrame(rightf)
        api_frame.pack(fill="x", padx=8, pady=(8,6))
        ctk.CTkLabel(api_frame, text="OpenAI API Key (paste here):", anchor="w").pack(anchor="w", padx=6, pady=(6,0))
        self.entry_api = ctk.CTkEntry(api_frame, placeholder_text="sk-...", width=300, show="*")
        self.entry_api.pack(padx=6, pady=(6,4))
        self.btn_set_api = ctk.CTkButton(api_frame, text="Set Key for Session", command=self.set_api_key, width=180)
        self.btn_set_api.pack(padx=6, pady=6)
        self.chk_use_ai_var = ctk.BooleanVar(value=True)
        self.chk_use_ai = ctk.CTkCheckBox(api_frame, text="Enable OpenAI use (if key set)", variable=self.chk_use_ai_var)
        self.chk_use_ai.pack(padx=6, pady=2)

        # batch & advanced
        adv_frame = ctk.CTkFrame(rightf)
        adv_frame.pack(fill="x", padx=8, pady=(6,6))
        ctk.CTkLabel(adv_frame, text="Batch & Advanced", anchor="w").pack(anchor="w", padx=6, pady=(6,0))
        self.btn_batch_folder = ctk.CTkButton(adv_frame, text="Select Folder for Batch Images", command=self.select_batch_folder)
        self.btn_batch_folder.pack(padx=6, pady=6)
        self.btn_batch_run = ctk.CTkButton(adv_frame, text="Run Batch (simulate + export)", command=self.run_batch, fg_color="#2b8a3e", width=240)
        self.btn_batch_run.pack(padx=6, pady=6)
        self.btn_sim_chart = ctk.CTkButton(adv_frame, text="Export Simulated Trend Chart", command=self.export_sim_chart)
        self.btn_sim_chart.pack(padx=6, pady=6)

        # history
        hist_frame = ctk.CTkFrame(rightf)
        hist_frame.pack(fill="both", expand=True, padx=8, pady=(6,8))
        ctk.CTkLabel(hist_frame, text="History", anchor="w").pack(anchor="w", padx=6, pady=(6,0))
        self.history_scroll = ctk.CTkScrollableFrame(hist_frame, width=320, height=260)
        self.history_scroll.pack(padx=6, pady=6)
        self.history_items = []  # widgets
        # history control buttons
        hist_ctrl = ctk.CTkFrame(hist_frame)
        hist_ctrl.pack(fill="x", padx=6, pady=6)
        self.btn_export_hist = ctk.CTkButton(hist_ctrl, text="Export History JSON", command=self.export_history_json)
        self.btn_clear_hist = ctk.CTkButton(hist_ctrl, text="Clear History", command=self.clear_history)
        self.btn_undo = ctk.CTkButton(hist_ctrl, text="Undo Last", command=self.undo_last)
        self.btn_export_hist.grid(row=0, column=0, padx=6)
        self.btn_clear_hist.grid(row=0, column=1, padx=6)
        self.btn_undo.grid(row=0, column=2, padx=6)

        # help & tips
        tips_frame = ctk.CTkFrame(rightf)
        tips_frame.pack(fill="x", padx=8, pady=(6,12))
        ctk.CTkLabel(tips_frame, text="Collector Tips", anchor="w").pack(anchor="w", padx=6, pady=(6,0))
        self.tips_label = ctk.CTkLabel(tips_frame, text="- Keep in sleeve\n- Avoid folding\n- Consult a dealer for high-value notes", wraplength=300, justify="left")
        self.tips_label.pack(padx=6, pady=6)

        # load session if available
        self.load_session_and_history()

        # keyboard shortcuts
        root.bind("<Control-s>", lambda e: self.save_last_json())
        root.bind("<Control-e>", lambda e: self.export_last_png())
        root.bind("<Control-q>", lambda e: root.quit())

    # -----------------------
    # UI actions
    # -----------------------
    def set_api_key(self):
        key = self.entry_api.get().strip()
        if not key:
            messagebox.showwarning("API Key", "Please paste your OpenAI API key (session only).")
            return
        # store in-memory only
        self.openai_key_session = key
        if openai is not None:
            openai.api_key = key
        messagebox.showinfo("API Key", "OpenAI API key set for this session. It is NOT saved to disk by default.")
        # auto enable usage
        self.chk_use_ai_var.set(True)
        self.save_session_state()

    def upload_image(self):
        p = filedialog.askopenfilename(title="Select image", filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp")])
        if not p:
            return
        self.current_image_path = p
        self.update_preview(p)
        self.save_session_state()

    def update_preview(self, image_path):
        try:
            im = Image.open(image_path)
            im.thumbnail((200, 140))
            self.preview_imgtk = ImageTk.PhotoImage(im)
            self.preview_label.configure(image=self.preview_imgtk, text="")
        except Exception:
            self.preview_label.configure(text="Preview error", image=None)

    def rotate_image(self):
        if not self.current_image_path:
            messagebox.showinfo("Rotate", "No image to rotate.")
            return
        try:
            im = Image.open(self.current_image_path)
            im = im.rotate(90, expand=True)
            im.save(self.current_image_path)  # overwrite temporarily
            self.update_preview(self.current_image_path)
            messagebox.showinfo("Rotate", "Image rotated 90° (overwritten).")
        except Exception as e:
            messagebox.showerror("Rotate", f"Error rotating image: {e}")

    def detect_country_from_serial(self):
        serial = self.entry_serial.get().strip()
        guess = auto_detect_country_from_serial(serial)
        if guess:
            self.country_var.set(guess)
            messagebox.showinfo("Detect Country", f"Guessed country: {guess} (apply if correct).")
        else:
            messagebox.showinfo("Detect Country", "Could not confidently detect country from serial.")

    def select_batch_folder(self):
        folder = filedialog.askdirectory(title="Select folder containing note images")
        if not folder:
            return
        # collect images
        exts = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
        paths = [str(p) for p in Path(folder).iterdir() if p.suffix.lower() in exts]
        if not paths:
            messagebox.showinfo("Batch", "No images found in selected folder.")
            return
        self.batch_paths = paths
        messagebox.showinfo("Batch", f"Found {len(paths)} images for batch analysis.")

    def run_batch(self):
        if not self.batch_paths:
            messagebox.showinfo("Batch", "No batch folder selected.")
            return
        ensure_reports_dir()
        count = 0
        for p in self.batch_paths:
            # use heuristic for batch by default to avoid many API calls
            res = heuristic_analyze("", self.country_var.get(), self.cond_var.get(), p)
            res.update({
                "note_number": "<from image>",
                "country": self.country_var.get(),
                "condition": self.cond_var.get(),
                "image_path": p,
                "timestamp_utc": datetime.utcnow().isoformat()
            })
            # export PNG report per file
            out_png = os.path.join(REPORTS_DIR, f"report_{Path(p).stem}.png")
            export_report_png(res, p, out_png)
            history.append(res)
            count += 1
        save_history_file()
        self.refresh_history_ui()
        messagebox.showinfo("Batch", f"Batch run complete. {count} reports exported to {REPORTS_DIR}.")

    def export_sim_chart(self):
        if not self.last_result:
            messagebox.showinfo("Trend Chart", "No result to simulate chart for.")
            return
        ensure_reports_dir()
        out_path = os.path.join(REPORTS_DIR, f"trend_{int(time.time())}.png")
        export_trend_chart(self.last_result, out_path)
        messagebox.showinfo("Trend Chart", f"Simulated trend chart exported to {out_path}")

    # -----------------------
    # Analysis orchestration
    # -----------------------
    def start_analysis(self, use_openai=True):
        # decide whether to use OpenAI based on checkbox & session key presence
        use_openai = use_openai and self.chk_use_ai_var.get() and self.openai_key_session and openai is not None
        # disable analyze buttons while running
        self.btn_analyze.configure(state="disabled")
        self.btn_analyze_noai.configure(state="disabled")
        self.progress.set(0.05)
        t = threading.Thread(target=self._analysis_thread, args=(use_openai,), daemon=True)
        t.start()

    def _analysis_thread(self, use_openai):
        try:
            t0 = time.time()
            serial = self.entry_serial.get().strip()
            country = self.country_var.get()
            condition = self.cond_var.get()
            img = self.current_image_path

            self.append_results_text("Starting analysis...\n")
            time.sleep(0.2)
            self.progress.set(0.12)

            # validation
            valid, reason = self.simple_serial_check(serial)
            if not valid:
                self.append_results_text(f"Validation warning: {reason}\n")

            # Try OpenAI if requested
            data = None
            if use_openai:
                try:
                    self.append_results_text("Contacting OpenAI for analysis...\n")
                    self.progress.set(0.28)
                    # attempt to call OpenAI analysis (text only)
                    data = openai_analyze_text(serial, country, condition, img)
                except Exception as e:
                    self.append_results_text(f"OpenAI call failed (falling back): {e}\n")
                    data = heuristic_analyze(serial, country, condition, img)
                finally:
                    self.progress.set(0.66)
            else:
                data = heuristic_analyze(serial, country, condition, img)
                self.progress.set(0.66)

            # annotate with currency conversion
            code, rate = CURRENCY_RATES.get(country, ("USD", 1.0))
            est_local = int(data["estimated_usd"] * rate)
            data["estimated_local"] = f"{code} {est_local}"
            data["note_number"] = serial or "<none>"
            data["country"] = country
            data["condition"] = condition
            data["image_path"] = img
            data["analysis_timestamp"] = datetime.utcnow().isoformat()
            data["analysis_time_taken"] = f"{time.time() - t0:.2f}s"

            # add to history & undo stack
            history.append(data)
            undo_stack.append(("add_history", data))
            save_history_file()
            save_session({"last_note": serial, "last_country": country, "last_condition": condition})
            self.last_result = data

            # update UI
            self.display_result(data)
            self.progress.set(1.0)
            time.sleep(0.2)
            self.progress.set(0.0)
        except Exception as e:
            self.append_results_text(f"Error during analysis: {e}\n")
        finally:
            self.btn_analyze.configure(state="normal")
            self.btn_analyze_noai.configure(state="normal")
            self.refresh_history_ui()

    # -----------------------
    # Result UI helpers
    # -----------------------
    def display_result(self, data: dict):
        txt_lines = []
        for k in ["note_number", "country", "condition", "rarity", "rarity_score", "estimated_usd", "estimated_local", "confidence", "suggested_channel", "analysis_source", "analysis_time_taken"]:
            if k in data:
                txt_lines.append(f"{k}: {data.get(k)}")
        txt_lines.append("")
        txt_lines.append("Explanation:")
        txt_lines.append(data.get("explanation", ""))
        txt = "\n".join(txt_lines)
        self.results_box.delete("0.0", "end")
        self.results_box.insert("0.0", txt)
        # confidence bar
        conf = data.get("confidence", 0)
        self.conf_bar.set(min(1.0, max(0.0, conf/100)))
        # append small human-friendly message
        self.append_results_text(f"\nAnalysis done ({data.get('analysis_source')}).")
        # auto-save report PNG into reports dir for convenience
        ensure_reports_dir()
        basename = f"report_{int(time.time())}.png"
        out_path = os.path.join(REPORTS_DIR, basename)
        try:
            export_report_png(data, data.get("image_path"), out_path)
        except Exception:
            pass

    def append_results_text(self, text: str):
        cur = self.results_box.get("0.0", "end")
        new = cur + "\n" + text
        self.results_box.delete("0.0", "end")
        self.results_box.insert("0.0", new)

    # -----------------------
    # Save / export actions
    # -----------------------
    def save_last_json(self, event=None):
        if not self.last_result:
            messagebox.showinfo("Save JSON", "No analysis result to save.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not p:
            return
        with open(p, "w", encoding="utf-8") as f:
            json.dump(self.last_result, f, indent=2)
        messagebox.showinfo("Save JSON", f"Saved {p}")

    def export_last_png(self):
        if not self.last_result:
            messagebox.showinfo("Export PNG", "No analysis result to export.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")])
        if not p:
            return
        export_report_png(self.last_result, self.last_result.get("image_path"), p)
        messagebox.showinfo("Export PNG", f"Exported PNG to {p}")

    def export_last_pdf(self):
        if not self.last_result:
            messagebox.showinfo("Export PDF", "No analysis result to export.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")])
        if not p:
            return
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            c = canvas.Canvas(p, pagesize=letter)
            c.setFont("Helvetica-Bold", 16)
            c.drawString(50, 750, "Rare Note Checker — Report")
            c.setFont("Helvetica", 10)
            y = 720
            for k, v in self.last_result.items():
                if k == "image_path":
                    continue
                c.drawString(50, y, f"{k}: {v}")
                y -= 14
            c.save()
            messagebox.showinfo("Export PDF", f"Exported PDF to {p}")
        except Exception as e:
            messagebox.showerror("Export PDF", f"Failed to export PDF: {e}")

    def copy_summary(self):
        if not self.last_result:
            messagebox.showinfo("Copy", "No result to copy.")
            return
        s = f"Note {self.last_result.get('note_number')} — {self.last_result.get('rarity')} — ${self.last_result.get('estimated_usd')} ({self.last_result.get('estimated_local')}) Confidence {self.last_result.get('confidence')}%"
        try:
            pyperclip.copy(s)
            messagebox.showinfo("Copy", "Summary copied to clipboard.")
        except Exception:
            messagebox.showerror("Copy", "Failed to copy to clipboard.")

    def share_email(self):
        if not self.last_result:
            messagebox.showinfo("Share", "No result to share.")
            return
        subject = "Rare Note Check Result"
        body = f"Result:\nNote: {self.last_result.get('note_number')}\nCountry: {self.last_result.get('country')}\nRarity: {self.last_result.get('rarity')} ({self.last_result.get('rarity_score')})\nEstimated USD: ${self.last_result.get('estimated_usd')}\nSuggested channel: {self.last_result.get('suggested_channel')}\n\n(Generated by Rare Note Checker)"
        url = f"mailto:?subject={webbrowser.quote(subject)}&body={webbrowser.quote(body)}" if hasattr(webbrowser, "quote") else f"mailto:?subject={subject}&body={body}"
        webbrowser.open(url)

    # -----------------------
    # History UI
    # -----------------------
    def refresh_history_ui(self):
        # clear widgets
        for w in self.history_items:
            try:
                w.destroy()
            except Exception:
                pass
        self.history_items.clear()
        # show last N entries
        for idx,entry in enumerate(reversed(history[-30:])):
            text = f"{entry.get('analysis_timestamp', '')[:19]} — {entry.get('note_number')} — {entry.get('rarity')} — ${entry.get('estimated_usd')}"
            lbl = ctk.CTkLabel(self.history_scroll, text=text, wraplength=280, anchor="w", justify="left")
            lbl.pack(fill="x", padx=6, pady=4)
            # context menu actions: view, export, favorite
            btn_frame = ctk.CTkFrame(self.history_scroll)
            btn_frame.pack(fill="x", padx=6, pady=(0,8))
            bview = ctk.CTkButton(btn_frame, text="View", width=80, command=lambda e=entry: self.load_history_entry(e))
            bexp = ctk.CTkButton(btn_frame, text="Export", width=80, command=lambda e=entry: self.export_history_entry(e))
            bfav = ctk.CTkButton(btn_frame, text="Fav", width=80, command=lambda e=entry: self.toggle_favorite(e))
            bview.grid(row=0,column=0,padx=4)
            bexp.grid(row=0,column=1,padx=4)
            bfav.grid(row=0,column=2,padx=4)
            self.history_items.append(lbl)
            self.history_items.append(btn_frame)

    def load_history_entry(self, entry):
        self.last_result = entry
        self.display_result(entry)
        if entry.get("image_path"):
            try:
                self.current_image_path = entry.get("image_path")
                self.update_preview(self.current_image_path)
            except Exception:
                pass

    def export_history_entry(self, entry):
        ensure_reports_dir()
        base = f"report_{int(time.time())}.png"
        out = os.path.join(REPORTS_DIR, base)
        try:
            export_report_png(entry, entry.get("image_path"), out)
            messagebox.showinfo("Export", f"Exported report to {out}")
        except Exception as e:
            messagebox.showerror("Export", f"Failed: {e}")

    def toggle_favorite(self, entry):
        entry["favorite"] = not entry.get("favorite", False)
        save_history_file()
        self.refresh_history_ui()

    def export_history_json(self):
        if not history:
            messagebox.showinfo("Export", "No history to export.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".json")
        if not p:
            return
        with open(p, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
        messagebox.showinfo("Export", f"History exported to {p}")

    def clear_history(self):
        if not messagebox.askyesno("Clear History", "Clear all history?"):
            return
        history.clear()
        save_history_file()
        self.refresh_history_ui()

    def undo_last(self):
        if not undo_stack:
            messagebox.showinfo("Undo", "Nothing to undo.")
            return
        op, payload = undo_stack.pop()
        if op == "add_history":
            # remove last matching payload from history
            try:
                history.remove(payload)
                save_history_file()
                self.refresh_history_ui()
                messagebox.showinfo("Undo", "Removed last added history entry.")
            except ValueError:
                messagebox.showinfo("Undo", "Could not undo: entry not found.")
        else:
            messagebox.showinfo("Undo", "Unknown undo operation.")

    # -----------------------
    # Validation / helpers
    # -----------------------
    def simple_serial_check(self, serial: str):
        if not serial:
            return True, "No serial provided (image-only)."
        digits = [c for c in serial if c.isdigit()]
        if len(digits) < 4:
            return False, "Serial contains fewer than 4 digits; may be invalid."
        if any(not (c.isalnum() or c in "- ") for c in serial):
            return False, "Serial contains unexpected characters."
        return True, "Serial looks reasonable."

    # -----------------------
    # Session storage
    # -----------------------
    def save_session_state(self):
        data = {
            "last_note": self.entry_serial.get(),
            "last_country": self.country_var.get(),
            "last_condition": self.cond_var.get(),
            "api_key_set": bool(self.openai_key_session)
        }
        save_session(data)

    def load_session_and_history(self):
        sess = load_session()
        if sess:
            try:
                self.entry_serial.insert(0, sess.get("last_note", ""))
                self.country_var.set(sess.get("last_country", COUNTRY_LIST[0]))
                self.cond_var.set(sess.get("last_condition", NOTE_CONDITIONS[0]))
            except Exception:
                pass
        # load history file if exists
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, list):
                        history.extend(loaded)
            except Exception:
                pass
        self.refresh_history_ui()

# -------------------------
# Main
# -------------------------
def ensure_reports_dir():
    Path(REPORTS_DIR).mkdir(exist_ok=True)

if __name__ == "__main__":
    ensure_reports_dir()
    root = ctk.CTk()
    app = NoteCheckerApp(root)
    root.mainloop()
