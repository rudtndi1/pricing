"""
가격·묶음 판매 코파일럿 (Streamlit)

입력: 상품명 / 매입가 / 판매가 를 엑셀에서 복사해 그대로 붙여넣기
출력: 네이버 최저가·판매처·배송비·링크, 가격 적정성 판단(인상/유지/인하),
      상품별 묶음(세트) 판매 추천 수량과 묶음 판매가

실행: py -3 -m streamlit run price_copilot.py
"""
import hashlib
import html
import io
import json
import math
import os
import re
import time
import urllib.parse
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

import naver_shopping as ns

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "assets", "logo.webp")

st.set_page_config(
    page_title="유진홈센터 가격 진단",
    page_icon=LOGO_PATH if os.path.exists(LOGO_PATH) else "🏷️",
    layout="wide",
)

BUNDLE_SIZES = [2, 3, 5, 10, 20]
BUNDLE_DISCOUNT = {2: 0.02, 3: 0.04, 5: 0.07, 10: 0.11, 20: 0.15}
MAX_BUNDLE_ORDER = 500_000  # 묶음 객단가 상한(원)

EXAMPLE = """상품명\t매입가\t판매가
조선 아크용접봉CR-13 3.2Ø 20kg/BOX\t70,000\t87,400
조선 아크용접봉CR-13 2.6Ø 20kg/BOX\t72,000\t91,200
에이스하드웨어 _더 밝은 LED십자등_60W(주광색)\t9,200\t14,900
에이스하드웨어 _더 밝은 LED일자등_30W(주광색)\t4,350\t7,900"""


# 표 높이 상한 — 화면 안에서 가로 스크롤바가 보이도록 짧게 유지한다
TABLE_HEIGHT = 460
# 여러 상품을 연속 조회할 때 네이버가 막지 않도록 넣는 짧은 휴식(초)
BULK_PAUSE = 0.5

# 우리 판매가 / 찾은 최저가 강조 색 — 표에서 한눈에 보이도록
OURS_CELL = "background-color: #DCEBFF; color: #1C4E9C; font-weight: 700;"
LOWEST_CELL = "background-color: #FFF0D4; color: #C92A2A; font-weight: 700;"
CHEAPEST_ROW = "background-color: #FFF6E0; font-weight: 600;"


def _highlight_prices(df: pd.DataFrame):
    """우리 판매가·찾은 최저가 열에 배경색을 입힌 표를 돌려준다."""
    styler = df.style
    cols = (("판매가", OURS_CELL), ("최저가(상품)", LOWEST_CELL))
    for col, css in cols:
        if col in df.columns:
            styler = styler.apply(
                lambda s, c=css: [c if pd.notna(v) else "" for v in s], subset=[col])
    return styler


# ══════════════════════════════════════════════════════════
# 1. 붙여넣기 파싱
# ══════════════════════════════════════════════════════════
def _to_number(cell: str):
    s = str(cell).strip().replace("원", "").replace("₩", "").replace(" ", "")
    s = s.replace(",", "")
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        return float(s)
    return None


def _split_line(line: str) -> list[str]:
    if "\t" in line:
        return [c.strip() for c in line.split("\t")]
    if ";" in line:
        return [c.strip() for c in line.split(";")]
    if "|" in line:
        return [c.strip() for c in line.split("|")]
    if re.search(r"\s{2,}", line):
        return [c.strip() for c in re.split(r"\s{2,}", line)]
    if "," in line:
        parts = [c.strip() for c in line.split(",")]
        merged, i = [], 0
        while i < len(parts):
            cell = parts[i]
            # "4,200" 처럼 천 단위 콤마가 분리된 경우 다시 붙임
            while (i + 1 < len(parts) and re.fullmatch(r"\d{1,3}", cell)
                   and re.fullmatch(r"\d{3}", parts[i + 1])):
                i += 1
                cell = f"{cell},{parts[i]}"
            merged.append(cell)
            i += 1
        if len(merged) >= 3:
            return merged
    return [line.strip()]


def parse_paste(text: str) -> pd.DataFrame:
    """상품명/매입가/판매가 붙여넣기 → DataFrame. 헤더·빈 줄·오류 행은 건너뜀."""
    rows = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        cells = [c for c in _split_line(line) if c != ""]
        if not cells:
            continue
        nums = [(i, _to_number(c)) for i, c in enumerate(cells)]
        nums = [(i, v) for i, v in nums if v is not None]
        name_cells = [c for i, c in enumerate(cells) if all(i != ni for ni, _ in nums)]
        name = " ".join(name_cells).strip()
        if not name or not nums:
            continue  # 헤더 행 또는 숫자 없는 행
        if len(nums) >= 2:
            cost, price = nums[0][1], nums[1][1]
        else:
            cost, price = None, nums[0][1]
        rows.append({"상품명": name, "매입가": cost, "판매가": price})
    return pd.DataFrame(rows, columns=["상품명", "매입가", "판매가"])


# ══════════════════════════════════════════════════════════
# 2. 가격 진단
# ══════════════════════════════════════════════════════════
def _round100(x: float) -> int:
    return int(round(x / 100.0) * 100)


def _ceil100(x: float) -> int:
    return int(math.ceil(x / 100.0) * 100)


