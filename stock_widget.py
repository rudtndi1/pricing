
import tkinter as tk
from tkinter import messagebox
import requests
import threading
import json
import os
from datetime import datetime

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(APP_DIR, "my_stocks.json")

DEFAULT_STOCKS = [
    {"code": "900340", "name": "윙입푸드"},
    {"code": "044060", "name": "조광ILI"},
    {"code": "005930", "name": "삼성전자"},
]

REFRESH_SECONDS = 10
BG = "#20242b"
CARD = "#303640"
FG = "#ffffff"
MUTED = "#b8c1ce"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})

def load_stocks():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return DEFAULT_STOCKS.copy()

def save_stocks():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(stocks, f, ensure_ascii=False, indent=2)
    except OSError as e:
        messagebox.showerror("저장 오류", str(e))

stocks = load_stocks()
rows = {}
busy = False
refresh_job = None

root = tk.Tk()
root.title("국내 주식 미니 시세판")
root.geometry("350x480")
root.minsize(320, 330)
root.configure(bg=BG)
root.attributes("-topmost", True)

# 창 투명도: 30% ~ 100%
def set_opacity(value):
    try:
        root.attributes("-alpha", float(value) / 100)
        opacity_value.config(text=f"{int(float(value))}%")
    except tk.TclError:
        pass

header = tk.Frame(root, bg=BG)
header.pack(fill="x", padx=10, pady=(10, 4))

tk.Label(
    header, text="국내 주식", bg=BG, fg=FG,
    font=("맑은 고딕", 13, "bold")
).pack(side="left")

status = tk.Label(
    header, text="준비", bg=BG, fg=MUTED,
    font=("맑은 고딕", 8)
)
status.pack(side="right")

# 투명도 조절
opacity_frame = tk.Frame(root, bg=BG)
opacity_frame.pack(fill="x", padx=10, pady=3)

tk.Label(
    opacity_frame, text="투명도", bg=BG, fg=FG,
    font=("맑은 고딕", 9)
).pack(side="left")

opacity_value = tk.Label(
    opacity_frame, text="100%", bg=BG, fg=MUTED,
    font=("맑은 고딕", 9)
)
opacity_value.pack(side="right")

opacity = tk.Scale(
    opacity_frame, from_=30, to=100,
    orient="horizontal", command=set_opacity,
    showvalue=False, bg=BG, fg=FG,
    troughcolor=CARD, highlightthickness=0,
    length=180, borderwidth=0
)
opacity.set(100)
opacity.pack(side="right", padx=5)

# 항상 위 설정
topmost_var = tk.BooleanVar(value=True)

def toggle_topmost():
    root.attributes("-topmost", topmost_var.get())

tk.Checkbutton(
    root, text="항상 위에 표시", variable=topmost_var,
    command=toggle_topmost, bg=BG, fg=FG,
    selectcolor=CARD, activebackground=BG,
    activeforeground=FG
).pack(anchor="w", padx=10, pady=2)

# 종목 목록
list_frame = tk.Frame(root, bg=BG)
list_frame.pack(fill="both", expand=True, padx=10, pady=5)

canvas = tk.Canvas(list_frame, bg=BG, highlightthickness=0)
scrollbar = tk.Scrollbar(
    list_frame, orient="vertical", command=canvas.yview
)
inner = tk.Frame(canvas, bg=BG)

inner.bind(
    "<Configure>",
    lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
)

canvas_window = canvas.create_window(
    (0, 0), window=inner, anchor="nw"
)
canvas.configure(yscrollcommand=scrollbar.set)

canvas.pack(side="left", fill="both", expand=True)
scrollbar.pack(side="right", fill="y")

def resize_inner(event):
    canvas.itemconfigure(canvas_window, width=event.width)

canvas.bind("<Configure>", resize_inner)

def render_stocks():
    global rows
    for child in inner.winfo_children():
        child.destroy()
    rows = {}

    for stock in stocks:
        code = stock["code"]
        name = stock["name"]

        card = tk.Frame(inner, bg=CARD, padx=8, pady=6)
        card.pack(fill="x", pady=3)

        left = tk.Frame(card, bg=CARD)
        left.pack(side="left", fill="x", expand=True)

        tk.Label(
            left, text=name, bg=CARD, fg=FG,
            font=("맑은 고딕", 10, "bold")
        ).pack(anchor="w")

        tk.Label(
            left, text=code, bg=CARD, fg=MUTED,
            font=("맑은 고딕", 8)
        ).pack(anchor="w")

        right = tk.Frame(card, bg=CARD)
        right.pack(side="right")

        price = tk.Label(
            right, text="조회 대기", bg=CARD, fg=FG,
            font=("맑은 고딕", 10, "bold")
        )
        price.pack(anchor="e")

        change = tk.Label(
            right, text="--", bg=CARD, fg=MUTED,
            font=("맑은 고딕", 8)
        )
        change.pack(anchor="e")

        rows[code] = (price, change)

# 네이버 공개 시세 응답에서 가격 정보 읽기
def parse_number(value):
    if value is None:
        return None
    try:
        return float(
            str(value).replace(",", "").replace("%", "").strip()
        )
    except (ValueError, TypeError):
        return None

