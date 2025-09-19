# 💵 NoteScope — Discover the hidden value in your notes

**NoteScope** is a desktop application designed for **collectors, dealers, and enthusiasts** to evaluate banknotes with ease. It combines **heuristic algorithms** with optional **AI-powered analysis**, supports **batch processing**, and generates professional **reports** for easy documentation and sharing.

---

## ✨ Key Features

* 🖥 **Modern Desktop GUI** — Built with CustomTkinter for a sleek, responsive interface.
* 🤖 **AI-Powered Evaluation** — Integrates OpenAI analysis when an API key is provided.
* 🛠 **Heuristic Fallback** — Performs reliable local analysis without AI or internet.
* 📷 **Image Handling** — Upload single images or process entire folders for batch evaluation.
* 🌍 **Country & Currency Conversion** — Supports multiple countries and demo currency rates.
* 📦 **Note Condition Options** — Mint, Near Mint, Circulated, Damaged.
* 📄 **Export Reports** — Save analysis results as **JSON, PNG, or PDF**.
* 📊 **Simulated Trend Charts** — Visualize estimated note value trends.
* 🕒 **History Panel** — Track previous analyses, mark favorites, and undo actions.
* 💾 **Session Management** — Autosave and restore your last session.
* 🔄 **Image Editing** — Rotate images before analysis.
* ⌨ **Keyboard Shortcuts & Tips** — Quick actions and helpful guidance for collectors.
* ⚡ **Responsive Analysis** — Threaded processing ensures the UI remains smooth and usable.

---

## 🛠 Installation

Ensure **Python 3.9+** is installed, then install dependencies:

```bash
pip install customtkinter pillow openai pyperclip reportlab
```

---

## ▶️ Running the Application

```bash
python note_checker_ai_full.py
```

---

## 📝 How to Use

1. Enter the **note serial/number** (optional).
2. **Upload an image** of the banknote or select a folder for **batch processing**.
3. Choose the **Country** (or auto-detect from serial) and **Note Condition**.
4. Click **Analyze (AI)** to use OpenAI or **Analyze (Heuristic)** for offline evaluation.
5. View results in the **Results Panel**.
6. Export reports as **JSON, PNG, or PDF**, or generate **simulated trend charts**.
7. Use the **History Panel** to review past analyses, mark favorites, undo actions, or export history.

---

## 📂 Batch Processing

* Select a folder containing multiple banknote images.
* Run batch analysis to generate reports automatically for all notes.
* Results are saved in the `note_reports/` folder and logged in history.

---

## 📊 Reporting

* 🖼 **PNG Report** — Combines the note image with analysis details.
* 📄 **PDF Report** — Formatted summary for documentation or sharing.
* 📈 **Simulated Trend Chart** — Visual representation of estimated price trends.
* 🗃 **History Export** — Save all previous analyses as JSON for record keeping.

---

## ⌨ Keyboard Shortcuts

| Shortcut | Action                      |
| -------- | --------------------------- |
| Ctrl+S   | Save last analysis as JSON  |
| Ctrl+E   | Export last analysis as PNG |
| Ctrl+Q   | Quit the application        |

---

## ⚠️ Important Notes

* **OpenAI API key** is session-only and is **not saved to disk**.
* **Currency conversion rates** are demo-only; replace with live API for real-time rates.
* Heuristic analysis provides **conservative estimates** if AI is unavailable.
* Fully functional **offline** for basic note analysis.

---

## 📁 File Structure

* `note_checker_ai_full.py` — Main application script.
* `note_reports/` — Folder for generated reports.
* `note_checker_history.json` — Stores analysis history.
* `note_checker_session.json` — Stores last session data.

---

## 📦 Dependencies

* **Python** ≥3.9
* **CustomTkinter** — Modern GUI framework.
* **Pillow** — Image processing.
* **OpenAI SDK** — Optional, for AI analysis.
* **Pyperclip** — Clipboard support.
* **ReportLab** — PDF report generation.

---

## 📜 License

MIT License — free to use, modify, and distribute.

---