def diagnose(cost, price: float, cfg: dict, market: dict) -> dict:
    fee_rate = cfg["fee_rate"]
    ship = cfg["ship_cost"]
    pack = cfg["packing"]
    cust_ship = cfg["cust_ship"]
    min_m = cfg["min_margin"]
    target_m = cfg["target_margin"]
    has_cost = cost is not None
    basis = "배송 포함" if cfg.get("include_shipping", True) else "상품가"

    profit = price * (1 - fee_rate) + cust_ship - cost - ship - pack if has_cost else None
    margin = (profit / price) if (has_cost and price > 0) else None
    denom = 1 - fee_rate - min_m
    floor = ((cost + ship + pack - cust_ship) / denom) if (has_cost and denom > 0) else None

    out = {
        "이익(원)": int(round(profit)) if has_cost else None,
        "마진율(%)": round(margin * 100, 1) if has_cost else None,
        "마진하한가": int(_ceil100(floor)) if floor and floor > 0 else None,
        "시장최저(배송포함)": None,
        "시장중앙(배송포함)": None,
        "경쟁사수": 0,
        "판매처": "",
        "브랜드": "",
        "경쟁배송비": "",
        "가격지수": None,
        "판정": "",
        "권장가": None,
        "근거": "",
        "이미지": "",
        "링크": "",
        "최저가(상품)": None,
        "최저가배송비": None,
        "매칭": "",
        "기준": basis,
        "경쟁상품": "",
    }

    if market.get("ok"):
        low, mid = market["low_eff"], market["median_eff"]
        out["시장최저(배송포함)"] = low
        out["시장중앙(배송포함)"] = mid
        out["경쟁사수"] = market["match_count"]
        cheap = market["cheapest"]
        out["판매처"] = cheap["mall"] or "판매처 미표기"
        out["브랜드"] = market.get("brand") or "-"
        out["경쟁배송비"] = "무료" if (cheap["shipping"] or 0) == 0 else f"{cheap['shipping']:,}원"
        out["이미지"] = cheap.get("image") or ""
        out["링크"] = cheap.get("link") or cheap.get("search_link") or ""
        out["최저가(상품)"] = cheap["price"]
        out["최저가배송비"] = cheap["shipping"]
        out["경쟁상품"] = cheap["title"]
        out["매칭"] = market.get("stage") or ""
        index = price / low if low else None
        out["가격지수"] = round(index, 3) if index else None

        upper = low * 1.03
        rec = min(max(price, floor or 0), upper)
        if index < 0.95:                      # 우리가 시장보다 싸다 → 올릴 여지
            rec = max(rec, min(mid, upper))
        elif index > 1.10:                    # 우리가 시장보다 비싸다 → 시장가로
            rec = min(rec, max(low, floor or 0))
        rec = max(_round100(rec), int(_ceil100(floor)) if floor else 0)
        out["권장가"] = rec

        gap = (price / low - 1) * 100
        if not has_cost:
            if index > 1.10:
                out["판정"] = "🟠 인하 검토"
            elif index < 0.95:
                out["판정"] = "🔵 인상 여력"
            else:
                out["판정"] = "🟢 적정"
        elif profit <= 0:
            out["판정"] = "🔴 손실"
        elif margin < min_m:
            out["판정"] = "🔴 마진 미달"
        elif rec >= price * 1.03:
            out["판정"] = "🔵 인상 여력"
        elif rec <= price * 0.97:
            out["판정"] = "🟠 인하 검토"
        else:
            out["판정"] = "🟢 적정"

        bits = [f"시장 최저 {low:,}원({basis}) 대비 {gap:+.1f}%"]
        if not has_cost:
            bits.append("매입가 미입력 — 마진 판단 제외")
        else:
            if floor and floor > upper:
                bits.append("마진을 지키려면 시장 최저가보다 비싸야 함 → 원가 인하/묶음 판매 필요")
            if margin < target_m:
                bits.append(f"마진율 {margin*100:.1f}%로 목표 {target_m*100:.0f}% 미달")
        out["근거"] = " / ".join(bits)
    else:
        # 시장 조회 실패 → 마진 기준으로만 판단
        rec = int(max(_ceil100(floor), price)) if floor else int(price)
        out["권장가"] = rec
        if not has_cost:
            out["판정"] = "🟡 매입가 입력 필요"
        elif profit <= 0:
            out["판정"] = "🔴 손실"
        elif margin < min_m:
            out["판정"] = "🔴 마진 미달"
        else:
            out["판정"] = "🟢 유지(마진 기준)"
        out["근거"] = (market.get("error") or "네이버 조회 결과 없음") + \
                      (" / 매입가 미입력" if not has_cost else "")
        out["링크"] = ""
    return out


# ══════════════════════════════════════════════════════════
# 3. 묶음 판매 전략
# ══════════════════════════════════════════════════════════
def bundle_plan(cost, price: float, cfg: dict, market: dict) -> dict:
    fee_rate = cfg["fee_rate"]
    ship = cfg["ship_cost"]
    pack = cfg["packing"]
    cust_ship = cfg["cust_ship"]
    min_m = cfg["min_margin"]
    target_m = cfg["target_margin"]

    if cost is None:
        return {
            "적합도": "🟡 매입가 필요", "배송비부담(%)": round(ship / price * 100, 1) if price else 0,
            "추천개수": None, "추천 묶음가": None, "추천 묶음 마진율(%)": None,
            "추천 근거": "매입가를 입력해야 묶음 수익성을 계산할 수 있습니다.",
            "후보": [], "경쟁묶음": market.get("bundle_sizes", {}) if market.get("ok") else {},
        }

    unit_profit = price * (1 - fee_rate) + cust_ship - cost - ship - pack
    ship_burden = ship / price if price > 0 else 1.0
    market_sizes = market.get("bundle_sizes", {}) if market.get("ok") else {}

    candidates = []
    for n in BUNDLE_SIZES:
        if n * price > MAX_BUNDLE_ORDER:
            continue
        bprice = _round100(price * n * (1 - BUNDLE_DISCOUNT[n]))
        bprofit = bprice * (1 - fee_rate) + cust_ship - cost * n - ship - pack
        bmargin = bprofit / bprice if bprice else 0
        ship_ratio = ship / bprice if bprice else 1
        gain = ((bprofit / (unit_profit * n)) - 1) * 100 if unit_profit > 0 else None
        candidates.append({
            "개수": n,
            "묶음 판매가": bprice,
            "개당 실질가": int(round(bprice / n)),
            "묶음 이익": int(round(bprofit)),
            "묶음 마진율(%)": round(bmargin * 100, 1),
            "배송비 비중(%)": round(ship_ratio * 100, 1),
            "개별대비 이익증가(%)": None if gain is None else round(gain, 1),
            "경쟁사 존재": "O" if n in market_sizes else "",
        })

    eligible = [c for c in candidates
                if c["묶음 이익"] > 0 and c["묶음 마진율(%)"] >= min_m * 100]

    best = None
    if eligible:
        def score(c):
            m = min(1.0, max(0.0, (c["묶음 마진율(%)"] / 100 - min_m) /
                             max(target_m - min_m, 0.05)))
            s = 1 - min(1.0, c["배송비 비중(%)"] / 6.0)
            g = min(1.0, max(0.0, (c["개별대비 이익증가(%)"] or 0) / 100))
            k = 1.0 if c["경쟁사 존재"] else 0.0
            size_pref = 1 - min(1.0, (c["개수"] - 2) / 18) * 0.3
            return (0.40 * m + 0.25 * s + 0.20 * g + 0.10 * k + 0.05 * size_pref)

        best = max(eligible, key=lambda c: (score(c), -c["개수"]))

    if price <= 10_000 or ship_burden >= 0.15:
        fit = "✅ 묶음 추천"
    elif ship_burden >= 0.08:
        fit = "🟡 묶음 검토"
    else:
        fit = "⚪ 우선순위 낮음"
    if not eligible:
        fit = "⛔ 부적합"

    return {
        "적합도": fit,
        "배송비부담(%)": round(ship_burden * 100, 1),
        "추천개수": best["개수"] if best else None,
        "추천 묶음가": best["묶음 판매가"] if best else None,
        "추천 묶음 마진율(%)": best["묶음 마진율(%)"] if best else None,
        "추천 근거": (
            f"{best['개수']}개 묶음 · 개당 {best['개당 실질가']:,}원 · "
            f"배송비 비중 {best['배송비 비중(%)']:.1f}% · "
            + (f"개별판매 대비 이익 {best['개별대비 이익증가(%)']:+.1f}%"
               if best["개별대비 이익증가(%)"] is not None else "이익 비교 불가")
            + (" · 경쟁사 동일 구성 있음" if best["경쟁사 존재"] else "")
        ) if best else "마진 기준을 만족하는 묶음 구성이 없음 (묶음 할인폭 축소 또는 원가 인하 필요)",
        "후보": candidates,
        "경쟁묶음": market_sizes,
    }


