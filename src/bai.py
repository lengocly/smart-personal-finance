import sqlite3
import time
from datetime import datetime, timedelta
import customtkinter as ctk
from tkinter import ttk, messagebox
import numpy as np

# --- TÍCH HỢP MATPLOTLIB ---
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import pandas as pd
import requests
import threading
import schedule

# --- BẢNG MÀU MỚI: "CYBER INDIGO" ---
THEME = {
    "background": "#1A1B26",
    "frame_bg": "#2A2C3A",
    "accent_gradient": ("#623BFF", "#B03BFF"),
    "accent_gradient_hover": ("#704FFF", "#C04FFF"),
    "text_primary": "#F0F0F0",
    "text_secondary": "#A0A0B0",
    "success": "#00C49A",
    "error": "#FF6B6B",
    "border": "#404258",
}

# --- HỆ THỐNG PHÔNG CHỮ MỚI ---
FONT_TITLE = ("Roboto", 24, "bold")
FONT_HEADING_1 = ("Roboto", 20, "bold")
FONT_HEADING_2 = ("Roboto", 16, "bold")
FONT_BODY_BOLD = ("Roboto", 14, "bold")
FONT_BODY_NORMAL = ("Roboto", 14, "normal")
FONT_SMALL = ("Roboto", 12, "normal")


# --- PHẦN LOGIC XỬ LÝ DATABASE (Không thay đổi) ---
DB_FILE = 'finance.db'
DATE_FORMAT = '%d-%m-%Y'
CATEGORIES = [
    "Lương", "Làm thêm", "Đầu tư", "Thu nhập khác",
    "Ăn uống", "Tiền nhà", "Mua sắm", "Y tế", "Bảo hiểm",
    "Dịch vụ", "Xăng xe", "Internet/Điện thoại", "Giải trí",
    "Gửi gia đình", "Tiết kiệm", "Trả nợ"
]
INCOME_CATEGORIES = ["Lương", "Làm thêm", "Đầu tư", "Thu nhập khác"]
EXPENSE_CATEGORIES = [cat for cat in CATEGORIES if cat not in INCOME_CATEGORIES]

# <<< --- HÀM MỚI ĐỂ ĐỊNH DẠNG TRỤC Y --- >>>
def format_yticks(value, pos):
    if value >= 1_000_000:
        return f'{value / 1_000_000:.1f}M'
    elif value >= 1_000:
        return f'{value / 1_000:.0f}K'
    else:
        return f'{int(value)}'

# --- New: Robust date parsing & normalization helpers ---
def parse_date_to_datetime(s):
    """Return a datetime object parsed from various common date string formats."""
    if s is None:
        raise ValueError("Empty date string")
    if isinstance(s, datetime):
        return s
    # Try common formats
    fmts = [DATE_FORMAT, '%d/%m/%Y', '%Y-%m-%d', '%Y/%m/%d', '%d.%m.%Y']
    for fmt in fmts:
        try:
            return datetime.strptime(s, fmt)
        except Exception:
            continue
    # Fallback to pandas flexible parser (dayfirst for dd/mm style)
    try:
        dt = pd.to_datetime(s, dayfirst=True, infer_datetime_format=True)
        if pd.isna(dt):
            raise ValueError
        return dt.to_pydatetime()
    except Exception:
        raise ValueError(f"Unrecognized date format: {s}")

def normalize_date_str(s):
    """Normalize arbitrary date string to DATE_FORMAT (e.g. '30-10-2025')."""
    return parse_date_to_datetime(s).strftime(DATE_FORMAT)

