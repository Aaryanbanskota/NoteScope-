import customtkinter as ctk
import random

# Function to generate rarity and value
def rare_value(note_number):
    rarity_levels = ["Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythical"]
    rarity = random.choice(rarity_levels)
    value = random.randint(10, 1000) * (rarity_levels.index(rarity) + 1)
    return rarity, value

# When button clicked
def check_note():
    note_number = entry.get()
    if note_number.strip() == "":
        result_label.configure(text="❌ Please enter a note number!", text_color="red")
        return
    rarity, value = rare_value(note_number)
    result_label.configure(
        text=f"🔎 Note: {note_number}\n🌟 Rarity: {rarity}\n💰 Value: ${value}",
        text_color="gold"
    )

# Setup app window
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("green")

app = ctk.CTk()
app.title("💵 Rare Note Checker")
app.geometry("500x400")

# Title
title = ctk.CTkLabel(app, text="💵 Rare Note Checker 💵", font=("Arial", 28, "bold"))
title.pack(pady=20)

# Input
entry = ctk.CTkEntry(app, placeholder_text="Enter note number...", width=250, height=40, font=("Arial", 16))
entry.pack(pady=10)

# Button
check_button = ctk.CTkButton(app, text="Check", command=check_note, width=150, height=40, font=("Arial", 18))
check_button.pack(pady=10)

# Result area
result_label = ctk.CTkLabel(app, text="", font=("Arial", 20), wraplength=400)
result_label.pack(pady=20)

# Run app
app.mainloop()
