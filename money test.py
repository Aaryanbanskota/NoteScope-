"""
note_checker_ai.py
Desktop app (CustomTkinter) that analyzes banknote serial numbers and images,
with optional OpenAI integration for AI-powered analysis.

Features:
- Input note number
- Country selector
- Image upload + preview
- Optional AI analysis via OpenAI (if OPENAI_API_KEY provided)
- Local heuristic fallback
- Rarity & confidence scores
- Local-currency estimate (configurable rates)
- Save result JSON, export result PNG, copy/share result
- History panel
"""

import os
import threading
import json
import io
import time
from datetime import datetime
from PIL import Image, ImageTk, ImageDraw, ImageFont
import random

# UI libs
import customtkinter as ctk
from tkinter import filedialog, messagebox
import pyperclip

# Optional OpenAI; used only if user provides API key in OPENAI_API_KEY variable or env
try:
    import openai
except Exception:
    openai = None

# -----------------------------
# CONFIG
# -----------------------------
# Option A: set OPENAI_API_KEY here directly (safer to use env variable)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")  # or set string here e.g. "sk-..."

# Map of demo currency conversion rates (1 USD -> local). Replace with real rates if desired.
CURRENCY_RATES = {
    "United States": ("USD", 1.0),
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

# Rarity levels for heuristic
RARITY_LEVELS = ["Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythical"]

# History storage (in-memory). You can expand to store to disk.
history = []

# Setup OpenAI if key provided and library available
if OPENAI_API_KEY and openai is not None:
    openai.api_key = OPENAI_API_KEY
else:
    # If no openai key, we'll fallback to heuristic local "AI"
    openai = None

# -----------------------------
# Helper functions (analysis)
# -----------------------------
def heuristic_analyze(note_number: str, country: str, image_path: str):
    """
    Local heuristic to estimate rarity/value/confidence when OpenAI is not available.
    This is deterministic-ish but mostly illustrative.
    """
    # base rarity score from note_number complexity/characters
    score = 50
    if note_number:
        score += sum(ord(c) for c in note_number if c.isdigit()) % 30
        score += (len(note_number) % 7) * 3
        # if repeated patterns -> might be valuable
        if len(set(note_number)) < max(3, len(note_number)//3):
            score += 10
    else:
        # image-only -> lower base score
        score -= 10

    # country modifier
    country_mod = 0
    if country in ["United States", "United Kingdom", "Eurozone"]:
        country_mod = 5
    elif country in ["India", "Nepal", "Brazil"]:
        country_mod = -2
    score += country_mod

    # image heuristic: larger file => maybe special (not reliable)
    img_mod = 0
    if image_path:
        try:
            size = os.path.getsize(image_path)
            if size > 400_000:
                img_mod += 8
            elif size < 50_000:
                img_mod -= 5
        except Exception:
            pass
    score = max(0, min(100, int(score)))

    # map to rarity level
    level_idx = min(len(RARITY_LEVELS)-1, score * len(RARITY_LEVELS) // 101)
    rarity = RARITY_LEVELS[level_idx]

    # estimated value (USD) heuristic: base random factor * rarity multiplier
    base = random.randint(5, 200)
    multiplier = (level_idx + 1)
    estimated_usd = base * multiplier
    # add some deterministic tweak from note_number length
    estimated_usd += (len(note_number) % 10) * 2 if note_number else 0

    # confidence roughly correlates with score
    confidence = max(10, min(98, score + random.randint(-8, 8)))

    explanation = ("Heuristic analysis used because no OpenAI key was provided. "
                   "This is an approximate estimate based on serial patterns, file size and country.")
    return {
        "rarity": rarity,
        "rarity_score": score,
        "estimated_usd": int(estimated_usd),
        "confidence": int(confidence),
        "explanation": explanation,
        "suggested_channel": random.choice(["Online auction", "Specialist dealer", "Collector marketplace", "Local coin & banknote fair"])
    }

def openai_analyze(note_number: str, country: str, image_path: str):
    """
    Uses the OpenAI API (if configured) to analyze the note.
    Sends a prompt with the provided inputs and asks for structured JSON response.
    NOTE: this will attempt to call network; only works if openai module and key available.
    """
    if openai is None:
        raise RuntimeError("OpenAI not configured")

    # Build prompt
    prompt_lines = [
        "You are an expert banknote/numismatics evaluator. Given the information below, return a JSON object with fields:",
        "rarity (text), rarity_score (0-100), estimated_usd (integer), confidence (0-100), suggested_channel (text), explanation (short).",
        "",
        f"Note serial/number: {note_number or '<none provided>'}",
        f"Country: {country}",
        f"Image included: {'yes' if image_path else 'no'}",
        "",
        "If an image is included, consider common visible indicators of rarity (misprints, star serials, consecutive numbers), but do not invent facts you cannot determine.",
        "Be concise and give realistic, conservative estimates. If uncertain, lower the confidence."
    ]
    prompt = "\n".join(prompt_lines)

    # If image exists, some OpenAI endpoints support image -> text; but here we will send *only* text prompt
    # because handling image attachments depends on model and library version.
    # We ask for a JSON response that the app will parse.
    try:
        # Using ChatCompletion (gpt-4o-mini / gpt-4o), choose model available to user.
        resp = openai.ChatCompletion.create(
            model="gpt-4o-mini",  # user may need to replace with a model available in their account
            messages=[{"role": "user", "content": prompt}],
            max_tokens=300,
            temperature=0.3
        )
        text = resp.choices[0].message.content.strip()
        # Try to extract JSON substring
        import re
        m = re.search(r"(\{[\s\S]*\})", text)
        json_text = m.group(1) if m else text
        data = json.loads(json_text)
        # Ensure numeric fields present
        data["rarity_score"] = int(data.get("rarity_score", 50))
        data["estimated_usd"] = int(data.get("estimated_usd", 0))
        data["confidence"] = int(data.get("confidence", 50))
        return data
    except Exception as ex:
        # If something fails, raise to be handled by caller
        raise RuntimeError(f"OpenAI call failed: {ex}")

# -----------------------------
# UI: helper draw/export functions
# -----------------------------
def save_result_json(result: dict, path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

def export_result_png(result: dict, image_preview_path: str, out_path: str):
    """Create a simple report PNG using PIL (screenshot-style)."""
    W, H = 900, 520
    bg = Image.new("RGB", (W, H), (18, 18, 30))
    draw = ImageDraw.Draw(bg)
    # Load a default font (PIL's default)
    try:
        font_title = ImageFont.truetype("DejaVuSans-Bold.ttf", 28)
        font = ImageFont.truetype("DejaVuSans.ttf", 18)
    except Exception:
        font_title = ImageFont.load_default()
        font = ImageFont.load_default()

    # Title
    draw.text((30, 20), "Rare Note Checker — Report", font=font_title, fill=(255, 215, 0))
    # Timestamp
    draw.text((30, 60), f"{datetime.utcnow().isoformat()} UTC", font=font, fill=(200, 200, 200))

    # Left column text
    x = 30
    y = 110
    lines = [
        f"Note: {result.get('note_number','<none>')}",
        f"Country: {result.get('country','<unknown>')}",
        f"Rarity: {result.get('rarity')} ({result.get('rarity_score')})",
        f"Estimated USD: ${result.get('estimated_usd')}",
        f"Estimated Local: {result.get('estimated_local')}",
        f"Confidence: {result.get('confidence')}%",
        f"Suggested Channel: {result.get('suggested_channel')}",
        "",
        "Explanation:",
    ]
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=(230, 230, 230))
        y += 26
    # Explanation block wrap
    explanation = result.get("explanation", "")
    # naive wrapping
    wrap_w = 38
    for i in range(0, len(explanation), wrap_w):
        draw.text((x, y), explanation[i:i+wrap_w], font=font, fill=(200, 200, 200))
        y += 20

    # Image preview (right side)
    if image_preview_path and os.path.exists(image_preview_path):
        try:
            im = Image.open(image_preview_path).convert("RGB")
            im.thumbnail((360, 360))
            bg.paste(im, (W - im.width - 30, 100))
        except Exception:
            pass

    # Save
    bg.save(out_path)

# -----------------------------
# UI: Application
# -----------------------------
class NoteCheckerApp:
    def __init__(self, root):
        self.root = root
        root.title("💵 Rare Note Checker (AI Desktop)")
        root.geometry("980x620")
        root.minsize(880, 560)
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")

        # Top frame (inputs)
        self.frame_top = ctk.CTkFrame(root, height=160)
        self.frame_top.pack(fill="x", padx=20, pady=(18,8))

        self.title_label = ctk.CTkLabel(self.frame_top, text="💵 Rare Note Checker", font=("Arial", 26, "bold"))
        self.title_label.place(x=20, y=10)

        self.note_entry = ctk.CTkEntry(self.frame_top, width=380, placeholder_text="Enter note serial/number (optional)")
        self.note_entry.place(x=20, y=60)

        self.country_var = ctk.StringVar(value=COUNTRY_LIST[0])
        self.country_menu = ctk.CTkComboBox(self.frame_top, values=COUNTRY_LIST, variable=self.country_var, width=220)
        self.country_menu.place(x=420, y=60)

        # Upload button + preview
        self.image_path = None
        self.image_preview = None
        self.btn_upload = ctk.CTkButton(self.frame_top, text="Upload Image", command=self.upload_image, width=140)
        self.btn_upload.place(x=660, y=55)

        self.btn_clear_image = ctk.CTkButton(self.frame_top, text="Clear Image", command=self.clear_image, width=120)
        self.btn_clear_image.place(x=820, y=55)

        self.preview_label = ctk.CTkLabel(self.frame_top, text="No image", width=140, height=90)
        self.preview_label.place(x=660, y=95)

        # Analyze button + progress
        self.btn_analyze = ctk.CTkButton(self.frame_top, text="Analyze (AI)", command=self.start_analysis, width=180, height=44)
        self.btn_analyze.place(x=420, y=100)

        self.progress = ctk.CTkProgressBar(self.frame_top, width=380)
        self.progress.place(x=20, y=120)
        self.progress.set(0.0)

        # Middle: results + controls
        self.frame_mid = ctk.CTkFrame(root)
        self.frame_mid.pack(fill="both", expand=True, padx=20, pady=(8,20))

        # Left: results card
        self.results_card = ctk.CTkFrame(self.frame_mid, width=520, corner_radius=12)
        self.results_card.pack(side="left", padx=(0,12), pady=6, fill="both", expand=True)

        self.results_title = ctk.CTkLabel(self.results_card, text="Results", font=("Arial", 20, "bold"))
        self.results_title.pack(pady=(12,4))

        self.results_text = ctk.CTkTextbox(self.results_card, width=480, height=300)
        self.results_text.pack(padx=12, pady=8)

        # Bottom row: action buttons for result
        self.btn_save_json = ctk.CTkButton(self.results_card, text="Save JSON", command=self.save_json)
        self.btn_save_png = ctk.CTkButton(self.results_card, text="Export PNG", command=self.save_png)
        self.btn_copy = ctk.CTkButton(self.results_card, text="Copy Summary", command=self.copy_summary)
        self.btn_share_email = ctk.CTkButton(self.results_card, text="Share (Email)", command=self.share_email)
        self.btn_save_json.pack(side="left", padx=8, pady=8)
        self.btn_save_png.pack(side="left", padx=8, pady=8)
        self.btn_copy.pack(side="left", padx=8, pady=8)
        self.btn_share_email.pack(side="left", padx=8, pady=8)

        # Right: history + small settings
        self.side_frame = ctk.CTkFrame(self.frame_mid, width=320, corner_radius=12)
        self.side_frame.pack(side="left", fill="y")

        self.hist_title = ctk.CTkLabel(self.side_frame, text="History", font=("Arial", 16, "bold"))
        self.hist_title.pack(pady=(12,8))

        self.history_listbox = ctk.CTkScrollableFrame(self.side_frame, width=280, height=240)
        self.history_listbox.pack(padx=12, pady=6)
        self.history_items = []

        # Settings / notes
        self.settings_label = ctk.CTkLabel(self.side_frame, text="Settings & Tools", font=("Arial", 14, "bold"))
        self.settings_label.pack(pady=(12,4))

        self.chk_save_history_var = ctk.BooleanVar(value=True)
        self.chk_save_history = ctk.CTkCheckBox(self.side_frame, text="Save to history", variable=self.chk_save_history_var)
        self.chk_save_history.pack(pady=6)

        self.chk_openai_var = ctk.BooleanVar(value=bool(OPENAI_API_KEY))
        self.chk_openai = ctk.CTkCheckBox(self.side_frame, text="Use OpenAI (if configured)", variable=self.chk_openai_var)
        self.chk_openai.pack(pady=6)

        self.btn_clear_history = ctk.CTkButton(self.side_frame, text="Clear History", command=self.clear_history)
        self.btn_clear_history.pack(pady=8)

        # Start with placeholder text
        self.show_text("Welcome! Enter a note number and/or upload an image, select country, then click Analyze.\n\nTip: provide your OpenAI API key in the OPENAI_API_KEY variable (or env) to enable AI analysis.")

        # Internal storage for last result
        self.last_result = None

    # UI helpers
    def show_text(self, text: str):
        self.results_text.configure(state="normal")
        self.results_text.delete("0.0", "end")
        self.results_text.insert("0.0", text)
        self.results_text.configure(state="disabled")

    def upload_image(self):
        path = filedialog.askopenfilename(title="Select note image", filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp"), ("All files", "*.*")])
        if not path:
            return
        self.image_path = path
        # Load thumbnail for preview
        try:
            im = Image.open(path)
            im.thumbnail((140, 90))
            self.image_preview = ImageTk.PhotoImage(im)
            self.preview_label.configure(image=self.image_preview, text="")
        except Exception:
            self.preview_label.configure(text="Preview error", image=None)

    def clear_image(self):
        self.image_path = None
        self.image_preview = None
        self.preview_label.configure(image=None, text="No image")

    def add_history_item(self, summary: str):
        if not self.chk_save_history_var.get():
            return
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        item_text = f"{ts} — {summary}"
        lbl = ctk.CTkLabel(self.history_listbox, text=item_text, wraplength=260, justify="left")
        lbl.pack(pady=4, padx=6, anchor="w")
        self.history_items.append(lbl)

    def clear_history(self):
        for lbl in self.history_items:
            lbl.destroy()
        self.history_items.clear()

    # Actions
    def start_analysis(self):
        # collect inputs
        note_number = self.note_entry.get().strip()
        country = self.country_var.get()
        image_path = self.image_path
        use_openai = self.chk_openai_var.get() and (openai is not None)

        # disable analyze button to prevent double-run
        self.btn_analyze.configure(state="disabled")
        self.progress.set(0.02)
        self.show_text("Starting analysis...\n")

        # run analysis in background thread
        t = threading.Thread(target=self.run_analysis_thread, args=(note_number, country, image_path, use_openai), daemon=True)
        t.start()

    def run_analysis_thread(self, note_number, country, image_path, use_openai):
        try:
            # Step 1: Validate / small animation
            for i in range(5):
                time.sleep(0.08)
                self.progress.set(0.02 + 0.02 * i)

            # Quick validation example (feature): simple serial format check
            valid, reason = self.simple_serial_check(note_number)
            if not valid:
                # if invalid, still allow analysis but note the flag
                validation_note = f"Serial validation: WARNING — {reason}"
            else:
                validation_note = "Serial validation: OK"

            self.progress.set(0.16)
            self.show_text("Analyzing inputs...\n\n" + validation_note + "\n")
            time.sleep(0.25)

            # Step 2: If OpenAI configured & requested, call it
            if use_openai:
                try:
                    self.progress.set(0.25)
                    self.append_text("\nContacting AI service for analysis (this may take a few seconds)...")
                    data = openai_analyze(note_number, country, image_path)
                    source = "openai"
                except Exception as e:
                    self.append_text(f"\nAI call failed: {e}\nFalling back to local heuristic.\n")
                    data = heuristic_analyze(note_number, country, image_path)
                    source = "heuristic"
            else:
                data = heuristic_analyze(note_number, country, image_path)
                source = "heuristic"

            self.progress.set(0.6)
            time.sleep(0.25)

            # Convert local currency
            currency_code, rate = CURRENCY_RATES.get(country, ("USD", 1.0))
            est_local = int(data["estimated_usd"] * rate)
            data["estimated_local"] = f"{currency_code} {est_local}"
            data["country"] = country
            data["note_number"] = note_number
            data["image_path"] = image_path
            data["analysis_source"] = source
            data["timestamp_utc"] = datetime.utcnow().isoformat()

            # Put together output text
            txt_lines = [
                f"Note: {note_number or '<none provided>'}",
                f"Country: {country}",
                f"Rarity: {data.get('rarity')} (score {data.get('rarity_score')})",
                f"Estimated USD: ${data.get('estimated_usd')}",
                f"Estimated Local: {data.get('estimated_local')}",
                f"Confidence: {data.get('confidence')}%",
                f"Suggested channel: {data.get('suggested_channel')}",
                "",
                "Explanation:",
                data.get("explanation", "")
            ]
            out_text = "\n".join(txt_lines)

            # store result
            self.last_result = data
            if self.chk_save_history_var.get():
                summary = f"{data.get('rarity')} ${data.get('estimated_usd')}"
                history.append(data)
                self.add_history_item(summary)

            # update UI
            self.show_text(out_text)
            self.append_text(f"\n\n(analysis done via: {source})")
            self.progress.set(1.0)

        except Exception as e:
            self.show_text(f"Error during analysis: {e}")
        finally:
            # re-enable button
            self.btn_analyze.configure(state="normal")
            time.sleep(0.2)
            self.progress.set(0.0)

    def append_text(self, text: str):
        current = self.results_text.get("0.0", "end").strip()
        new = current + "\n" + text
        self.results_text.configure(state="normal")
        self.results_text.delete("0.0", "end")
        self.results_text.insert("0.0", new)
        self.results_text.configure(state="disabled")

    def simple_serial_check(self, note_number: str):
        if not note_number:
            return True, "No serial provided (image-only check)."
        # example rules: serial must contain at least 4 digits
        digits = [c for c in note_number if c.isdigit()]
        if len(digits) < 4:
            return False, "Serial contains fewer than 4 digits; may be invalid for many banknotes."
        # no weird non-alphanumeric
        if any(not c.isalnum() for c in note_number.replace('-', '')):
            return False, "Serial contains unexpected characters."
        return True, "Format looks reasonable."

    # Actions for save/export/share
    def save_json(self):
        if not self.last_result:
            messagebox.showinfo("Save JSON", "No result to save.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON file", "*.json")])
        if not p:
            return
        try:
            save_result_json(self.last_result, p)
            messagebox.showinfo("Save JSON", f"Saved to {p}")
        except Exception as e:
            messagebox.showerror("Save JSON", f"Failed: {e}")

    def save_png(self):
        if not self.last_result:
            messagebox.showinfo("Export PNG", "No result to export.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG image", "*.png")])
        if not p:
            return
        try:
            export_result_png(self.last_result, self.image_path, p)
            messagebox.showinfo("Export PNG", f"Exported report to {p}")
        except Exception as e:
            messagebox.showerror("Export PNG", f"Failed: {e}")

    def copy_summary(self):
        if not self.last_result:
            messagebox.showinfo("Copy", "No result to copy.")
            return
        s = f"Note {self.last_result.get('note_number','<none>')} — {self.last_result.get('rarity')} — ${self.last_result.get('estimated_usd')} ({self.last_result.get('estimated_local')}) Confidence {self.last_result.get('confidence')}%"
        pyperclip.copy(s)
        messagebox.showinfo("Copy", "Summary copied to clipboard.")

    def share_email(self):
        if not self.last_result:
            messagebox.showinfo("Share", "No result to share.")
            return
        subject = "Rare Note Check Result"
        body = f"Result:\nNote: {self.last_result.get('note_number')}\nCountry: {self.last_result.get('country')}\nRarity: {self.last_result.get('rarity')} ({self.last_result.get('rarity_score')})\nEstimated USD: ${self.last_result.get('estimated_usd')}\nSuggested channel: {self.last_result.get('suggested_channel')}\n\n(Generated by Rare Note Checker)"
        import webbrowser, urllib.parse
        url = f"mailto:?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
        webbrowser.open(url)

# -----------------------------
# Run
# -----------------------------
if __name__ == "__main__":
    root = ctk.CTk()
    app = NoteCheckerApp(root)
    root.mainloop()