# ══════════════════════════════════════════════════════════
# 4. 조회 캐시
# ══════════════════════════════════════════════════════════
@st.cache_resource
def get_session() -> requests.Session:
    return requests.Session()


def lookup(name: str, include_shipping: bool, my_price, _session) -> dict:
    """조회 결과 캐시 — 성공한 상품만 담아, 실패한 상품은 다시 누를 때 재조회한다."""
    cache = st.session_state.setdefault("market_cache", {})
    key = (name, include_shipping, my_price)
    if key in cache:
        return cache[key]
    result = ns.analyze(name, _session, include_shipping=include_shipping,
                        my_price=my_price)
    if result.get("ok"):
        cache[key] = result
    return result


# ══════════════════════════════════════════════════════════
# 4-1. 상품 검색 카드 / 관심 상품 / 가격 이력
# ══════════════════════════════════════════════════════════
FAV_PATH = os.path.join(BASE_DIR, "favorites.json")
HISTORY_PATH = os.path.join(BASE_DIR, "price_history.jsonl")

PLACEHOLDER_IMG = "data:image/svg+xml;utf8," + urllib.parse.quote(
    '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300">'
    '<rect width="100%" height="100%" fill="#f1f3f5"/>'
    '<text x="50%" y="50%" font-family="sans-serif" font-size="18" fill="#adb5bd"'
    ' text-anchor="middle" dominant-baseline="middle">NO IMAGE</text></svg>'
)

CARD_CSS = """
<style>
.pc-img {width:100%; aspect-ratio:1/1; object-fit:cover; border-radius:10px;
         border:1px solid #e9ecef; background:#f1f3f5; display:block;}
.pc-title {font-size:0.9rem; font-weight:600; line-height:1.35; height:3.7rem;
           overflow:hidden; margin:8px 0 4px; display:-webkit-box;
           -webkit-line-clamp:3; -webkit-box-orient:vertical;
           color:inherit; text-decoration:none;}
.pc-title:hover {text-decoration:underline;}
.pc-price {font-size:1.15rem; font-weight:700; color:#e03131; letter-spacing:-0.02em;}
.pc-meta {font-size:0.78rem; color:#868e96; margin-top:2px;}
.pc-ad {background:#fff3bf; color:#b07d00; border-radius:4px; padding:0 4px;
        font-size:0.7rem; margin-left:4px;}
</style>
"""


def _esc(v) -> str:
    return html.escape(str(v or ""), quote=True)


def _ship_label(o: dict) -> str:
    if o.get("shipping") is None:
        return "배송비 미표기" if not o.get("shipping_note") else o["shipping_note"]
    return "무료배송" if o["shipping"] == 0 else f"배송 {o['shipping']:,}원"


def _offer_key(o: dict) -> str:
    pid = str(o.get("product_id") or "")
    if pid:
        return pid
    raw = f"{o.get('title')}|{o.get('mall')}|{o.get('price')}"
    return "h" + hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