def fetch_quote(code):
    url = (
        "https://polling.finance.naver.com"
        f"/api/realtime/domestic/stock/{code}"
    )
    response = session.get(url, timeout=8)
    response.raise_for_status()
    payload = response.json()

    data = payload.get("datas", [])
    if isinstance(data, dict):
        item = data
    elif isinstance(data, list) and data:
        item = data[0]
    else:
        item = payload if "closePrice" in payload else None

    if not isinstance(item, dict):
        raise ValueError("시세 데이터 없음")

    price = parse_number(
        item.get("closePrice", item.get("nv"))
    )
    change = parse_number(
        item.get(
            "compareToPreviousClosePrice",
            item.get("cv")
        )
    )
    rate = parse_number(
        item.get("fluctuationsRatio", item.get("cr"))
    )

    if price is None:
        raise ValueError("가격 필드 없음")

    if change is None:
        change = 0

    if rate is None:
        rate = 0

    return price, change, rate

def refresh():
    global busy, refresh_job

    if busy:
        return

    busy = True
    status.config(text="조회 중...")

    # 현재 목록을 복사해 백그라운드에서 조회
    requested_stocks = [dict(s) for s in stocks]

    def worker():
        results = {}

        for stock in requested_stocks:
            code = stock["code"]
            try:
                results[code] = (*fetch_quote(code), None)
            except Exception as e:
                results[code] = (None, None, None, str(e))

        def update_ui():
            global busy
            busy = False

            for stock in stocks:
                code = stock["code"]
                if code not in rows:
                    continue

                price_label, change_label = rows[code]
                result = results.get(
                    code, (None, None, None, "조회 실패")
                )
                price, change, rate, error = result

                if error or price is None:
                    price_label.config(text="조회 실패")
                    change_label.config(
                        text="시세 응답 확인 필요", fg=MUTED
                    )
                    continue

                price_label.config(text=f"{price:,.0f}원")

                sign = "+" if change > 0 else ""
                change_label.config(
                    text=f"{sign}{change:,.0f}원 ({sign}{rate:.2f}%)",
                    fg=(
                        "#ff6262" if change > 0
                        else "#5b9cff" if change < 0
                        else MUTED
                    )
                )

            status.config(
                text="갱신 " + datetime.now().strftime("%H:%M:%S")
            )

        root.after(0, update_ui)

    threading.Thread(target=worker, daemon=True).start()
    refresh_job = root.after(REFRESH_SECONDS * 1000, refresh)

def add_stock():
    code = code_entry.get().strip()
    name = name_entry.get().strip()

    if not code.isdigit() or len(code) != 6:
        messagebox.showwarning(
            "종목코드 확인",
            "종목코드 6자리를 입력하세요.\n예: 005930"
        )
        return

    if any(s["code"] == code for s in stocks):
        messagebox.showinfo("안내", "이미 추가된 종목입니다.")
        return

    if not name:
        name = code

    stocks.append({"code": code, "name": name})
    save_stocks()
    render_stocks()

    code_entry.delete(0, "end")
    name_entry.delete(0, "end")
    refresh()

def remove_stock():
    code = code_entry.get().strip()

    if not code:
        messagebox.showinfo(
            "종목 삭제",
            "삭제할 종목코드를 위 입력칸에 입력하세요."
        )
        return

    found = next((s for s in stocks if s["code"] == code), None)
    if not found:
        messagebox.showinfo("안내", "목록에 없는 종목코드입니다.")
        return

    if messagebox.askyesno(
        "종목 삭제", f"{found['name']}을(를) 삭제할까요?"
    ):
        stocks.remove(found)
        save_stocks()
        render_stocks()

# 종목 추가 / 삭제 입력칸
editor = tk.LabelFrame(
    root, text="관심종목 관리",
    bg=BG, fg=FG, padx=8, pady=5
)
editor.pack(fill="x", padx=10, pady=5)

tk.Label(editor, text="종목코드", bg=BG, fg=FG).grid(
    row=0, column=0, sticky="w"
)
code_entry = tk.Entry(editor, width=12)
code_entry.grid(row=0, column=1, padx=4, pady=2, sticky="w")

tk.Label(editor, text="종목명", bg=BG, fg=FG).grid(
    row=1, column=0, sticky="w"
)
name_entry = tk.Entry(editor, width=16)
name_entry.grid(row=1, column=1, padx=4, pady=2, sticky="w")

buttons = tk.Frame(editor, bg=BG)
buttons.grid(row=0, column=2, rowspan=2, padx=3)

tk.Button(
    buttons, text="추가", command=add_stock,
    bg="#3b6654", fg=FG, relief="flat", width=6
).pack(pady=2)

tk.Button(
    buttons, text="코드로 삭제", command=remove_stock,
    bg="#704343", fg=FG, relief="flat", width=8
).pack(pady=2)

# 하단 버튼
footer = tk.Frame(root, bg=BG)
footer.pack(fill="x", padx=10, pady=(2, 9))

tk.Button(
    footer, text="지금 새로고침", command=refresh,
    bg="#414957", fg=FG, relief="flat"
).pack(side="left")

tk.Label(
    footer, text="자동 갱신 10초",
    bg=BG, fg=MUTED, font=("맑은 고딕", 8)
).pack(side="right")

render_stocks()
refresh()
root.mainloop()
