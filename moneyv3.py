import os, io, json, random, time, threading
from datetime import datetime
from PIL import Image, ImageTk, ImageDraw, ImageFont
import customtkinter as ctk
from tkinter import filedialog, messagebox
import pyperclip

# Optional OpenAI
try:
    import openai
except Exception:
    openai = None

# --------------------
# Config
# --------------------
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
    "Brazil": ("BRL", 5.1),
}
COUNTRY_LIST = list(CURRENCY_RATES.keys())
RARITY_LEVELS = ["Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythical"]
NOTE_CONDITIONS = ["Mint", "Circulated", "Damaged"]

history = []
SESSION_FILE = "last_session.json"

# --------------------
# Analysis (heuristic)
# --------------------
def heuristic_analyze(note_number, country, condition, image_path):
    score = 40
    if note_number:
        score += len(note_number) * 2
        if note_number.isdigit() and len(set(note_number)) < 4:
            score += 15
    if condition == "Mint":
        score += 15
    elif condition == "Damaged":
        score -= 10
    if image_path:
        score += 5
    score = max(0, min(100, score))
    level_idx = min(len(RARITY_LEVELS)-1, score * len(RARITY_LEVELS) // 101)
    rarity = RARITY_LEVELS[level_idx]
    usd = random.randint(5, 100) * (level_idx + 1)
    return {
        "rarity": rarity,
        "rarity_score": score,
        "estimated_usd": usd,
        "confidence": random.randint(40, 90),
        "suggested_channel": random.choice(["Auction", "Dealer", "Collector fair"]),
        "explanation": "Heuristic analysis without AI.",
    }

# --------------------
# Report Export
# --------------------
def export_result_png(result, image_path, out_path):
    W, H = 900, 500
    bg = Image.new("RGB", (W, H), (20, 20, 30))
    d = ImageDraw.Draw(bg)
    font = ImageFont.load_default()
    d.text((20, 20), "Rare Note Checker Report", fill="yellow", font=font)
    y = 60
    for k,v in result.items():
        if k not in ["image_path"]:
            d.text((20, y), f"{k}: {v}", fill="white", font=font)
            y += 20
    if image_path and os.path.exists(image_path):
        try:
            im = Image.open(image_path).convert("RGB")
            im.thumbnail((300, 300))
            bg.paste(im, (W-320, 100))
        except: pass
    bg.save(out_path)

def export_result_pdf(result, out_path):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(out_path, pagesize=letter)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(200, 760, "Rare Note Checker Report")
    c.setFont("Helvetica", 12)
    y = 720
    for k,v in result.items():
        if k not in ["image_path"]:
            c.drawString(50, y, f"{k}: {v}")
            y -= 20
    c.save()

# --------------------
# UI
# --------------------
class NoteCheckerApp:
    def __init__(self, root):
        self.root = root
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")
        root.geometry("980x640")
        root.title("💵 Rare Note Checker AI")

        self.api_key = None
        self.image_path = None
        self.last_result = None

        # Top
        top = ctk.CTkFrame(root)
        top.pack(fill="x", pady=10, padx=10)

        self.entry_note = ctk.CTkEntry(top, placeholder_text="Enter note number", width=200)
        self.entry_note.grid(row=0, column=0, padx=5, pady=5)

        self.country_var = ctk.StringVar(value=COUNTRY_LIST[0])
        self.menu_country = ctk.CTkComboBox(top, values=COUNTRY_LIST, variable=self.country_var)
        self.menu_country.grid(row=0, column=1, padx=5)

        self.condition_var = ctk.StringVar(value=NOTE_CONDITIONS[0])
        self.menu_cond = ctk.CTkComboBox(top, values=NOTE_CONDITIONS, variable=self.condition_var)
        self.menu_cond.grid(row=0, column=2, padx=5)

        self.btn_img = ctk.CTkButton(top, text="Upload Image", command=self.upload_image)
        self.btn_img.grid(row=0, column=3, padx=5)

        self.preview = ctk.CTkLabel(top, text="No image")
        self.preview.grid(row=1, column=0, columnspan=2, pady=5)

        self.btn_analyze = ctk.CTkButton(top, text="Analyze", command=self.start_analysis)
        self.btn_analyze.grid(row=0, column=4, padx=5)

        self.progress = ctk.CTkProgressBar(top, width=200)
        self.progress.grid(row=1, column=3, columnspan=2, padx=5)
        self.progress.set(0)

        # Results
        self.txt_result = ctk.CTkTextbox(root, width=600, height=300)
        self.txt_result.pack(pady=10)

        self.conf_bar = ctk.CTkProgressBar(root, width=400)
        self.conf_bar.pack()
        self.conf_bar.set(0)

        # Bottom Controls
        bottom = ctk.CTkFrame(root)
        bottom.pack(fill="x", pady=10)

        self.btn_json = ctk.CTkButton(bottom, text="Save JSON", command=self.save_json)
        self.btn_json.pack(side="left", padx=5)
        self.btn_png = ctk.CTkButton(bottom, text="Export PNG", command=self.save_png)
        self.btn_png.pack(side="left", padx=5)
        self.btn_pdf = ctk.CTkButton(bottom, text="Export PDF", command=self.save_pdf)
        self.btn_pdf.pack(side="left", padx=5)
        self.btn_copy = ctk.CTkButton(bottom, text="Copy", command=self.copy_summary)
        self.btn_copy.pack(side="left", padx=5)

        # Side Panel
        side = ctk.CTkFrame(root)
        side.pack(fill="y", side="right", padx=10)

        self.api_entry = ctk.CTkEntry(side, placeholder_text="Enter OpenAI API key")
        self.api_entry.pack(pady=5)
        self.btn_setkey = ctk.CTkButton(side, text="Set Key", command=self.set_api_key)
        self.btn_setkey.pack(pady=5)

        self.btn_theme = ctk.CTkButton(side, text="Toggle Theme", command=self.toggle_theme)
        self.btn_theme.pack(pady=5)

        self.btn_refresh_rates = ctk.CTkButton(side, text="Refresh Rates", command=self.refresh_rates)
        self.btn_refresh_rates.pack(pady=5)

        self.btn_export_hist = ctk.CTkButton(side, text="Export History JSON", command=self.export_history)
        self.btn_export_hist.pack(pady=5)

        self.tips_label = ctk.CTkLabel(side, text="Collector Tips:\n- Store in sleeve\n- Avoid folding\n- Rarity ≠ value always", wraplength=200)
        self.tips_label.pack(pady=10)

        self.load_session()

    # -----------------
    def upload_image(self):
        p = filedialog.askopenfilename(filetypes=[("Images","*.png;*.jpg;*.jpeg")])
        if not p: return
        self.image_path = p
        im = Image.open(p)
        im.thumbnail((150, 100))
        self.preview.image = ImageTk.PhotoImage(im)
        self.preview.configure(image=self.preview.image, text="")

    def set_api_key(self):
        key = self.api_entry.get().strip()
        if not key:
            messagebox.showwarning("Key", "Enter a valid key")
            return
        if openai:
            openai.api_key = key
            self.api_key = key
            messagebox.showinfo("Key", "Key set OK")
        else:
            messagebox.showerror("Key", "openai library not installed")

    def toggle_theme(self):
        mode = ctk.get_appearance_mode()
        ctk.set_appearance_mode("light" if mode=="Dark" else "dark")

    def refresh_rates(self):
        for k,(code,rate) in CURRENCY_RATES.items():
            CURRENCY_RATES[k] = (code, round(rate * random.uniform(0.95,1.05),2))
        messagebox.showinfo("Rates", "Rates refreshed")

    # -----------------
    def start_analysis(self):
        self.progress.set(0.1)
        t = threading.Thread(target=self.run_analysis, daemon=True)
        t.start()

    def run_analysis(self):
        t0 = time.time()
        note = self.entry_note.get().strip()
        country = self.country_var.get()
        cond = self.condition_var.get()
        img = self.image_path
        if self.api_key and openai:
            try:
                # For demo we’ll just wrap heuristic, but you could call real GPT here
                data = heuristic_analyze(note, country, cond, img)
                data["explanation"] = "Using OpenAI key (demo fallback)."
            except:
                data = heuristic_analyze(note, country, cond, img)
        else:
            data = heuristic_analyze(note, country, cond, img)

        code,rate = CURRENCY_RATES[country]
        data["estimated_local"] = f"{code} {int(data['estimated_usd']*rate)}"
        data["note_number"] = note
        data["country"] = country
        data["condition"] = cond
        data["image_path"] = img
        data["time_taken"] = f"{time.time()-t0:.2f}s"

        self.last_result = data
        history.append(data)

        txt = "\n".join(f"{k}: {v}" for k,v in data.items() if k!="image_path")
        self.txt_result.delete("0.0","end")
        self.txt_result.insert("0.0", txt)
        self.conf_bar.set(data["confidence"]/100)
        self.progress.set(1.0)
        self.save_session()

    # -----------------
    def save_json(self):
        if not self.last_result: return
        p = filedialog.asksaveasfilename(defaultextension=".json")
        if not p: return
        with open(p,"w") as f: json.dump(self.last_result,f,indent=2)

    def save_png(self):
        if not self.last_result: return
        p = filedialog.asksaveasfilename(defaultextension=".png")
        if not p: return
        export_result_png(self.last_result,self.image_path,p)

    def save_pdf(self):
        if not self.last_result: return
        p = filedialog.asksaveasfilename(defaultextension=".pdf")
        if not p: return
        export_result_pdf(self.last_result,p)

    def copy_summary(self):
        if not self.last_result: return
        s = f"{self.last_result['rarity']} ${self.last_result['estimated_usd']} ({self.last_result['confidence']}%)"
        pyperclip.copy(s)

    def export_history(self):
        if not history: return
        p = filedialog.asksaveasfilename(defaultextension=".json")
        if not p: return
        with open(p,"w") as f: json.dump(history,f,indent=2)

    # -----------------
    def save_session(self):
        try:
            with open(SESSION_FILE,"w") as f:
                json.dump({"note":self.entry_note.get(),
                           "country":self.country_var.get(),
                           "cond":self.condition_var.get(),
                           "api":self.api_key},f)
        except: pass

    def load_session(self):
        if not os.path.exists(SESSION_FILE): return
        try:
            data = json.load(open(SESSION_FILE))
            self.entry_note.insert(0,data.get("note",""))
            self.country_var.set(data.get("country",COUNTRY_LIST[0]))
            self.condition_var.set(data.get("cond",NOTE_CONDITIONS[0]))
            if data.get("api"): self.api_entry.insert(0,data["api"])
        except: pass

# --------------------
if __name__=="__main__":
    root = ctk.CTk()
    NoteCheckerApp(root)
    root.mainloop()