def load_favorites() -> dict:
    try:
        with open(FAV_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_favorites(favs: dict) -> None:
    try:
        with open(FAV_PATH, "w", encoding="utf-8") as f:
            json.dump(favs, f, ensure_ascii=False, indent=1)
    except OSError as e:
        st.warning(f"관심 상품을 저장하지 못했습니다: {e}")


def record_prices(offers: list[dict]) -> None:
    """검색 결과를 가격 이력에 스냅샷으로 남긴다(같은 상품ID 기준)."""
    ts = datetime.now().isoformat(timespec="seconds")
    rows = [
        {"ts": ts, "pid": _offer_key(o), "title": o["title"][:120],
         "price": o["price"], "mall": o.get("mall") or ""}
        for o in offers if not o.get("is_ad")
    ]
    if not rows:
        return
    try:
        with open(HISTORY_PATH, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    except OSError:
        return
    last_prices.clear()


@st.cache_data(ttl=120, show_spinner=False)
def last_prices() -> dict:
    """상품ID별 직전 스냅샷 {pid: (시각, 가격)}."""
    out = {}
    try:
        with open(HISTORY_PATH, encoding="utf-8") as f:
            for line in f.readlines()[-8000:]:
                try:
                    r = json.loads(line)
                    out[str(r["pid"])] = (r.get("ts", ""), int(r["price"]))
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        return {}
    return out


def _price_delta(o: dict, hist: dict) -> str:
    prev = hist.get(_offer_key(o))
    if not prev or prev[1] == o["price"]:
        return ""
    diff = o["price"] - prev[1]
    when = (prev[0] or "")[:10].replace("-", "/")
    arrow = "▲" if diff > 0 else "▼"
    return f"직전 {prev[1]:,}원 → {arrow}{abs(diff):,}원 ({when})"


def render_cards(offers: list[dict], key_prefix: str, cols_n: int = 4) -> None:
    """이미지 중심 카드 그리드. 이미지·제목 클릭 시 상품 페이지, 버튼은 항상 열리는 검색 링크."""
    if not offers:
        st.info("표시할 상품이 없습니다.")
        return
    if "favs" not in st.session_state:
        st.session_state["favs"] = load_favorites()
    favs = st.session_state["favs"]
    hist = last_prices()
    cols = st.columns(cols_n, gap="medium")

    for i, o in enumerate(offers):
        pid = _offer_key(o)
        search_link = o.get("search_link") or o.get("link") or "#"
        detail = o.get("catalog_link") or o.get("link") or search_link
        mall = o.get("mall") or (f"판매처 {o['sellers']}곳" if o.get("sellers") else "판매처 미표기")
        with cols[i % cols_n]:
            with st.container(border=True):
                st.markdown(
                    f'<a href="{_esc(search_link)}" target="_blank" rel="noopener noreferrer">'
                    f'<img class="pc-img" src="{_esc(o.get("image") or PLACEHOLDER_IMG)}"'
                    f' alt="{_esc(o["title"])[:60]}"></a>'
                    f'<a class="pc-title" href="{_esc(search_link)}" target="_blank"'
                    f' rel="noopener noreferrer">{_esc(o["title"])}</a>'
                    f'<div class="pc-price">{int(o["price"]):,}원</div>'
                    f'<div class="pc-meta">{_esc(mall)}'
                    f' · {_esc(_ship_label(o))}'
                    + (f' · <span class="pc-ad">광고</span>' if o.get("is_ad") else "")
                    + "</div>",
                    unsafe_allow_html=True,
                )
                extra = []
                if o.get("rating"):
                    extra.append(f"★{o['rating']} ({o.get('reviews') or 0:,})")
                if o.get("sellers"):
                    extra.append(f"판매처 {o['sellers']}곳")
                delta = _price_delta(o, hist)
                if delta:
                    extra.append(delta)
                if extra:
                    st.caption(" · ".join(extra))

                c1, c2 = st.columns([1, 1.25])
                with c1:
                    saved = pid in favs
                    if st.button("★ 저장" if saved else "☆ 저장", key=f"{key_prefix}_fav_{pid}_{i}",
                                 width="stretch"):
                        if saved:
                            favs.pop(pid, None)
                        else:
                            favs[pid] = {k: o.get(k) for k in (
                                "title", "price", "shipping", "shipping_note", "mall",
                                "link", "search_link", "image", "product_id", "sellers")}
                        save_favorites(favs)
                        st.rerun()
                with c2:
                    st.link_button("상품 페이지", detail)


# ══════════════════════════════════════════════════════════
# 5. 화면 — 한 화면 대시보드 (입력 + 진단 + 경쟁사 + 묶음)
# ══════════════════════════════════════════════════════════
logo_col, title_col = st.columns([1, 4], vertical_alignment="center")
if os.path.exists(LOGO_PATH):
    logo_col.image(LOGO_PATH, width=250)
title_col.title("가격 진단 대시보드")
title_col.caption("상품명·매입가·판매가를 엑셀에서 복사해 그대로 붙여넣으면 "
                  "시장 최저가 비교·판정·권장가까지 한 표로 나옵니다.")

# 판단 기준은 고정값을 사용한다 (화면에서 조정하지 않음)
target_margin = 0.25
min_margin = 0.15
fee_rate = 0.0
cust_ship = 0
# 우리 쪽 택배비 — 화면에서 입력한다. 기본 0원이면 이익 = 판매가 − 매입가.
# 예전처럼 3,000원을 무조건 빼면 3,900원짜리 상품이 손실로 보인다.
ship_cost = 0
packing = 0

CONFIG = {
    "target_margin": target_margin,
    "min_margin": min_margin,
    "fee_rate": fee_rate,
    "cust_ship": cust_ship,
    "ship_cost": ship_cost,
    "packing": packing,
}


B2B_TIERS = [10, 30, 50, 100]
B2B_DISCOUNT = {10: 0.03, 30: 0.07, 50: 0.10, 100: 0.15}


def b2b_plan(cost, price: float, cfg: dict, market: dict) -> dict:
    """B2B 유통가 전략 — 수수료 0%(직거래) 가정, 주문당 배송 1회."""
    min_m = cfg["min_margin"]
    target_m = cfg["target_margin"]
    ship = cfg["ship_cost"]
    pack = cfg["packing"]

    if cost is None:
        return {"적합도": "🟡 매입가 필요", "추천수량": None, "B2B 단가": None,
                "B2B 마진율(%)": None, "시장 대비(%)": None,
                "근거": "매입가를 입력해야 B2B 유통가를 계산할 수 있습니다.", "후보": []}

    market_unit = market["low_eff"] if market.get("ok") else None
    rows = []
    for n in B2B_TIERS:
        floor_unit = (cost * n + ship + pack) / (n * (1 - min_m)) if min_m < 1 else 0
        suggested = price * (1 - B2B_DISCOUNT[n])
        unit = max(_round100(suggested), _ceil100(floor_unit))
        total = unit * n
        profit = total - cost * n - ship - pack
        rows.append({
            "수량": n,
            "개당 단가": int(unit),
            "총액": int(total),
            "이익": int(round(profit)),
            "마진율(%)": round(profit / total * 100, 1) if total else 0.0,
            "시장 대비(%)": round((unit / market_unit - 1) * 100, 1) if market_unit else None,
        })

    ok_rows = [r for r in rows if r["마진율(%)"] >= min_m * 100]
    best = None
    if ok_rows:
        competitive = [r for r in ok_rows
                       if market_unit and r["개당 단가"] <= market_unit * 1.02]
        best = (competitive or ok_rows)[-1]

    if not ok_rows:
        fit = "⛔ 부적합"
    elif best and market_unit and best["개당 단가"] <= market_unit:
        fit = "✅ B2B 추천"
    elif best and best["마진율(%)"] >= target_m * 100:
        fit = "🟡 B2B 검토"
    else:
        fit = "⚪ 우선순위 낮음"

    if best:
        reason = (f"{best['수량']}개 기준 개당 {best['개당 단가']:,}원 · "
                  f"마진 {best['마진율(%)']:.1f}%")
        if best["시장 대비(%)"] is not None:
            reason += f" · 시장 최저 대비 {best['시장 대비(%)']:+.1f}%"
        reason += " (수수료 0%·직거래 가정)"
    else:
        reason = "최소 마진을 지키는 수량 구간이 없습니다. 원가 협상이나 소량 구간 조정이 필요합니다."

    return {
        "적합도": fit,
        "추천수량": best["수량"] if best else None,
        "B2B 단가": best["개당 단가"] if best else None,
        "B2B 마진율(%)": best["마진율(%)"] if best else None,
        "시장 대비(%)": best["시장 대비(%)"] if best else None,
        "근거": reason,
        "후보": rows,
    }


def run_bulk_diagnosis(table: pd.DataFrame, cfg: dict, fetch_market: bool) -> None:
    """붙여넣은 전체 행을 한 번에 진단해 세션에 저장한다."""
    names = table["상품명"].tolist()
    prices = table["판매가"].tolist()
    include_shipping = bool(cfg.get("include_shipping", True))
    if fetch_market:
        session = get_session()
        markets = []
        progress = st.progress(0.0, text="시장 최저가 조회 중...")
        for i, name in enumerate(names):
            if i:
                time.sleep(BULK_PAUSE)     # 연속 요청으로 네이버가 막지 않도록 쉬어간다
            # 자사 판매가를 넘겨 최저가가 터무니없이 싼 매물을 '의심'으로 표시한다
            markets.append(lookup(name, include_shipping, float(prices[i]), session))
            progress.progress((i + 1) / len(names), text=f"[{i+1}/{len(names)}] {name}")
        progress.empty()
    else:
        markets = [{"ok": False, "error": "시장가 조회를 건너뜀"} for _ in names]

    failed = [m for m in markets if not m.get("ok")]
    if failed:
        reason = (failed[0].get("error") or "원인 미상").split("(")[0].strip()[:80]
        st.session_state["market_fail"] = (len(failed), len(markets), reason)
    else:
        st.session_state.pop("market_fail", None)

    diag_rows, bundle_rows, b2b_rows = [], [], []
    for (_, row), market in zip(table.iterrows(), markets):
        cost = float(row["매입가"]) if pd.notna(row["매입가"]) else None
        price = float(row["판매가"])
        d = diagnose(cost, price, cfg, market)
        if not market.get("ok") and market.get("error"):
            d["근거"] = ((d["근거"] + " / ") if d["근거"] else "") + \
                        f"시장 조회 실패: {market['error'][:80]}"
        if market.get("suspicious"):
            d["판정"] = f"{d['판정']} ⚠️"
            d["근거"] = ((d["근거"] + " / ") if d["근거"] else "") + \
                        "의심: " + (market.get("suspect_reason") or "") + \
                        " — 이미지로 동일 상품인지 확인"
        d.update({"상품명": row["상품명"], "매입가": cost, "판매가": price})
        diag_rows.append(d)

        b = bundle_plan(cost, price, cfg, market)
        b.update({"상품명": row["상품명"], "판매가": price})
        bundle_rows.append(b)

        g = b2b_plan(cost, price, cfg, market)
        g.update({"상품명": row["상품명"], "판매가": price})
        b2b_rows.append(g)

    st.session_state["diag"] = diag_rows
    st.session_state["bundle"] = bundle_rows
    st.session_state["b2b"] = b2b_rows
    st.session_state["markets"] = markets
    st.session_state["analyzed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    st.session_state["ship_mode_used"] = ("배송비 포함" if include_shipping else "배송비 별도")


def render_market_detail(r: dict, m: dict | None) -> None:
    """선택한 행의 경쟁사 상세."""
    st.markdown(f"#### 🏷️ {r['상품명']}")
    c1, c2, c3, c4 = st.columns(4)
    basis = r.get("기준") or "배송 포함"
    c1.metric(f"시장 최저({basis})", f"{r['시장최저(배송포함)']:,}원" if r["시장최저(배송포함)"] else "-")
    c2.metric(f"시장 중앙({basis})", f"{r['시장중앙(배송포함)']:,}원" if r["시장중앙(배송포함)"] else "-")
    c3.metric("경쟁 상품", f"{r['경쟁사수']}건")
    c4.metric("우리 판매가", f"{int(r['판매가']):,}원")

    if r.get("이미지"):
        st.image(r["이미지"], width=150)
    st.markdown(f"최저가 판매처: **{r['판매처'] or '판매처 미표기'}** · 브랜드 {r.get('브랜드') or '-'} · 배송비 {r['경쟁배송비'] or '-'}")
    if r.get("링크"):
        st.link_button("최저가 상품 열기", r["링크"])
    if m and m.get("query_used"):
        stage = m.get("stage") or ""
        st.caption(f"조사 검색어: {m['query_used']} · 매칭 {stage} · 경쟁 상품 {m.get('match_count', 0)}건")

    if m and m.get("ok") and m.get("matches"):
        offers = pd.DataFrame([{
            "이미지": o.get("image") or "",
            "상품명": o["title"],
            "판매처": o["mall"] or "-",
            "가격": o["price"],
            "배송비": o["shipping"],
            "합계(배송포함)": o["price"] + (o["shipping"] or 0),
            "링크": o.get("link") or o.get("search_link") or "",
        } for o in m["matches"][:15]]).sort_values("합계(배송포함)").reset_index(drop=True)
        # 맨 윗줄이 그 상품의 찾은 최저가
        offers_style = offers.style.apply(
            lambda r: [CHEAPEST_ROW] * len(r) if r.name == 0 else [""] * len(r), axis=1)
        st.dataframe(
            offers_style, width="stretch", hide_index=True,
            height=min(35 * (len(offers) + 1), 520),
            column_config={
                "이미지": st.column_config.ImageColumn("이미지", width="small"),
                "가격": st.column_config.NumberColumn(format="%,d원"),
                "배송비": st.column_config.NumberColumn(
                    help="0원은 무료배송, 빈칸은 조건부·미표기", format="%,d원"),
                "합계(배송포함)": st.column_config.NumberColumn(format="%,d원"),
                "링크": st.column_config.LinkColumn(display_text="보기"),
            },
        )
    else:
        st.caption("경쟁 상품 목록을 가져오지 못했습니다. 상품명을 더 구체적으로 입력해 보세요.")
    st.caption(r["근거"])


tab_dash, tab_search, tab_fav = st.tabs(["📊 대시보드", "🔎 상품 검색", "⭐ 관심 상품"])

with tab_dash:
    with st.container(border=True):
        st.markdown("#### 📋 상품 목록")
        c_in, c_btn = st.columns([5.2, 1.4], gap="medium")
        with c_in:
            raw = st.text_area(
                "상품명 · 매입가 · 판매가",
                height=190,
                placeholder="상품명\t매입가\t판매가\n조선 아크용접봉CR-13 3.2Ø 20kg/BOX\t70,000\t87,400",
                key="raw_input",
                label_visibility="collapsed",
            )
        with c_btn:
            fetch_market = st.checkbox(
                "시장 최저가 조회", value=True,
                help="네이버 쇼핑에서 경쟁 가격을 가져옵니다. 끄면 마진만으로 빠르게 판단합니다.")
            run = st.button("📊 진단 실행", type="primary", width="stretch")

            def _fill_example():
                st.session_state.raw_input = EXAMPLE

            st.button("예시 채우기", width="stretch", on_click=_fill_example)
            if "diag" in st.session_state:
                if st.button("결과 지우기", width="stretch"):
                    for k in ("diag", "bundle", "b2b", "markets", "analyzed_at"):
                        st.session_state.pop(k, None)
                    st.rerun()
        st.caption("엑셀에서 **상품명 / 매입가 / 판매가** 세 열을 복사해 붙여넣으세요. "
                   "헤더 행·빈 줄·`원`·`,` 는 자동으로 처리됩니다.")
        ship_mode = st.radio(
            "가격 비교 기준",
            ["배송비 포함", "배송비 별도"],
            horizontal=True,
            key="ship_mode",
            help="배송비 포함: 상품가+배송비로 최저가 비교 · 배송비 별도: 상품 가격만으로 비교",
        )
        include_shipping = ship_mode == "배송비 포함"
        own_ship = st.number_input(
            "우리 배송비(원)", min_value=0, max_value=100_000, value=int(ship_cost),
            step=500, key="own_ship",
            help="판매가에 포함된 우리 쪽 택배비. 이익 = 판매가 − 매입가 − 우리 배송비 "
                 "(− 판매 수수료). 무료배송이면 실제 택배 원가를 넣으세요. 0원이면 택배비 없이 계산합니다.")
        CONFIG["ship_cost"] = int(own_ship)

    if run:
        if not raw.strip():
            st.warning("상품 목록을 붙여넣으세요.")
        else:
            table = parse_paste(raw)
            if table.empty:
                st.warning("입력 형식을 인식하지 못했습니다. `상품명  매입가  판매가` 순서인지 확인하세요.")
            else:
                run_bulk_diagnosis(table, dict(CONFIG, include_shipping=include_shipping),
                                   fetch_market)

    if "diag" in st.session_state:
        rows = st.session_state["diag"]
        ok = sum(1 for r in rows if r["시장최저(배송포함)"])
        raises = sum(1 for r in rows if r["판정"].startswith("🔵"))
        cuts = sum(1 for r in rows if r["판정"].startswith(("🟠", "🔴")))
        keeps = sum(1 for r in rows if r["판정"].startswith("🟢"))

        st.markdown("### 📊 가격 진단 결과")
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("상품", f"{len(rows)}건")
        m2.metric("시장가 확보", f"{ok}건")
        m3.metric("인상 여력", f"{raises}건")
        m4.metric("조정 필요", f"{cuts}건")
        m5.metric("유지", f"{keeps}건")

        used = st.session_state.get("ship_mode_used", "배송비 포함")
        df = pd.DataFrame(rows)
        show = df[[
            "상품명", "이미지", "경쟁상품", "브랜드", "판매처", "매입가", "판매가", "이익(원)", "마진율(%)",
            "최저가(상품)", "최저가배송비", "시장최저(배송포함)", "시장중앙(배송포함)",
            "가격지수", "판정", "권장가", "링크",
        ]].copy()
        event = st.dataframe(
            _highlight_prices(show),
            width="stretch",
            hide_index=True,
            height=min(38 * (len(show) + 1) + 12, TABLE_HEIGHT),
            on_select="rerun",
            selection_mode="single-row",
            key="diag_table",
            column_config={
                "상품명": st.column_config.TextColumn("상품명(입력)", width="medium"),
                "이미지": st.column_config.ImageColumn("찾은 이미지", width="small"),
                "경쟁상품": st.column_config.TextColumn("찾은 상품명", width="large"),
                "매입가": st.column_config.NumberColumn("매입가", format="%,d원"),
                "판매가": st.column_config.NumberColumn("판매가", format="%,d원"),
                "이익(원)": st.column_config.NumberColumn(
                    "이익", format="%,d원",
                    help="판매가 − 매입가 − 우리 배송비(− 판매 수수료)"),
                "마진율(%)": st.column_config.NumberColumn("마진율", format="%.1f%%"),
                "최저가(상품)": st.column_config.NumberColumn(
                    "최저가(상품)", format="%,d원",
                    help="경쟁 상품 중 가장 싼 상품 가격 — 배송비는 별도"),
                "최저가배송비": st.column_config.NumberColumn(
                    "최저가 배송비", format="%,d원",
                    help="0원은 무료배송, 빈칸은 조건부·미표기"),
                "시장최저(배송포함)": st.column_config.NumberColumn(
                    f"시장 최저({used})", format="%,d원",
                    help="선택한 기준에서 가장 싼 매물의 가격"),
                "시장중앙(배송포함)": st.column_config.NumberColumn(
                    f"시장 중앙({used})", format="%,d원",
                    help="경쟁 상품 가격의 중앙값 — 최저가가 이상하게 싼 매물인지 판단용"),
                "가격지수": st.column_config.NumberColumn(
                    "가격지수", format="%.2f",
                    help="우리 판매가 ÷ 시장 최저가. 1.0보다 크면 우리가 비싸다."),
                "판정": st.column_config.TextColumn("판정", width="medium"),
                "권장가": st.column_config.NumberColumn("권장가", format="%,d원"),
                "브랜드": st.column_config.TextColumn(
                    "브랜드(제조사)", width="small",
                    help="찾은 상품들이 공통으로 앞에 붙인 제조사·브랜드 이름"),
                "판매처": st.column_config.TextColumn(
                    "판매처(업체명)", width="medium",
                    help="최저가 경쟁 상품을 파는 쇼핑몰·업체명 (예: 홈앤락, G마켓, iMarket)"),
                "링크": st.column_config.LinkColumn("최저가 링크", display_text="열기", width="small"),
            },
        )
        selected = []
        try:
            selected = list(event["selection"]["rows"])
        except (KeyError, TypeError, AttributeError):
            selected = []
        if selected and 0 <= selected[0] < len(rows):
            idx = selected[0]
            markets = st.session_state.get("markets") or []
            with st.container(border=True):
                render_market_detail(rows[idx], markets[idx] if idx < len(markets) else None)
        else:
            st.caption("표의 행을 클릭하면 그 상품의 경쟁사 상세가 아래에 나타납니다.")
        if used != ship_mode:
            st.warning(f"지금 결과는 「{used}」 기준입니다. 「{ship_mode}」로 다시 보려면 진단 실행을 누르세요.")
        st.caption(f"가격 기준: {used} · 우리 배송비 {CONFIG['ship_cost']:,}원 반영 · "
                   f"분석 {st.session_state.get('analyzed_at', '')} · "
                   f"🟦 우리 판매가 · 🟨 찾은 최저가(상품가)")
        if st.session_state.get("market_fail"):
            n_fail, n_all, why = st.session_state["market_fail"]
            st.warning(
                f"시장 최저가를 가져오지 못한 상품 {n_fail}/{n_all}건 — {why}. "
                "네이버가 연속 조회를 잠시 막을 때 생깁니다. 우측 상단 메뉴의 Rerun "
                "또는 「진단 실행」을 다시 누르면 이미 받은 상품은 캐시에서 바로 나오고 "
                "실패한 상품만 다시 조회합니다.")
        st.caption("⚠️ 최저가가 매칭 중앙값·자사 판매가의 40% 미만이면 붙는 표시입니다. "
                   "제외하지 않으니 찾은 이미지로 같은 상품인지 확인하세요.")

        buf = io.BytesIO()
        price_df = df[[
            "상품명", "경쟁상품", "브랜드", "매입가", "판매가", "이익(원)", "마진율(%)", "시장최저(배송포함)",
            "시장중앙(배송포함)", "가격지수", "판정", "권장가", "판매처", "경쟁배송비",
            "근거", "이미지", "링크",
        ]]
        bundle_df = pd.DataFrame(st.session_state["bundle"])[[
            "상품명", "판매가", "적합도", "배송비부담(%)", "추천개수", "추천 묶음가",
            "추천 묶음 마진율(%)", "추천 근거",
        ]]
        b2b_df = pd.DataFrame(st.session_state.get("b2b", []))
        b2b_sum = (b2b_df[["상품명", "적합도", "추천수량", "B2B 단가", "B2B 마진율(%)",
                           "시장 대비(%)", "근거"]] if not b2b_df.empty else pd.DataFrame())
        tier_df = (pd.DataFrame([{"상품명": g["상품명"], **t}
                                for _, g in b2b_df.iterrows() for t in g["후보"]])
                   if not b2b_df.empty else pd.DataFrame())
        with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
            price_df.to_excel(writer, index=False, sheet_name="가격진단")
            bundle_df.to_excel(writer, index=False, sheet_name="묶음전략")
            if not b2b_sum.empty:
                b2b_sum.to_excel(writer, index=False, sheet_name="B2B유통가")
            if not tier_df.empty:
                tier_df.to_excel(writer, index=False, sheet_name="B2B수량구간")

            money = writer.book.add_format({"num_format": "#,##0"})

            def _money_cols(sheet_name: str, frame: pd.DataFrame, names: list[str]) -> None:
                ws = writer.sheets.get(sheet_name)
                if ws is None or frame.empty:
                    return
                cols = list(frame.columns)
                for name in names:
                    if name in cols:
                        i = cols.index(name)
                        ws.set_column(i, i, 14, money)

            _money_cols("가격진단", price_df,
                        ["매입가", "판매가", "이익(원)", "시장최저(배송포함)",
                         "시장중앙(배송포함)", "권장가"])
            _money_cols("묶음전략", bundle_df, ["판매가", "추천 묶음가"])
            _money_cols("B2B유통가", b2b_sum, ["추천수량", "B2B 단가"])
            _money_cols("B2B수량구간", tier_df, ["수량", "개당 단가", "총액", "이익"])
        st.download_button(
            "📥 진단 결과 엑셀 다운로드",
            data=buf.getvalue(),
            file_name=f"가격진단_{datetime.now():%Y%m%d_%H%M}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        with st.expander("📦 묶음 판매 전략", expanded=False):
            bdf = pd.DataFrame(st.session_state["bundle"])
            rank = {"✅ 묶음 추천": 0, "🟡 묶음 검토": 1, "⚪ 우선순위 낮음": 2, "⛔ 부적합": 3}
            bdf["_r"] = bdf["적합도"].map(rank).fillna(4)
            bdf = bdf.sort_values(["_r", "배송비부담(%)"], ascending=[True, False])

            st.markdown("##### 1) 어떤 상품을 묶음으로 만드는 게 효율적인가")
            st.dataframe(
                bdf[["상품명", "판매가", "배송비부담(%)", "적합도"]],
                width="stretch", hide_index=True,
                column_config={
                    "판매가": st.column_config.NumberColumn("판매가", format="%,d원"),
                    "배송비부담(%)": st.column_config.NumberColumn(
                        "배송비 부담률", format="%.1f%%",
                        help="출고 배송원가 ÷ 판매가. 높을수록 묶음으로 배송비를 한 번만 쓰는 효과가 큽니다."),
                },
            )

            st.markdown("##### 2) 상품별 추천 묶음 수량")
            st.dataframe(
                bdf[["상품명", "적합도", "추천개수", "추천 묶음가", "추천 묶음 마진율(%)", "추천 근거"]],
                width="stretch", hide_index=True,
                column_config={
                    "추천개수": st.column_config.NumberColumn("추천 수량", format="%,d개"),
                    "추천 묶음가": st.column_config.NumberColumn("묶음 판매가", format="%,d원"),
                    "추천 묶음 마진율(%)": st.column_config.NumberColumn("묶음 마진율", format="%.1f%%"),
                },
            )
            st.caption("묶음 할인 가정: 2개 −2% · 3개 −4% · 5개 −7% · 10개 −11% · 20개 −15% "
                       "(개당 단가 기준). 최소 마진을 지키고 배송비 비중이 낮을수록 높은 점수.")

        with st.expander("🏢 B2B 유통가 전략", expanded=False):
            gdf = pd.DataFrame(st.session_state.get("b2b", []))
            if gdf.empty:
                st.info("B2B 전략을 계산할 상품이 없습니다.")
            else:
                st.markdown("##### 상품별 B2B 추천 단가")
                st.dataframe(
                    gdf[["상품명", "적합도", "추천수량", "B2B 단가", "B2B 마진율(%)",
                         "시장 대비(%)", "근거"]],
                    width="stretch", hide_index=True,
                    column_config={
                        "추천수량": st.column_config.NumberColumn("추천 수량", format="%,d개"),
                        "B2B 단가": st.column_config.NumberColumn("B2B 개당 단가", format="%,d원"),
                        "B2B 마진율(%)": st.column_config.NumberColumn("마진율", format="%.1f%%"),
                        "시장 대비(%)": st.column_config.NumberColumn(
                            "시장 최저 대비", format="%.1f%%",
                            help="B2B 개당 단가가 시장 최저가보다 몇 % 높은지(음수면 더 싸다)"),
                    },
                )
                st.markdown("##### 수량 구간별 상세")
                tier_rows = [{"상품명": g["상품명"], **t}
                             for _, g in gdf.iterrows() for t in g["후보"]]
                if tier_rows:
                    st.dataframe(
                        pd.DataFrame(tier_rows), width="stretch", hide_index=True,
                        column_config={
                            "수량": st.column_config.NumberColumn(format="%,d개"),
                            "개당 단가": st.column_config.NumberColumn(format="%,d원"),
                            "총액": st.column_config.NumberColumn(format="%,d원"),
                            "이익": st.column_config.NumberColumn(format="%,d원"),
                            "마진율(%)": st.column_config.NumberColumn(format="%.1f%%"),
                            "시장 대비(%)": st.column_config.NumberColumn(format="%.1f%%"),
                        },
                    )
                st.caption("B2B는 수수료 0%(직거래) · 주문당 배송 1회로 계산했습니다. "
                           "수량 구간 10·30·50·100개, 할인 3·7·10·15%에서 시작해 최소 마진 하한을 지키도록 단가를 올렸습니다.")
    else:
        st.info("위에 상품 목록을 붙여넣고 **📊 진단 실행**을 누르면 전체 상품이 한 표로 나옵니다.")


with tab_search:
    st.markdown(CARD_CSS, unsafe_allow_html=True)
    st.caption("상품명을 검색하면 네이버 쇼핑의 상품을 이미지·가격·판매처와 함께 보여줍니다.")

    with st.form("search_form"):
        cq, cb = st.columns([5, 1])
        with cq:
            q = st.text_input("상품명 검색", placeholder="예: 한일 레미탈 40kg / PP마대 100장",
                              label_visibility="collapsed")
        with cb:
            go = st.form_submit_button("🔍 검색", type="primary", width="stretch")

    if go:
        if not q.strip():
            st.warning("상품명을 입력하세요.")
        else:
            try:
                with st.spinner("네이버 쇼핑에서 상품을 가져오는 중..."):
                    fetched = ns.fetch_offers(ns.clean_query(q) or q)
                if fetched:
                    st.session_state["search_offers"] = fetched
                    st.session_state["search_query"] = q
                    st.session_state["search_page"] = 1
                    record_prices(fetched)
                else:
                    st.warning("검색 결과가 없습니다. 상품명을 더 구체적으로 입력해 보세요.")
            except Exception as e:
                st.error(f"상품을 가져오지 못했습니다: {e}")

    offers = st.session_state.get("search_offers") or []
    if offers:
        f1, f2, f3 = st.columns([2.2, 1.4, 1.0])
        sort_key = f1.selectbox(
            "정렬", ["배송포함가 낮은순", "가격 낮은순", "가격 높은순", "상품명", "판매처"],
            label_visibility="collapsed")
        page_size = f2.selectbox("페이지당", [8, 12, 16, 24], index=1, label_visibility="collapsed",
                                 format_func=lambda n: f"{n}개씩 보기")
        show_ads = f3.checkbox("광고 포함", value=False,
                               help="광고 상품은 가격 비교에서 빼는 것이 정확합니다.")

        items = [o for o in offers if show_ads or not o.get("is_ad")]
        if sort_key == "가격 낮은순":
            items.sort(key=lambda o: o["price"])
        elif sort_key == "가격 높은순":
            items.sort(key=lambda o: -o["price"])
        elif sort_key == "상품명":
            items.sort(key=lambda o: o["title"])
        elif sort_key == "판매처":
            items.sort(key=lambda o: (o.get("mall") or "", o["price"]))
        else:
            items.sort(key=lambda o: o["price"] + (o["shipping"] or 0))

        eff = [o["price"] + (o["shipping"] or 0) for o in items]
        with_img = sum(1 for o in items if o.get("image"))
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("검색 결과", f"{len(items)}건")
        m2.metric("최저 배송포함가", f"{min(eff):,}원" if eff else "-")
        m3.metric("이미지 확보", f"{with_img}/{len(items)}")
        m4.metric("광고 제외", f"{sum(1 for o in offers if o.get('is_ad'))}건" if not show_ads else "-")
        st.caption(f"검색어: {st.session_state.get('search_query', '')} · "
                   "이미지나 상품명을 누르면 네이버에서 해당 상품을 다시 조회합니다.")
        st.caption("「상품 페이지」는 네이버 카탈로그로 연결됩니다. 네이버가 이 네트워크의 쇼핑 접속을 "
                   "제한하면 카탈로그가 열리지 않을 수 있으니, 그때는 이미지/상품명 클릭을 사용하세요.")

        pages = max(1, math.ceil(len(items) / page_size))
        page = min(max(1, int(st.session_state.get("search_page", 1))), pages)
        st.session_state["search_page"] = page
        start = (page - 1) * page_size
        render_cards(items[start:start + page_size], key_prefix="search")

        if pages > 1:
            p1, p2, p3 = st.columns([1, 3, 1])
            if p1.button("◀ 이전", disabled=page <= 1, width="stretch", key="page_prev"):
                st.session_state["search_page"] = page - 1
                st.rerun()
            p2.markdown(
                f"<div style='text-align:center;padding-top:8px'>"
                f"<b>{page}</b> / {pages} 페이지 · {len(items)}건</div>",
                unsafe_allow_html=True)
            if p3.button("다음 ▶", disabled=page >= pages, width="stretch", key="page_next"):
                st.session_state["search_page"] = page + 1
                st.rerun()

        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
            pd.DataFrame([{
                "상품명": o["title"],
                "가격": o["price"],
                "배송비": o["shipping"],
                "배송포함가": o["price"] + (o["shipping"] or 0),
                "판매처": o.get("mall") or "",
                "판매처수": o.get("sellers"),
                "평점": o.get("rating"),
                "리뷰수": o.get("reviews"),
                "광고": "Y" if o.get("is_ad") else "",
                "이미지URL": o.get("image") or "",
                "링크": o.get("link") or "",
            } for o in items]).to_excel(writer, index=False, sheet_name="검색결과")
        st.download_button(
            "📥 검색 결과 엑셀 다운로드",
            data=buf.getvalue(),
            file_name=f"상품검색_{datetime.now():%Y%m%d_%H%M}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    else:
        st.info("검색어를 입력하고 **🔍 검색**을 누르면 상품 이미지와 가격이 카드로 표시됩니다.")


with tab_fav:
    if "favs" not in st.session_state:
        st.session_state["favs"] = load_favorites()
    favs = st.session_state["favs"]
    if not favs:
        st.info("상품 검색 결과 카드에서 ☆ 저장을 누르면 여기에 모입니다.")
    else:
        c1, c2 = st.columns([4, 1])
        c1.caption(f"저장된 상품 {len(favs)}건 · favorites.json 에 보관되어 앱을 다시 켜도 남아 있습니다.")
        if c2.button("전체 삭제", width="stretch"):
            st.session_state["favs"] = {}
            save_favorites({})
            st.rerun()

        render_cards(list(favs.values()), key_prefix="fav")

        fbuf = io.BytesIO()
        with pd.ExcelWriter(fbuf, engine="xlsxwriter") as writer:
            pd.DataFrame([{
                "상품명": o.get("title"),
                "가격": o.get("price"),
                "배송비": o.get("shipping"),
                "판매처": o.get("mall") or "",
                "링크": o.get("link") or "",
            } for o in favs.values()]).to_excel(writer, index=False, sheet_name="관심상품")
        st.download_button(
            "📥 관심 상품 엑셀 다운로드",
            data=fbuf.getvalue(),
            file_name=f"관심상품_{datetime.now():%Y%m%d_%H%M}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