def initialize_database():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    # --- ensure users table exists (new) ---
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        )''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS periods (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, start_date TEXT NOT NULL,
            end_date TEXT NOT NULL, is_active INTEGER NOT NULL CHECK(is_active IN (0, 1))
        )''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, category TEXT NOT NULL,
            description TEXT NOT NULL, amount REAL NOT NULL, type TEXT NOT NULL CHECK(type IN ('income', 'expense')),
            period_id INTEGER NOT NULL, FOREIGN KEY (period_id) REFERENCES periods (id)
        )''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL, amount REAL NOT NULL,
            period_id INTEGER NOT NULL, FOREIGN KEY (period_id) REFERENCES periods (id)
        )''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS savings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL,
            description TEXT NOT NULL, amount REAL NOT NULL,
            period_id INTEGER NOT NULL, FOREIGN KEY (period_id) REFERENCES periods (id)
        )''')
    conn.commit()
    conn.close()

def get_active_period():
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    cursor.execute("SELECT id, name, start_date, end_date FROM periods WHERE is_active = 1"); active_period = cursor.fetchone()
    conn.close(); return active_period

def get_all_periods():
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    cursor.execute("SELECT id, name, start_date, end_date FROM periods ORDER BY id DESC"); all_periods = cursor.fetchall()
    conn.close(); return all_periods

def end_current_period():
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    cursor.execute("UPDATE periods SET is_active = 0 WHERE is_active = 1")
    conn.commit(); conn.close()

def create_new_period(name, start_date, end_date):
    end_current_period()
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    # Normalize period dates
    start_norm = normalize_date_str(start_date)
    end_norm = normalize_date_str(end_date)
    cursor.execute("INSERT INTO periods (name, start_date, end_date, is_active) VALUES (?, ?, ?, 1)", (name, start_norm, end_norm))
    conn.commit(); conn.close()

def read_transactions_from_db(period_id):
    if not period_id: return []
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    cursor.execute("SELECT id, date, category, description, amount, type FROM transactions WHERE period_id = ?", (period_id,))
    transactions = cursor.fetchall()
    conn.close()
    # Sort using robust parser to handle mixed formats in DB
    return sorted(transactions, key=lambda x: parse_date_to_datetime(x[1]))

def add_transaction_to_db(transaction_data, period_id):
    # Normalize date before inserting to ensure consistent storage
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    date_str = normalize_date_str(transaction_data[1])
    cursor.execute("INSERT INTO transactions (date, category, description, amount, type, period_id) VALUES (?, ?, ?, ?, ?, ?)",
                   (date_str, transaction_data[2], transaction_data[3], transaction_data[4], transaction_data[5], period_id))
    conn.commit(); conn.close()

def update_transaction_in_db(transaction_id, new_data):
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    # Normalize date before update
    date_str = normalize_date_str(new_data[1])
    cursor.execute("UPDATE transactions SET date = ?, category = ?, description = ?, amount = ? WHERE id = ?",
                   (date_str, new_data[2], new_data[3], new_data[4], transaction_id))
    conn.commit(); conn.close()

def delete_transaction_from_db(transaction_id):
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    cursor.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
    conn.commit(); conn.close()

def get_goals_for_period(period_id):
    if not period_id: return {}
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    cursor.execute("SELECT category, amount FROM goals WHERE period_id = ?", (period_id,))
    goals = {row[0]: row[1] for row in cursor.fetchall()}
    conn.close(); return goals

def save_goals_for_period(goals_data, period_id):
    if not period_id: return
    conn = sqlite3.connect(DB_FILE); cursor = conn.cursor()
    cursor.execute("DELETE FROM goals WHERE period_id = ?", (period_id,))
    for category, amount in goals_data.items():
        if amount > 0:
            cursor.execute("INSERT INTO goals (category, amount, period_id) VALUES (?, ?, ?)",
                           (category, amount, period_id))
    conn.commit(); conn.close()

def import_data_from_file(file_path, period_id):
    if file_path.endswith('.csv'):
        df = pd.read_csv(file_path)
    elif file_path.endswith('.xlsx'):
        df = pd.read_excel(file_path)
    else:
        raise ValueError("Định dạng file không hỗ trợ. Chỉ CSV hoặc XLSX.")
    
    for _, row in df.iterrows():
        if row['type'] == 'income' or (row['type'] == 'expense' and row['category'] != 'Tiết kiệm'):
            add_transaction_to_db([None, row['date'], row['category'], row['description'], row['amount'], row['type']], period_id)
        elif row['category'] == 'Tiết kiệm':
            add_saving_to_db(row['date'], row['description'], row['amount'], period_id)
    
    return len(df)  # Số dòng import thành công

def add_saving_to_db(date, description, amount, period_id):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    date_str = normalize_date_str(date)
    cursor.execute("INSERT INTO savings (date, description, amount, period_id) VALUES (?, ?, ?, ?)",
                   (date_str, description, amount, period_id))
    conn.commit()
    conn.close()

def read_savings_from_db(period_id):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT id, date, description, amount FROM savings WHERE period_id = ?", (period_id,))
    savings = cursor.fetchall()
    conn.close()
    return savings

def ai_analyze_period(period_id):
    transactions = read_transactions_from_db(period_id)
    total_income = sum(t[4] for t in transactions if t[5] == 'income')
    total_expense = sum(t[4] for t in transactions if t[5] == 'expense' and t[2] != 'Tiết kiệm')
    if total_income == 0:
        return None, None
    spent_ratio = total_expense / total_income
    expense_by_cat = {}
    for t in transactions:
        if t[5] == 'expense' and t[2] != 'Tiết kiệm':
            expense_by_cat[t[2]] = expense_by_cat.get(t[2], 0) + t[4]
    if expense_by_cat:
        max_cat = max(expense_by_cat, key=expense_by_cat.get)
        max_amount = expense_by_cat[max_cat]
        suggestion = f"Bạn đã chi {spent_ratio*100:.1f}% thu nhập ({total_expense:,.0f} / {total_income:,.0f}). Danh mục chi cao nhất: {max_cat} ({max_amount:,.0f}). Gợi ý: Giảm chi ở {max_cat} ít nhất 20%."
    else:
        suggestion = "Tình hình tài chính ổn định."
    return suggestion, expense_by_cat

# --- THAY HÀM NÀY (xóa hàm cũ, dán hàm mới) ---
def sync_transactions_from_api(period_id):
    """Đồng bộ từ dữ liệu JSON từ API MockAPI"""
    api_url = "https://68feea9de02b16d1753bccdd.mockapi.io/transactions"  # Thay đổi URL này nếu cần
    response = requests.get(api_url)

    if response.status_code != 200:
        raise Exception("Không thể lấy dữ liệu từ API.")

    transactions = response.json()  # Lấy dữ liệu JSON từ phản hồi API

    count = 0
    for trans in transactions:
        date = trans["date"]
        category = trans["category"]
        description = trans["description"]
        amount = float(trans["amount"])
        trans_type = trans["type"]
        
        # Thêm giao dịch vào DB
        if trans_type == 'income' or (trans_type == 'expense' and category != 'Tiết kiệm'):
            add_transaction_to_db([None, date, category, description, amount, trans_type], period_id)
        elif category == 'Tiết kiệm':
            add_saving_to_db(date, description, amount, period_id)
        
        count += 1
    return count

# --- AUTH HELPERS (mới) ---
def hash_password(password):
    """Hash password with SHA256 (simple demo)."""
    return __import__('hashlib').sha256(password.encode()).hexdigest()

def register_user(username, password):
    if not username or not password:
        return False, "Tên đăng nhập và mật khẩu không được để trống."
    try:
        conn = sqlite3.connect(DB_FILE); cur = conn.cursor()
        cur.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (username, hash_password(password)))
        conn.commit(); conn.close()
        return True, "Đăng ký thành công. Vui lòng đăng nhập."
    except sqlite3.IntegrityError:
        return False, "Tên đăng nhập đã tồn tại."
    except Exception as e:
        return False, f"Lỗi hệ thống: {e}"

def authenticate_user(username, password):
    if not username or not password:
        return False, None
    conn = sqlite3.connect(DB_FILE); cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE username = ? AND password_hash = ?", (username, hash_password(password)))
    row = cur.fetchone(); conn.close()
    return (True, row[0]) if row else (False, None)

# --- LOGIN / REGISTER WINDOWS (mới) ---
class RegisterWindow(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        # make window larger and more readable
        self.title("Đăng Ký")
        self.geometry("600x420")                         # increased size
        self.resizable(False, False)
        self.configure(fg_color=THEME["background"])

        # larger title
        ctk.CTkLabel(self, text="Tạo tài khoản mới", font=("Roboto", 22, "bold")).pack(pady=14)

        # wider entries and larger font
        self.username = ctk.CTkEntry(self, placeholder_text="Tên đăng nhập", width=520, font=("Roboto", 14))
        self.username.pack(padx=30, pady=10, fill="x")
        self.password = ctk.CTkEntry(self, placeholder_text="Mật khẩu", show="*", width=520, font=("Roboto", 14))
        self.password.pack(padx=30, pady=8, fill="x")
        self.confirm = ctk.CTkEntry(self, placeholder_text="Nhập lại mật khẩu", show="*", width=520, font=("Roboto", 14))
        self.confirm.pack(padx=30, pady=8, fill="x")

        # larger button full-width
        ctk.CTkButton(self, text="Đăng Ký", command=self.do_register, fg_color=THEME["accent_gradient"], font=("Roboto", 14, "bold")).pack(pady=18, padx=30, fill="x")

        self.center_window()

    def do_register(self):
        u = self.username.get().strip(); p = self.password.get(); c = self.confirm.get()
        if p != c:
            messagebox.showerror("Lỗi", "Mật khẩu không khớp.")
            return
        ok, msg = register_user(u, p)
        if ok:
            messagebox.showinfo("OK", msg)
            self.destroy()
        else:
            messagebox.showerror("Lỗi", msg)

    def center_window(self):
        self.update_idletasks()
        width = self.winfo_width() or 600
        height = self.winfo_height() or 420
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f'{width}x{height}+{x}+{y}')

class LoginWindow(ctk.CTk):
    def __init__(self):
        super().__init__()
        # larger login window
        self.title("Đăng Nhập")
        self.geometry("700x480")                         # increased size
        self.resizable(False, False)
        self.configure(fg_color=THEME["background"])

        # Larger, clearer title
        ctk.CTkLabel(self, text="Đăng nhập hệ thống", font=("Roboto", 26, "bold")).pack(pady=20)

        # wider entries and larger font for better readability
        self.entry_user = ctk.CTkEntry(self, placeholder_text="Tên đăng nhập", width=560, font=("Roboto", 14))
        self.entry_user.pack(padx=60, pady=12, fill="x")
        self.entry_pass = ctk.CTkEntry(self, placeholder_text="Mật khẩu", show="*", width=560, font=("Roboto", 14))
        self.entry_pass.pack(padx=60, pady=8, fill="x")

        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=18)
        # full-width buttons for easy click
        login_btn = ctk.CTkButton(btn_frame, text="Đăng Nhập", command=self.do_login, fg_color=THEME["accent_gradient"], font=("Roboto", 14, "bold"), width=220)
        login_btn.pack(side="left", padx=12)
        reg_btn = ctk.CTkButton(btn_frame, text="Đăng Ký", command=self.open_register, fg_color=THEME["frame_bg"], text_color=THEME["text_secondary"], font=("Roboto", 14), width=220)
        reg_btn.pack(side="left", padx=12)

        self.center_window()

    def center_window(self):
        self.update_idletasks()
        width = self.winfo_width() or 700
        height = self.winfo_height() or 480
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f'{width}x{height}+{x}+{y}')

    def open_register(self):
        RegisterWindow(self)

    def do_login(self):
        u = self.entry_user.get().strip(); p = self.entry_pass.get()
        ok, user_id = authenticate_user(u, p)
        if ok:
            messagebox.showinfo("Chào mừng", f"Đăng nhập thành công: {u}")
            self.destroy()
            app = App()  # keep App unchanged (shared data)
            app.mainloop()
        else:
            messagebox.showerror("Lỗi", "Tên đăng nhập hoặc mật khẩu không đúng.")

# --- CÁC LỚP GIAO DIỆN ---
class EditWindow(ctk.CTkToplevel):
    def __init__(self, parent, transaction_data, master_frame):
        super().__init__(parent); self.master_frame = master_frame
        self.transaction_id, _, _, _, _, self.transaction_type = transaction_data

        self.title("Chỉnh Sửa Giao Dịch"); self.geometry("650x350")
        self.configure(fg_color=THEME["background"])

        self.date_entry = ctk.CTkEntry(self, font=FONT_BODY_NORMAL); self.date_entry.insert(0, transaction_data[1]); self.date_entry.pack(pady=10, padx=20, fill="x")
        self.category_combobox = ctk.CTkComboBox(self, values=CATEGORIES, font=FONT_BODY_NORMAL); self.category_combobox.set(transaction_data[2]); self.category_combobox.pack(pady=10, padx=20, fill="x")
        self.desc_entry = ctk.CTkEntry(self, font=FONT_BODY_NORMAL); self.desc_entry.insert(0, transaction_data[3]); self.desc_entry.pack(pady=10, padx=20, fill="x")
        self.amount_entry = ctk.CTkEntry(self, font=FONT_BODY_NORMAL); self.amount_entry.insert(0, transaction_data[4]); self.amount_entry.pack(pady=10, padx=20, fill="x")
        save_button = ctk.CTkButton(self, text="Lưu Thay Đổi", command=self.save_changes, font=FONT_BODY_BOLD, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); save_button.pack(pady=20)
        self.center_window(); self.transient(parent); self.grab_set()

    def center_window(self):
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f'{width}x{height}+{x}+{y}')

    def save_changes(self):
        new_data = [self.transaction_id, self.date_entry.get(), self.category_combobox.get(), self.desc_entry.get(), self.amount_entry.get(), self.transaction_type]
        update_transaction_in_db(self.transaction_id, new_data)
        self.master_frame.refresh_data(); self.destroy()

class BaseTransactionFrame(ctk.CTkFrame):
    def __init__(self, parent, controller, transaction_type):
        super().__init__(parent, fg_color=THEME["background"]); self.controller = controller; self.transaction_type = transaction_type
        self.setup_ui()

    def setup_ui(self):
        action_frame = ctk.CTkFrame(self, fg_color="transparent"); action_frame.pack(padx=20, pady=(0, 10), fill="x", side="bottom")
        edit_button = ctk.CTkButton(action_frame, text="Sửa", command=self.edit_selected, font=FONT_BODY_BOLD, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); edit_button.pack(side="left", padx=10, pady=10)
        delete_button = ctk.CTkButton(action_frame, text="Xóa", command=self.delete_selected, fg_color="#c026d3", hover_color="#a31db1", font=FONT_BODY_BOLD); delete_button.pack(side="left", padx=10, pady=10)

        tree_frame = ctk.CTkFrame(self, fg_color=THEME["frame_bg"], corner_radius=16); tree_frame.pack(padx=20, pady=(0, 10), fill="both", expand=True)
        style = ttk.Style(); style.theme_use("default")
        style.configure("Treeview", background=THEME["frame_bg"], foreground=THEME["text_primary"], rowheight=30, fieldbackground=THEME["frame_bg"], bordercolor=THEME["frame_bg"], borderwidth=0, font=FONT_BODY_NORMAL)
        style.map('Treeview', background=[('selected', THEME["accent_gradient"][0])])
        style.configure("Treeview.Heading", background=THEME["background"], foreground=THEME["text_secondary"], relief="flat", font=FONT_BODY_BOLD)

        columns = ("id", "date", "description", "category", "amount"); self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", style="Treeview")
        self.tree.heading("date", text="Ngày"); self.tree.heading("description", text="Mô tả"); self.tree.heading("category", text="Danh mục"); self.tree.heading("amount", text="Số tiền")
        self.tree.column("id", width=0, stretch=False); self.tree.column("date", width=110, anchor=ctk.CENTER); self.tree.column("description", width=380); self.tree.column("category", width=180); self.tree.column("amount", width=150, anchor="e")
        scrollbar = ctk.CTkScrollbar(tree_frame, command=self.tree.yview, button_color=THEME["accent_gradient"][0], button_hover_color=THEME["accent_gradient_hover"][0]); self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=5, pady=5); scrollbar.pack(side="right", fill="y", pady=5, padx=(0,5))
        self.tree.tag_configure('income', foreground=THEME["success"]); self.tree.tag_configure('expense', foreground=THEME["error"])

    def edit_selected(self):
        selected_item = self.tree.focus()
        if not selected_item: messagebox.showwarning("Chưa chọn", "Vui lòng chọn một giao dịch để sửa."); return
        transaction_id = self.tree.item(selected_item)['values'][0]
        active_period_id_to_read = None
        if hasattr(self, 'period_combobox'):
            selected_period_name = self.period_combobox.get()
            selected_period = next((p for p in self.all_periods if p[1] == selected_period_name), None)
            if selected_period: active_period_id_to_read = selected_period[0]
        elif self.controller.active_period:
            active_period_id_to_read = self.controller.active_period[0]
        if not active_period_id_to_read: return
        all_db_transactions = read_transactions_from_db(active_period_id_to_read)
        original_data = next((t for t in all_db_transactions if t[0] == transaction_id), None)
        if original_data: EditWindow(self, original_data, self)

    def delete_selected(self):
        selected_item = self.tree.focus()
        if not selected_item: messagebox.showwarning("Chưa chọn", "Vui lòng chọn một giao dịch để xóa."); return
        transaction_id = self.tree.item(selected_item)['values'][0]
        if messagebox.askyesno("Xác nhận xóa", "Bạn có chắc chắn muốn xóa giao dịch này không?"):
            delete_transaction_from_db(transaction_id); self.refresh_data()

class PeriodManagementFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=THEME["background"]); self.controller = controller;
        title = ctk.CTkLabel(self, text="Quản Lý Kỳ Tài Chính", font=FONT_HEADING_1, text_color=THEME["text_primary"]); title.pack(pady=20, padx=20, anchor="w")
        current_period_frame = ctk.CTkFrame(self, fg_color=THEME["frame_bg"], corner_radius=16); current_period_frame.pack(pady=10, padx=20, fill="x", ipady=10)
        self.current_period_label = ctk.CTkLabel(current_period_frame, text="", font=FONT_BODY_BOLD); self.current_period_label.pack(pady=10)
        action_frame = ctk.CTkFrame(self, fg_color="transparent"); action_frame.pack(pady=10, padx=20)
        self.new_period_button = ctk.CTkButton(action_frame, text="Bắt Đầu Kỳ Mới", command=self.open_new_period_window, font=FONT_BODY_BOLD, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); self.new_period_button.pack(side="left", padx=10)
        self.end_period_button = ctk.CTkButton(action_frame, text="Kết Thúc Kỳ Hiện Tại", command=self.confirm_end_period, fg_color="#d97706", hover_color="#b45309", font=FONT_BODY_BOLD); self.end_period_button.pack(side="left", padx=10)
        self.refresh_period_info()

    def refresh_period_info(self):
        active_period = self.controller.active_period
        if active_period:
            _id, name, start, end = active_period
            self.current_period_label.configure(text=f"KỲ HIỆN TẠI: {name.upper()}  ({start} -> {end})", text_color=THEME["success"]); self.end_period_button.configure(state="normal")
        else:
            self.current_period_label.configure(text="CHƯA CÓ KỲ HOẠT ĐỘNG. VUI LÒNG TẠO MỘT KỲ MỚI.", text_color=THEME["error"]); self.end_period_button.configure(state="disabled")

    def open_new_period_window(self): NewPeriodWindow(self, self.controller)
    def confirm_end_period(self):
        if messagebox.askyesno("Xác nhận", "Bạn có chắc muốn kết thúc kỳ tài chính hiện tại không?"):
            end_current_period(); self.controller.update_active_period(); self.refresh_period_info()

class NewPeriodWindow(ctk.CTkToplevel):
    def __init__(self, parent, controller):
        super().__init__(parent); self.controller = controller; self.parent_frame = parent
        self.title("Tạo Kỳ Tài Chính Mới"); self.geometry("400x250")
        self.configure(fg_color=THEME["background"])

        self.name_entry = ctk.CTkEntry(self, placeholder_text="Tên kỳ (VD: Tháng 10/2025)", font=FONT_BODY_NORMAL); self.name_entry.pack(pady=10, padx=20, fill="x")
        self.start_date_entry = ctk.CTkEntry(self, placeholder_text="Ngày bắt đầu (DD-MM-YYYY)", font=FONT_BODY_NORMAL); self.start_date_entry.insert(0, datetime.now().strftime(DATE_FORMAT)); self.start_date_entry.pack(pady=10, padx=20, fill="x")
        self.end_date_entry = ctk.CTkEntry(self, placeholder_text="Ngày kết thúc (DD-MM-YYYY)", font=FONT_BODY_NORMAL); self.end_date_entry.pack(pady=10, padx=20, fill="x")
        save_button = ctk.CTkButton(self, text="Lưu và Bắt Đầu", command=self.save_new_period, font=FONT_BODY_BOLD, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); save_button.pack(pady=20)
        self.center_window(); self.transient(parent); self.grab_set()

    def center_window(self):
        self.update_idletasks(); width = self.winfo_width(); height = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (width // 2); y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f'{width}x{height}+{x}+{y}')

    def save_new_period(self):
        name, start, end = self.name_entry.get(), self.start_date_entry.get(), self.end_date_entry.get()
        if not all((name, start, end)): messagebox.showerror("Lỗi", "Vui lòng nhập đầy đủ thông tin."); return
        create_new_period(name, start, end); self.controller.update_active_period(); self.parent_frame.refresh_period_info(); self.destroy()

class IncomeEntryFrame(BaseTransactionFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, controller, transaction_type='income')
        self.period_label = ctk.CTkLabel(self, text="", font=FONT_BODY_BOLD, text_color=THEME["text_secondary"]); self.period_label.pack(padx=20, pady=(10,0), side="top", fill="x", anchor="w")
        input_frame = ctk.CTkFrame(self, fg_color=THEME["frame_bg"], corner_radius=16); input_frame.pack(padx=20, pady=10, fill="x", side="top", ipady=5)

        self.date_entry = ctk.CTkEntry(input_frame, placeholder_text="Ngày (DD-MM-YYYY)", font=FONT_BODY_NORMAL); self.date_entry.insert(0, datetime.now().strftime(DATE_FORMAT)); self.date_entry.pack(side="left", padx=10, pady=10)
        self.desc_entry = ctk.CTkEntry(input_frame, placeholder_text="Mô tả", width=300, font=FONT_BODY_NORMAL); self.desc_entry.pack(side="left", padx=10, pady=10, expand=True, fill="x")
        self.amount_entry = ctk.CTkEntry(input_frame, placeholder_text="Số tiền thu (+)", font=FONT_BODY_NORMAL); self.amount_entry.pack(side="left", padx=10, pady=10)
        self.category_combobox = ctk.CTkComboBox(input_frame, values=INCOME_CATEGORIES, font=FONT_BODY_NORMAL); self.category_combobox.set("Lương"); self.category_combobox.pack(side="left", padx=10, pady=10)
        self.add_button = ctk.CTkButton(input_frame, text="Thêm Thu Nhập", command=self.add_income, font=FONT_BODY_BOLD, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); self.add_button.pack(side="left", padx=10, pady=10)

    def add_income(self):
        date, desc, cat, amount = self.date_entry.get(), self.desc_entry.get(), self.category_combobox.get(), self.amount_entry.get()
        if not all((date, desc, cat, amount)): messagebox.showwarning("Thiếu thông tin", "Vui lòng điền đủ các trường."); return
        add_transaction_to_db([None, date, cat, desc, amount, 'income'], self.controller.active_period[0])
        self.desc_entry.delete(0, ctk.END); self.amount_entry.delete(0, ctk.END); self.refresh_data()

    def refresh_data(self):
        active_period = self.controller.active_period
        if active_period:
            self.period_label.configure(text=f"Đang nhập cho kỳ: {active_period[1]} ({active_period[2]} - {active_period[3]})"); self.add_button.configure(state="normal")
        else:
            self.period_label.configure(text="Không có kỳ hoạt động. Vui lòng vào 'Quản Lý Kỳ' để tạo."); self.add_button.configure(state="disabled")
        for item in self.tree.get_children(): self.tree.delete(item)
        if not active_period: return
        transactions_in_period = read_transactions_from_db(active_period[0])
        for trans in transactions_in_period:
            if trans[5] == self.transaction_type:
                self.tree.insert("", ctk.END, values=(trans[0], trans[1], trans[3], trans[2], f"+ {trans[4]:,.0f}"), tags=('income',))

class ExpenseEntryFrame(BaseTransactionFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, controller, transaction_type='expense')
        self.period_label = ctk.CTkLabel(self, text="", font=FONT_BODY_BOLD, text_color=THEME["text_secondary"]); self.period_label.pack(padx=20, pady=(10,0), side="top", fill="x", anchor="w")
        input_frame = ctk.CTkFrame(self, fg_color=THEME["frame_bg"], corner_radius=16); input_frame.pack(padx=20, pady=10, fill="x", side="top", ipady=5)
        self.date_entry = ctk.CTkEntry(input_frame, placeholder_text="Ngày (DD-MM-YYYY)", font=FONT_BODY_NORMAL); self.date_entry.insert(0, datetime.now().strftime(DATE_FORMAT)); self.date_entry.pack(side="left", padx=10, pady=10)
        self.desc_entry = ctk.CTkEntry(input_frame, placeholder_text="Mô tả", width=300, font=FONT_BODY_NORMAL); self.desc_entry.pack(side="left", padx=10, pady=10, expand=True, fill="x")
        self.amount_entry = ctk.CTkEntry(input_frame, placeholder_text="Số tiền chi (-)", font=FONT_BODY_NORMAL); self.amount_entry.pack(side="left", padx=10, pady=10)
        self.category_combobox = ctk.CTkComboBox(input_frame, values=[cat for cat in EXPENSE_CATEGORIES if cat != "Tiết kiệm"], font=FONT_BODY_NORMAL); self.category_combobox.set("Ăn uống"); self.category_combobox.pack(side="left", padx=10, pady=10)
        self.add_button = ctk.CTkButton(input_frame, text="Thêm Chi Tiêu", command=self.add_expense, font=FONT_BODY_BOLD, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); self.add_button.pack(side="left", padx=10, pady=10)

    def add_expense(self):
        date, desc, cat, amount = self.date_entry.get(), self.desc_entry.get(), self.category_combobox.get(), self.amount_entry.get()
        if not all((date, desc, cat, amount)): messagebox.showwarning("Thiếu thông tin", "Vui lòng điền đủ các trường."); return
        add_transaction_to_db([None, date, cat, desc, amount, 'expense'], self.controller.active_period[0])
        self.desc_entry.delete(0, ctk.END); self.amount_entry.delete(0, ctk.END); self.refresh_data()

    def refresh_data(self):
        active_period = self.controller.active_period
        if active_period:
            self.period_label.configure(text=f"Đang nhập cho kỳ: {active_period[1]} ({active_period[2]} - {active_period[3]})"); self.add_button.configure(state="normal")
        else:
            self.period_label.configure(text="Không có kỳ hoạt động. Vui lòng vào 'Quản Lý Kỳ' để tạo."); self.add_button.configure(state="disabled")
        for item in self.tree.get_children(): self.tree.delete(item)
        if not active_period: return
        transactions_in_period = read_transactions_from_db(active_period[0])
        for trans in transactions_in_period:
            if trans[5] == self.transaction_type and trans[2] != "Tiết kiệm":
                self.tree.insert("", ctk.END, values=(trans[0], trans[1], trans[3], trans[2], f"- {trans[4]:,.0f}"), tags=('expense',))

class GoalsFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=THEME["background"]); self.controller = controller; self.goal_entries = {}

        main_frame = ctk.CTkFrame(self, fg_color="transparent"); main_frame.pack(padx=20, pady=20, fill="both", expand=True)
        title_frame = ctk.CTkFrame(main_frame, fg_color="transparent"); title_frame.pack(fill="x", pady=(0, 10), anchor="w")
        ctk.CTkLabel(title_frame, text="Thiết Lập Ngân Sách & Mục Tiêu", font=FONT_HEADING_1, text_color=THEME["text_primary"]).pack(anchor="w")
        self.active_period_label = ctk.CTkLabel(title_frame, text="", font=FONT_BODY_NORMAL, text_color=THEME["text_secondary"]); self.active_period_label.pack(anchor="w")

        scrollable_frame = ctk.CTkScrollableFrame(main_frame, fg_color=THEME["frame_bg"], corner_radius=16)
        scrollable_frame.pack(fill="both", expand=True, pady=10)
        scrollable_frame.grid_columnconfigure(1, weight=1)

        for i, category in enumerate(CATEGORIES):
            label = ctk.CTkLabel(scrollable_frame, text=category, font=FONT_BODY_NORMAL, text_color=THEME["text_primary"]); label.grid(row=i, column=0, padx=20, pady=10, sticky="w")
            entry = ctk.CTkEntry(scrollable_frame, placeholder_text=f"Nhập mục tiêu cho {category}", font=FONT_BODY_NORMAL); entry.grid(row=i, column=1, padx=20, pady=10, sticky="ew")
            self.goal_entries[category] = entry

        self.save_button = ctk.CTkButton(main_frame, text="Lưu Toàn Bộ", font=FONT_BODY_BOLD, command=self.save_goals, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); self.save_button.pack(pady=20, anchor="e", padx=10)

    def refresh_data(self):
        active_period = self.controller.active_period
        if active_period:
            self.active_period_label.configure(text=f"Đang thiết lập cho kỳ: {active_period[1]}"); self.save_button.configure(state="normal")
            saved_goals = get_goals_for_period(active_period[0])
            for category, entry in self.goal_entries.items():
                amount = saved_goals.get(category, ""); entry.delete(0, 'end')
                if amount: entry.insert(0, str(amount))
        else:
            self.active_period_label.configure(text="Không có kỳ hoạt động. Vui lòng vào 'Quản Lý Kỳ' để tạo."); self.save_button.configure(state="disabled")
            for entry in self.goal_entries.values(): entry.delete(0, 'end')

    def save_goals(self):
        active_period = self.controller.active_period
        if not active_period: messagebox.showerror("Lỗi", "Không có kỳ hoạt động để lưu."); return
        goals_to_save = {}
        try:
            for category, entry in self.goal_entries.items():
                amount_str = entry.get()
                if amount_str: goals_to_save[category] = float(amount_str)
        except ValueError: messagebox.showerror("Lỗi", "Số tiền phải là một con số."); return
        save_goals_for_period(goals_to_save, active_period[0]); messagebox.showinfo("Thành công", "Đã lưu ngân sách và mục tiêu cho kỳ hiện tại.")

class LogSavingsFrame(BaseTransactionFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, controller, transaction_type='expense')
        self.period_label = ctk.CTkLabel(self, text="", font=FONT_BODY_BOLD, text_color=THEME["text_secondary"]); self.period_label.pack(padx=20, pady=(10,0), side="top", fill="x", anchor="w")
        input_frame = ctk.CTkFrame(self, fg_color=THEME["frame_bg"], corner_radius=16); input_frame.pack(padx=20, pady=10, fill="x", side="top", ipady=5)
        self.date_entry = ctk.CTkEntry(input_frame, placeholder_text="Ngày (DD-MM-YYYY)", font=FONT_BODY_NORMAL); self.date_entry.insert(0, datetime.now().strftime(DATE_FORMAT)); self.date_entry.pack(side="left", padx=10, pady=10)
        self.desc_entry = ctk.CTkEntry(input_frame, placeholder_text="Mô tả (VD: Bỏ heo, Chuyển khoản TK)", width=400, font=FONT_BODY_NORMAL); self.desc_entry.pack(side="left", padx=10, pady=10, expand=True, fill="x")
        self.amount_entry = ctk.CTkEntry(input_frame, placeholder_text="Số tiền đã tiết kiệm", font=FONT_BODY_NORMAL); self.amount_entry.pack(side="left", padx=10, pady=10)
        self.add_button = ctk.CTkButton(input_frame, text="Ghi Tiết Kiệm", command=self.log_saving, font=FONT_BODY_BOLD, fg_color=THEME["accent_gradient"], hover_color=THEME["accent_gradient_hover"]); self.add_button.pack(side="left", padx=10, pady=10)

    def log_saving(self):
        date, desc, amount = self.date_entry.get(), self.desc_entry.get(), self.amount_entry.get()
        if not all((date, desc, amount)): messagebox.showwarning("Thiếu thông tin", "Vui lòng điền đủ các trường."); return
        add_saving_to_db(date, desc, amount, self.controller.active_period[0])
        self.desc_entry.delete(0, ctk.END); self.amount_entry.delete(0, ctk.END); self.refresh_data()

    def refresh_data(self):
        active_period = self.controller.active_period
        if active_period:
            self.period_label.configure(text=f"Đang ghi tiết kiệm cho kỳ: {active_period[1]} ({active_period[2]} - {active_period[3]})"); self.add_button.configure(state="normal")
        else:
            self.period_label.configure(text="Không có kỳ hoạt động. Vui lòng vào 'Quản Lý Kỳ' để tạo."); self.add_button.configure(state="disabled")
        for item in self.tree.get_children(): self.tree.delete(item)
        if not active_period: return
        savings_in_period = read_savings_from_db(active_period[0])
        for sav in savings_in_period:
            self.tree.insert("", ctk.END, values=(sav[0], sav[1], sav[2], "Tiết kiệm", f"- {sav[3]:,.0f}"), tags=('expense',))

class ReportFrame(BaseTransactionFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, controller, transaction_type=None)

        self.bottom_frame = ctk.CTkFrame(self, fg_color="transparent"); self.bottom_frame.pack(side="bottom", fill="x", padx=20, pady=10)

        selection_frame = ctk.CTkFrame(self.bottom_frame, fg_color="transparent"); selection_frame.pack(pady=(0, 10))
        ctk.CTkLabel(selection_frame, text="Chọn Kỳ Báo Cáo:", font=FONT_BODY_BOLD, text_color=THEME["text_primary"]).pack(side="left", padx=10)
        self.period_combobox = ctk.CTkComboBox(selection_frame, values=[], font=FONT_BODY_NORMAL, width=300, command=self.refresh_data); self.period_combobox.pack(side="left", padx=10)

        summary_frame = ctk.CTkFrame(self.bottom_frame, height=80, fg_color=THEME["frame_bg"], corner_radius=16); summary_frame.pack(fill="x")
        summary_frame.grid_columnconfigure((0, 1, 2), weight=1)
        self.total_income_label = ctk.CTkLabel(summary_frame, text="", font=FONT_HEADING_2, text_color=THEME["success"]); self.total_income_label.grid(row=0, column=0, pady=20)
        self.total_expense_label = ctk.CTkLabel(summary_frame, text="", font=FONT_HEADING_2, text_color=THEME["error"]); self.total_expense_label.grid(row=0, column=1, pady=20)
        self.balance_label = ctk.CTkLabel(summary_frame, text="", font=FONT_HEADING_2, text_color=THEME["text_primary"]); self.balance_label.grid(row=0, column=2, pady=20)

        self.tree.master.pack_configure(side="top", fill="both", expand=True, padx=20, pady=20)

        self.tree.configure(columns=("category", "budget", "actual", "difference"))
        self.tree.heading("category", text="Danh Mục Chi Tiêu/Tiết Kiệm"); self.tree.heading("budget", text="Ngân Sách/Mục Tiêu"); self.tree.heading("actual", text="Thực Tế"); self.tree.heading("difference", text="Chênh Lệch")
        self.tree.column("category", width=250, anchor="w"); self.tree.column("budget", width=150, anchor="e"); self.tree.column("actual", width=150, anchor="e"); self.tree.column("difference", width=150, anchor="e")
        self.all_periods = []
        self.tree.tag_configure("good", foreground=THEME["success"]); self.tree.tag_configure("bad", foreground=THEME["error"])
        self.tree.tag_configure("savings", font=("Roboto", 14, "bold"))
        export_button = ctk.CTkButton(self.bottom_frame, text="Xuất Báo Cáo CSV", command=self.export_to_csv, fg_color=THEME["accent_gradient"])
        export_button.pack(pady=10)

    def populate_period_combobox(self):
        self.all_periods = get_all_periods()
        period_names = [p[1] for p in self.all_periods] if self.all_periods else ["Không có kỳ nào"]
        self.period_combobox.configure(values=period_names)
        active_period = self.controller.active_period
        if active_period: self.period_combobox.set(active_period[1])
        elif period_names: self.period_combobox.set(period_names[0])
        else: self.period_combobox.set("")

    def refresh_data(self, event=None):
        for item in self.tree.get_children(): self.tree.delete(item)
        selected_period_name = self.period_combobox.get()
        if not selected_period_name or selected_period_name == "Không có kỳ nào":
            self.total_income_label.configure(text="Tổng Thu\nN/A"); self.total_expense_label.configure(text="Tổng Chi\nN/A"); self.balance_label.configure(text="Số Dư\nN/A"); return

        selected_period = next((p for p in self.all_periods if p[1] == selected_period_name), None)
        if not selected_period: return

        transactions = read_transactions_from_db(selected_period[0])
        goals = get_goals_for_period(selected_period[0])
        total_income, total_outflow = 0, 0; actual_spending = {}

        for trans in transactions:
            _, _, category, _, amount, trans_type = trans
            if trans_type == 'income': total_income += amount
            else:
                actual_spending[category] = actual_spending.get(category, 0) + amount
                total_outflow += amount

        for category, budget in goals.items():
            actual = actual_spending.get(category, 0); difference = budget - actual
            is_savings = (category == "Tiết kiệm")
            if is_savings:
                diff_text = f"+{actual - budget:,.0f}" if actual >= budget else f"{actual - budget:,.0f}"
                tag = "good" if actual >= budget else "bad"
            else:
                diff_text = f"+{difference:,.0f}" if difference >= 0 else f"{difference:,.0f}";
                tag = "good" if difference >= 0 else "bad"

            tags_to_apply = (tag, "savings") if is_savings else (tag,)
            self.tree.insert("", "end", values=(category, f"{budget:,.0f}", f"{actual:,.0f}", diff_text), tags=tags_to_apply)

        balance = total_income - total_outflow
        self.total_income_label.configure(text=f"Tổng Thu\n{total_income:,.0f} VNĐ");
        self.total_expense_label.configure(text=f"Tổng Chi (gồm TK)\n{total_outflow:,.0f} VNĐ");
        self.balance_label.configure(text=f"Số Dư Cuối\n{balance:,.0f} VNĐ")

    def export_to_csv(self):
        selected_period_name = self.period_combobox.get()
        selected_period = next((p for p in self.all_periods if p[1] == selected_period_name), None)
        if not selected_period:
            return
        transactions = read_transactions_from_db(selected_period[0])
        df = pd.DataFrame(transactions, columns=["id", "date", "category", "description", "amount", "type"])
        df.to_csv(f"report_{selected_period_name}.csv", index=False)
        messagebox.showinfo("Thành công", "Đã xuất báo cáo ra CSV.")

class DashboardFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=THEME["background"])
        self.controller = controller; self.all_periods = []

        header_frame = ctk.CTkFrame(self, fg_color="transparent")
        header_frame.pack(padx=20, pady=(20, 10), fill="x", anchor="w")
        ctk.CTkLabel(header_frame, text="Dashboard Tổng Quan", font=FONT_HEADING_1, text_color=THEME["text_primary"]).pack(side="left")

        self.period_combobox = ctk.CTkComboBox(header_frame, values=[], font=FONT_BODY_NORMAL, width=300, command=self.refresh_data); self.period_combobox.pack(side="right")
        ctk.CTkLabel(header_frame, text="Chọn Kỳ Báo Cáo:", font=FONT_BODY_BOLD, text_color=THEME["text_primary"]).pack(side="right", padx=10)

        self.dashboard_content_frame = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=THEME["accent_gradient"][0], scrollbar_button_hover_color=THEME["accent_gradient_hover"][0]);
        self.dashboard_content_frame.pack(padx=10, pady=10, fill="both", expand=True)

    # ------------------------------------------------------------------
    def create_spending_overview(self, parent, budget, actual):
        ctk.CTkLabel(parent, text="Tổng Quan Chi Tiêu", font=FONT_HEADING_2, text_color=THEME["text_primary"]).pack(pady=15)
        spent_ratio = actual / budget if budget > 0 else 0
        ctk.CTkLabel(parent, text=f"Đã chi: {actual:,.0f} / {budget:,.0f} VNĐ", font=FONT_BODY_NORMAL, text_color=THEME["text_secondary"]).pack()
        progress = ctk.CTkProgressBar(parent, width=300, height=20)
        progress.pack(pady=10)
        progress.set(spent_ratio)
        if spent_ratio > 1:
            progress.configure(progress_color=THEME["error"])
            ctk.CTkLabel(parent, text="Vượt ngân sách!", text_color=THEME["error"], font=FONT_BODY_BOLD).pack()
        elif spent_ratio > 0.8:
            progress.configure(progress_color="#FFA500")
            ctk.CTkLabel(parent, text="Gần vượt ngân sách!", text_color="#FFA500", font=FONT_BODY_BOLD).pack()
        else:
            progress.configure(progress_color=THEME["success"])
            ctk.CTkLabel(parent, text="Trong giới hạn", text_color=THEME["success"], font=FONT_BODY_NORMAL).pack()

    # ------------------------------------------------------------------
    def create_detailed_breakdown_tables(self, parent, goals, income_data, expense_data):
        ctk.CTkLabel(parent, text="Phân Tích Chi Tiết", font=FONT_HEADING_2, text_color=THEME["text_primary"]).pack(pady=15, anchor="w", padx=20)

        tabview = ctk.CTkTabview(parent, fg_color=THEME["background"], segmented_button_selected_color=THEME["accent_gradient"][0])
        tabview.pack(fill="both", expand=True, padx=20, pady=10)
        tabview.add("Thu Nhập"); tabview.add("Chi Tiêu")

        # Thu nhập
        income_tree = ttk.Treeview(tabview.tab("Thu Nhập"), columns=("cat", "goal", "actual"), show="headings", height=8)
        income_tree.heading("cat", text="Nguồn"); income_tree.heading("goal", text="Mục tiêu"); income_tree.heading("actual", text="Thực tế")
        income_tree.column("cat", width=150); income_tree.column("goal", width=120, anchor="e"); income_tree.column("actual", width=120, anchor="e")
        for cat in INCOME_CATEGORIES:
            goal = goals.get(cat, 0); actual = income_data.get(cat, 0)
            income_tree.insert("", "end", values=(cat, f"{goal:,.0f}", f"{actual:,.0f}"))
        income_tree.pack(fill="both", expand=True, padx=10, pady=10)

        # Chi tiêu
        expense_tree = ttk.Treeview(tabview.tab("Chi Tiêu"), columns=("cat", "goal", "actual"), show="headings", height=8)
        expense_tree.heading("cat", text="Danh mục"); expense_tree.heading("goal", text="Ngân sách"); expense_tree.heading("actual", text="Thực tế")
        expense_tree.column("cat", width=150); expense_tree.column("goal", width=120, anchor="e"); expense_tree.column("actual", width=120, anchor="e")
        for cat in [c for c in EXPENSE_CATEGORIES if c != "Tiết kiệm"]:
            goal = goals.get(cat, 0); actual = expense_data.get(cat, 0)
            expense_tree.insert("", "end", values=(cat, f"{goal:,.0f}", f"{actual:,.0f}"))
        expense_tree.pack(fill="both", expand=True, padx=10, pady=10)

    # ------------------------------------------------------------------
    def create_budget_vs_actual_barchart(self, parent, goals, actual_expense):
        ctk.CTkLabel(parent, text="So Sánh Ngân Sách & Thực Tế", font=FONT_HEADING_2, text_color=THEME["text_primary"]).pack(pady=10)

        categories = [c for c in EXPENSE_CATEGORIES if c != "Tiết kiệm" and goals.get(c, 0) > 0]
        if not categories:
            ctk.CTkLabel(parent, text="Chưa có ngân sách chi tiêu.", text_color=THEME["text_secondary"]).pack(pady=50)
            return

        budget_vals = [goals.get(c, 0) for c in categories]
        actual_vals = [actual_expense.get(c, 0) for c in categories]

        fig, ax = plt.subplots(figsize=(7, 4))
        fig.patch.set_facecolor(THEME["frame_bg"])
        ax.set_facecolor(THEME["frame_bg"])

        x = np.arange(len(categories))
        width = 0.35
        bars1 = ax.bar(x - width/2, budget_vals, width, label='Ngân sách', color=THEME["success"])
        bars2 = ax.bar(x + width/2, actual_vals, width, label='Thực tế', color=THEME["error"])

        ax.set_ylabel('Số tiền (VNĐ)', color=THEME["text_secondary"])
        ax.set_title('Ngân Sách vs Thực Tế', color=THEME["text_primary"])
        ax.set_xticks(x)
        ax.set_xticklabels(categories, rotation=45, ha='right', color=THEME["text_secondary"])
        ax.legend(facecolor=THEME["frame_bg"], labelcolor=THEME["text_primary"])
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(format_yticks))
        for tick in ax.get_yticklabels(): tick.set_color(THEME["text_secondary"])

        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=15, pady=10)

    # ------------------------------------------------------------------
    def create_spending_trend_chart(self, parent, transactions, total_budget, start_date, end_date):
        ctk.CTkLabel(parent, text="Xu Hướng Chi Tiêu Theo Ngày", font=FONT_HEADING_2, text_color=THEME["text_primary"]).pack(pady=10)

        if not transactions:
            ctk.CTkLabel(parent, text="Chưa có dữ liệu giao dịch.", text_color=THEME["text_secondary"]).pack(pady=50)
            return

        df = pd.DataFrame(transactions, columns=["id", "date", "cat", "desc", "amount", "type"])
        # Use flexible parsing (dayfirst=True) and drop unparsable rows
        df['date'] = pd.to_datetime(df['date'], dayfirst=True, infer_datetime_format=True, errors='coerce')
        df = df.dropna(subset=['date'])
        df = df.sort_values('date')

        daily_expense = df[df['type'] == 'expense'].groupby('date')['amount'].sum()
        cumulative = daily_expense.cumsum()

        fig, ax = plt.subplots(figsize=(7, 4))
        fig.patch.set_facecolor(THEME["frame_bg"])
        ax.set_facecolor(THEME["frame_bg"])

        dates = mdates.date2num(daily_expense.index.to_pydatetime())
        ax.plot(dates, cumulative, color=THEME["accent_gradient"][0], linewidth=2.5, marker='o', markersize=4)

        # Đường ngân sách trung bình
        start = parse_date_to_datetime(start_date)
        end = parse_date_to_datetime(end_date)
        days = (end - start).days + 1
        avg_per_day = total_budget / days if days > 0 else 0
        # Build avg_line with same length as dates (cumulative target line)
        if len(dates) > 0:
            avg_line = np.linspace(0, total_budget, len(dates))
            ax.plot(dates, avg_line, color=THEME["success"], linestyle="--", label=f"Ngân sách trung bình/ngày: {avg_per_day:,.0f}")

        ax.set_title("Xu Hướng Chi Tiêu", color=THEME["text_primary"])
        ax.set_ylabel("Tổng chi tích lũy (VNĐ)", color=THEME["text_secondary"])
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%d-%m-%Y'))
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, len(dates)//7)))
        plt.setp(ax.get_xticklabels(), rotation=45, ha='right', color=THEME["text_secondary"])
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(format_yticks))
        for tick in ax.get_yticklabels(): tick.set_color(THEME["text_secondary"])
        ax.legend(facecolor=THEME["frame_bg"], labelcolor=THEME["text_primary"])

        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=15, pady=10)

    def populate_period_combobox(self):
        self.all_periods = get_all_periods()
        period_names = [p[1] for p in self.all_periods] if self.all_periods else ["Không có kỳ nào"]
        self.period_combobox.configure(values=period_names)
        active_period = self.controller.active_period
        if active_period: self.period_combobox.set(active_period[1])
        elif period_names: self.period_combobox.set(period_names[0])
        else: self.period_combobox.set("")

    def refresh_data(self, event=None):
        for widget in self.dashboard_content_frame.winfo_children(): widget.destroy()
        selected_period_name = self.period_combobox.get()
        if not selected_period_name or selected_period_name == "Không có kỳ nào":
            ctk.CTkLabel(self.dashboard_content_frame, text="Vui lòng chọn hoặc tạo một kỳ tài chính để xem báo cáo.", font=FONT_HEADING_1).pack(pady=50); return

        selected_period = next((p for p in self.all_periods if p[1] == selected_period_name), None)
        if not selected_period: return

        transactions = read_transactions_from_db(selected_period[0])
        goals = get_goals_for_period(selected_period[0])

        total_income, total_spending = 0, 0
        actual_income_by_cat = {}; actual_expense_by_cat = {}

        for trans in transactions:
            _, _, category, _, amount, trans_type = trans
            if trans_type == 'income':
                total_income += amount
                actual_income_by_cat[category] = actual_income_by_cat.get(category, 0) + amount
            else:
                actual_expense_by_cat[category] = actual_expense_by_cat.get(category, 0) + amount
                if category != 'Tiết kiệm':
                    total_spending += amount

        total_budget_expense = sum(goals.get(cat, 0) for cat in EXPENSE_CATEGORIES if cat != "Tiết kiệm")

        row1_frame = ctk.CTkFrame(self.dashboard_content_frame, fg_color="transparent"); row1_frame.pack(fill="x", pady=(0, 20), expand=True)
        row1_frame.grid_columnconfigure(0, weight=1); row1_frame.grid_columnconfigure(1, weight=2)
        overview_frame = ctk.CTkFrame(row1_frame, fg_color=THEME["frame_bg"], corner_radius=16); overview_frame.grid(row=0, column=0, padx=(10, 10), sticky="nsew")
        self.create_spending_overview(overview_frame, total_budget_expense, total_spending)

        breakdown_frame = ctk.CTkFrame(row1_frame, fg_color=THEME["frame_bg"], corner_radius=16); breakdown_frame.grid(row=0, column=1, padx=(10, 10), sticky="nsew")
        self.create_detailed_breakdown_tables(breakdown_frame, goals, actual_income_by_cat, actual_expense_by_cat)

        charts_container = ctk.CTkFrame(self.dashboard_content_frame, fg_color="transparent")
        charts_container.pack(fill="both", expand=True, padx=10, pady=10)
        charts_container.grid_columnconfigure(0, weight=1)
        charts_container.grid_columnconfigure(1, weight=1)

        bar_chart_frame = ctk.CTkFrame(charts_container, fg_color=THEME["frame_bg"], corner_radius=16)
        bar_chart_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.create_budget_vs_actual_barchart(bar_chart_frame, goals, actual_expense_by_cat)

        line_chart_frame = ctk.CTkFrame(charts_container, fg_color=THEME["frame_bg"], corner_radius=16)
        line_chart_frame.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        self.create_spending_trend_chart(line_chart_frame, transactions, total_budget_expense, selected_period[2], selected_period[3])

        # AI suggestion in dashboard
        suggestion, expense_by_cat = ai_analyze_period(selected_period[0])
        if suggestion:
            ai_frame = ctk.CTkFrame(self.dashboard_content_frame, fg_color=THEME["frame_bg"], corner_radius=16)
            ai_frame.pack(fill="x", pady=10)
            ctk.CTkLabel(ai_frame, text="Gợi Ý Từ AI", font=FONT_HEADING_2, text_color=THEME["text_primary"]).pack(pady=10)
            ctk.CTkLabel(ai_frame, text=suggestion, font=FONT_BODY_NORMAL, text_color=THEME["text_secondary"]).pack(pady=5)

            # Biểu đồ pie cho danh mục chi
            if expense_by_cat:
                fig, ax = plt.subplots(figsize=(6, 4)); fig.patch.set_facecolor(THEME["frame_bg"]); ax.set_facecolor(THEME["frame_bg"])
                ax.pie(expense_by_cat.values(), labels=expense_by_cat.keys(), autopct='%1.1f%%', colors=[THEME["accent_gradient"][0], THEME["accent_gradient"][1], THEME["error"], THEME["success"]])
                ax.set_title("Phân Bổ Chi Tiêu", color=THEME["text_primary"])
                canvas = FigureCanvasTkAgg(fig, master=ai_frame); canvas.draw()
                canvas.get_tk_widget().pack(fill='both', expand=True, padx=10, pady=10)

class ImportFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=THEME["background"])
        self.controller = controller
        ctk.CTkLabel(self, text="Import Dữ Liệu Từ File", font=FONT_HEADING_1).pack(pady=20)
        self.file_entry = ctk.CTkEntry(self, placeholder_text="Đường dẫn file CSV/Excel", width=400)
        self.file_entry.pack(pady=10)
        import_button = ctk.CTkButton(self, text="Import", command=self.do_import, fg_color=THEME["accent_gradient"])
        import_button.pack(pady=10)

    def do_import(self):
        file_path = self.file_entry.get()
        if not self.controller.active_period:
            messagebox.showerror("Lỗi", "Không có kỳ hoạt động.")
            return
        try:
            num_imported = import_data_from_file(file_path, self.controller.active_period[0])
            messagebox.showinfo("Thành công", f"Đã import {num_imported} giao dịch.")
            # Refresh các frame khác nếu cần
            self.controller.frames[DashboardFrame].refresh_data()
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))

class APISyncFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=THEME["background"])
        self.controller = controller
        ctk.CTkLabel(self, text="Đồng Bộ Dữ Liệu Từ API Ngân Hàng", font=FONT_HEADING_1).pack(pady=20)
        sync_button = ctk.CTkButton(self, text="Đồng Bộ Ngay", command=self.sync_api, fg_color=THEME["accent_gradient"])
        sync_button.pack(pady=10)
        self.status_label = ctk.CTkLabel(self, text="", font=FONT_BODY_NORMAL)
        self.status_label.pack(pady=10)

    def sync_api(self):
        if not self.controller.active_period:
            messagebox.showerror("Lỗi", "Không có kỳ hoạt động.")
            return
        try:
            num_synced = sync_transactions_from_api(self.controller.active_period[0])
            self.status_label.configure(text=f"Đã đồng bộ {num_synced} giao dịch.", text_color=THEME["success"])
            self.controller.frames[DashboardFrame].refresh_data()
        except Exception as e:
            self.status_label.configure(text=str(e), text_color=THEME["error"])

class AIFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=THEME["background"])
        self.controller = controller
        self.all_periods = []

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(padx=20, pady=20, fill="x")
        ctk.CTkLabel(header, text="Phân Tích & Gợi Ý AI", font=FONT_HEADING_1,
                     text_color=THEME["text_primary"]).pack(side="left")
        ctk.CTkLabel(header, text="Chọn Kỳ:", font=FONT_BODY_BOLD,
                     text_color=THEME["text_primary"]).pack(side="right", padx=(0,10))
        self.period_cb = ctk.CTkComboBox(header, values=[], width=300,
                                         command=self.refresh)
        self.period_cb.pack(side="right")

        # Nút phân tích
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=10)
        self.analyse_btn = ctk.CTkButton(btn_frame, text="Phân Tích Ngay",
                                         command=self.analyse_now,
                                         fg_color=THEME["accent_gradient"],
                                         hover_color=THEME["accent_gradient_hover"])
        self.analyse_btn.pack()

        # Khu vực hiển thị kết quả
        self.result_frame = ctk.CTkFrame(self, fg_color=THEME["frame_bg"], corner_radius=16)
        self.result_frame.pack(fill="both", expand=True, padx=20, pady=10)

        self.populate_periods()

    def populate_periods(self):
        self.all_periods = get_all_periods()
        names = [p[1] for p in self.all_periods] if self.all_periods else ["Không có kỳ"]
        self.period_cb.configure(values=names)
        if self.controller.active_period:
            self.period_cb.set(self.controller.active_period[1])
        elif names:
            self.period_cb.set(names[0])

    def refresh(self, _=None):
        self.clear_result()
        self.analyse_now()  # tự động phân tích khi đổi kỳ

    def clear_result(self):
        for w in self.result_frame.winfo_children():
            w.destroy()

    def analyse_now(self):
        self.clear_result()
        sel_name = self.period_cb.get()
        if not sel_name or sel_name == "Không có kỳ":
            ctk.CTkLabel(self.result_frame,
                         text="Vui lòng tạo kỳ tài chính trước.",
                         text_color=THEME["error"], font=FONT_BODY_NORMAL).pack(pady=20)
            return

        period = next(p for p in self.all_periods if p[1] == sel_name)
        suggestion, expense_by_cat = ai_analyze_period(period[0])

        # ---- Gợi ý (text) ----
        ctk.CTkLabel(self.result_frame,
                     text="Gợi Ý Từ AI",
                     font=FONT_HEADING_2,
                     text_color=THEME["text_primary"]).pack(pady=(15,5))
        txt = ctk.CTkLabel(self.result_frame,
                           text=suggestion,
                           font=FONT_BODY_NORMAL,
                           text_color=THEME["text_secondary"],
                           wraplength=800,
                           justify="left")
        txt.pack(pady=(0,15), padx=20, anchor="w")

        # ---- Biểu đồ pie (nếu có chi tiêu) ----
        if expense_by_cat:
            fig, ax = plt.subplots(figsize=(6, 4))
            fig.patch.set_facecolor(THEME["frame_bg"])
            ax.set_facecolor(THEME["frame_bg"])

            colors = [THEME["accent_gradient"][0],
                      THEME["accent_gradient"][1],
                      THEME["error"],
                      THEME["success"],
                      "#FFD700", "#FF6347", "#40E0D0", "#9ACD32"]
            wedges, texts, autotexts = ax.pie(
                expense_by_cat.values(),
                labels=expense_by_cat.keys(),
                autopct='%1.1f%%',
                colors=colors[:len(expense_by_cat)]
            )
            for t in texts + autotexts:
                t.set_color(THEME["text_primary"])
            ax.set_title("Phân Bổ Chi Tiêu", color=THEME["text_primary"], fontsize=14)

            canvas = FigureCanvasTkAgg(fig, master=self.result_frame)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True, padx=20, pady=10)
        else:
            ctk.CTkLabel(self.result_frame,
                         text="Không có chi tiêu để hiển thị biểu đồ.",
                         text_color=THEME["text_secondary"]).pack(pady=10)

def schedule_reminders(app):
    def check_and_remind():
        if not app.active_period:
            return
        goals = get_goals_for_period(app.active_period[0])
        savings_goal = goals.get('Tiết kiệm', 0)
        actual_savings = sum(s[3] for s in read_savings_from_db(app.active_period[0]))
        if actual_savings < savings_goal * 0.5:
            messagebox.showinfo("Nhắc Nhở", "Bạn chưa đạt 50% mục tiêu tiết kiệm. Hãy ghi thêm!")

    schedule.every().day.at("18:00").do(check_and_remind)  # Lập lịch hàng ngày lúc 18:00
    while True:
        schedule.run_pending()
        time.sleep(60)  # Kiểm tra mỗi phút

# --- LỚP ỨNG DỤNG CHÍNH ---
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.title("Bảng Điều Khiển Quản Lý Tài Chính"); self.geometry("1600x950")
        self.configure(fg_color=THEME["background"])
        self.grid_columnconfigure(1, weight=1); self.grid_rowconfigure(0, weight=1)
        self.active_period = None; self.update_active_period()

        self.nav_buttons = {}
        self.create_navigation_menu()

        self.container = ctk.CTkFrame(self, fg_color=THEME["background"]); self.container.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
        self.container.grid_rowconfigure(0, weight=1); self.container.grid_columnconfigure(0, weight=1)
        self.frames = {}
        for F in (DashboardFrame, PeriodManagementFrame, GoalsFrame, LogSavingsFrame, IncomeEntryFrame, ExpenseEntryFrame, ReportFrame, ImportFrame, APISyncFrame, AIFrame):
            frame = F(self.container, self); self.frames[F] = frame; frame.grid(row=0, column=0, sticky="nsew")

        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # Khởi động với Dashboard được chọn
        self.select_frame(self.nav_buttons["Dashboard"], DashboardFrame)

        threading.Thread(target=schedule_reminders, args=(self,), daemon=True).start()
        
    def on_closing(self):
        self.destroy()

    def update_active_period(self): self.active_period = get_active_period()

    def create_navigation_menu(self):
        self.navigation_frame = ctk.CTkFrame(self, width=250, corner_radius=0, fg_color=THEME["frame_bg"]); self.navigation_frame.grid(row=0, column=0, sticky="nsew")
        self.navigation_frame.grid_rowconfigure(8, weight=1)

        logo_label = ctk.CTkLabel(self.navigation_frame, text="🚀 F-CONTROL", font=FONT_TITLE, text_color=THEME["text_primary"])
        logo_label.grid(row=0, column=0, padx=20, pady=30)

        nav_items = {
            "Dashboard": ("📊", DashboardFrame), "Quản Lý Kỳ": ("🗓️", PeriodManagementFrame),
            "Thiết Lập Ngân Sách": ("🎯", GoalsFrame), "Ghi Tiết Kiệm": ("💰", LogSavingsFrame),
            "Nhập Thu Nhập": ("📈", IncomeEntryFrame), "Nhập Chi Tiêu": ("📉", ExpenseEntryFrame),
            "Báo Cáo Chi Tiết": ("📄", ReportFrame),
            "Import Dữ Liệu": ("📥", ImportFrame),  # Thêm mới
            "Đồng Bộ API": ("🔄", APISyncFrame),     # Thêm mới
            "AI Gợi Ý": ("🤖", AIFrame)  # Thêm menu mới cho AI
        }

        for i, (name, (icon, frame_class)) in enumerate(nav_items.items()):
            button = ctk.CTkButton(self.navigation_frame, text=f"{icon}  {name}", font=FONT_BODY_BOLD, fg_color="transparent",
                                   hover_color=THEME["background"], anchor="w", border_spacing=15, corner_radius=8,
                                   text_color=THEME["text_secondary"])
            button.configure(command=lambda b=button, f=frame_class: self.select_frame(b, f))
            button.grid(row=i+1, column=0, padx=20, pady=5, sticky="ew")
            self.nav_buttons[name] = button

    def select_frame(self, selected_button, frame_to_show):
        for btn in self.nav_buttons.values():
            btn.configure(fg_color="transparent", text_color=THEME["text_secondary"])

        selected_button.configure(fg_color=THEME["background"], text_color=THEME["text_primary"])

        self.show_frame(frame_to_show)

    def show_frame(self, cont):
        frame = self.frames[cont]
        if cont in (ReportFrame, DashboardFrame):
            frame.populate_period_combobox(); frame.refresh_data()
        elif hasattr(frame, 'refresh_data'): frame.refresh_data()
        if hasattr(frame, 'refresh_period_info'): frame.refresh_period_info()
        frame.tkraise()

# --- CHẠY ỨNG DỤNG ---
if __name__ == "__main__":
    initialize_database()
    login = LoginWindow()
    login.mainloop()