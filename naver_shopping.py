"""
네이버 쇼핑 최저가 수집 모듈 (2026.08 쇼핑 검색 API 종료 이후 대응판)

- 네이버 쇼핑 검색 API는 2026-07-31 종료(404 SE05). 공식 대체 API 없음.
- search.shopping.naver.com / msearch.shopping.naver.com 은 봇 차단(418).
- m.search.naver.com 의 모바일 쇼핑 리스트는 일반 요청으로 조회 가능하며
  상품명·판매가·배송비·판매처·상품ID 를 포함한다. 이 모듈은 그 영역만 파싱한다.
"""
from __future__ import annotations

import re
import time
import urllib.parse
from statistics import median

import requests
from bs4 import BeautifulSoup

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")

HEADERS = {
    "User-Agent": UA,
    "Accept-Language": "ko-KR,ko;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

BAD_WORDS = ["중고", "리퍼", "샘플", "파손", "렌탈", "대여", "반품", "부품만", "케이스만"]

STOPWORDS = {"EA", "PCS", "SET", "NEW", "THE", "FOR", "ON", "AT", "AND", "OR", "OF", "TO", "IN"}

PRICE_RE = re.compile(r"^([0-9]{1,3}(?:,[0-9]{3})+)$")
MONEY_RE = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})+)\s*원")

# 카드에서 판매처/배지로 쓰이는 문구
SKIP_LINES = {
    "광고", "네이버페이플러스", "오늘출발", "무료배송", "빠른배송", "공식인증",
    "색상", "N 배송", "네이버쇼핑", "쿠팡 특가 바로가기", "리뷰", "원", "%", "할인",
    "배송비", "판매가", "정가", "즉시할인", "카드할인", "쿠폰", "무료",
    "판매처", "상품명", "상품정보", "최저가", "쇼핑몰", "배송",
}
TITLE_NOISE = ("할인 전 판매가", "판매가", "최저가", "무료배송!", "구매", "리뷰", "광고")

# 묶음 수량 표기 (100장/50개입 등) — 앞뒤로 숫자가 붙은 경우 제외
BUNDLE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*(?:개입|개|매입|세트|팩|장|포|봉|롤|박스)(?![0-9A-Za-z가-힣])")


# ─────────────────────────────────────────────────────────────
# 검색어 정리 / 토큰화
# ─────────────────────────────────────────────────────────────
def clean_query(text: str) -> str:
    text = str(text)
    text = re.sub(r"\(.*?\)|\[.*?\]|\{.*?\}", " ", text)
    text = re.sub(r"[★☆◆◇●○□■▶▷*#]+", " ", text)
    text = re.sub(r"KC인증|KC|당일발송|무료배송|특가|할인|세일|신제품|국내산|정품", " ", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    body = clean_query(text).upper()
    patterns = re.findall(r"\d+[A-Z]+|[A-Z]+\d+|\d+\.\d+|\d{2,}", body)
    words = re.findall(r"[가-힣]{2,}|[A-Z]{2,}", body)
    tokens = [t for t in dict.fromkeys(patterns + words) if t not in STOPWORDS]
    return tokens


def match_score(tokens: list[str], title: str) -> int:
    t = re.sub(r"<.*?>", "", title).upper()
    score = 0
    for tok in tokens:
        if tok in t:
            score += 2
        elif len(tok) >= 3 and any(tok[:i] in t for i in range(2, len(tok))):
            score += 1
    return score


# ─────────────────────────────────────────────────────────────
# 카드 파싱
# ─────────────────────────────────────────────────────────────
def _to_int(s: str) -> int | None:
    try:
        return int(str(s).replace(",", "").replace("원", "").strip())
    except Exception:
        return None


def _card_payload(li) -> dict | None:
    lines = [x.strip() for x in li.get_text("\n", strip=True).split("\n") if x.strip()]
    if not lines:
        return None

    # 상품 링크 / 상품 ID
    link, pid = "", ""
    for a in li.find_all("a", href=True):
        href = a["href"]
        m = re.search(r"nv_mid=(\d+)", href)
        if m:
            pid = m.group(1)
            link = f"https://search.shopping.naver.com/catalog/{pid}"
            break
    if not pid:
        for a in li.find_all("a", href=True):
            if "shopping.naver.com" in a["href"]:
                link = a["href"]
                break

    # 배송비 위치 찾기
    ship_idx = None
    for i, ln in enumerate(lines):
        if ln == "배송비" or ln.startswith("배송비"):
            ship_idx = i
            break

    # 배송비 값 ('무료' / '3,500원' / '착불 12,000원')
    shipping = None
    shipping_note = ""
    if ship_idx is not None:
        for ln in lines[ship_idx + 1: ship_idx + 3]:
            if ln in ("무료", "무료배송"):
                shipping = 0
                break
            if "조건" in ln:
                shipping_note = "조건부 무료"
                break
            m = MONEY_RE.search(ln)
            if m:
                shipping = _to_int(m.group(1))
                if "착불" in ln:
                    shipping_note = "착불"
                break

    # 판매가: '배송비' 바로 앞의 가격 숫자
    price = None
    head_end = ship_idx if ship_idx is not None else len(lines)
    for ln in reversed(lines[:head_end]):
        m = PRICE_RE.match(ln)
        if m:
            price = _to_int(m.group(1))
            break
    if price is None:
        return None

    # 판매처: 배송비 이후 첫 번째 '값이 아닌' 텍스트
    mall = ""
    tail_start = ship_idx if ship_idx is not None else 0
    for ln in lines[tail_start:]:
        if ln in SKIP_LINES or ln.startswith("최대") or ln.startswith("구매") or ln.startswith("배송비"):
            continue
        if PRICE_RE.match(ln) or re.match(r"^[0-9,]+", ln):
            continue
        if MONEY_RE.search(ln) or "까지 주문" in ln or "%" in ln:
            continue
        if len(ln) < 2 or not re.search(r"[가-힣A-Za-z]", ln):
            continue
        if "휴무" in ln or "배송" in ln or "출발" in ln:
            continue
        mall = ln
        break

    # 상품명: 첫 가격 이전 텍스트(배지·프로모션 문구 제외)
    title_parts = []
    for ln in lines[:head_end]:
        if PRICE_RE.match(ln) or ln in ("원", "%", "할인"):
            break
        if ln in SKIP_LINES or ln.startswith("최대") or ln.startswith("구매"):
            continue
        title_parts.append(ln)
    title = " ".join(title_parts).strip()
    for noise in TITLE_NOISE:
        title = title.replace(noise, " ")
    title = re.sub(r"[\s,]*\d+\s*개?\s*(?:최저가?)?$", "", title)
    title = re.sub(r"\s{2,}", " ", title).strip(" ,")

    if not title or price < 100:
        return None

    if not link:
        link = ("https://search.shopping.naver.com/search/all?query="
                + urllib.parse.quote(title[:60]))

    return {
        "title": title,
        "price": price,
        "shipping": shipping,
        "shipping_note": shipping_note,
        "mall": mall,
        "link": link,
        "product_id": pid,
    }


def parse_offers(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    offers, seen = [], set()
    for li in soup.find_all("li"):
        text = li.get_text(" ", strip=True)
        if "배송비" not in text and "무료배송" not in text:
            continue
        if len(text) < 15:
            continue
        item = _card_payload(li)
        if not item:
            continue
        key = (item["title"][:40], item["mall"], item["price"])
        if key in seen:
            continue
        seen.add(key)
        offers.append(item)
    return offers


# ─────────────────────────────────────────────────────────────
# 조회
# ─────────────────────────────────────────────────────────────
def fetch_offers(keyword: str, session: requests.Session | None = None) -> list[dict]:
    """키워드로 네이버 모바일 쇼핑 리스트를 조회해 상품 목록을 반환."""
    s = session or requests.Session()
    url = "https://m.search.naver.com/search.naver"
    res = s.get(url, params={"where": "m_shp", "query": keyword}, headers=HEADERS, timeout=15)
    if res.status_code != 200:
        raise RuntimeError(f"네이버 응답 {res.status_code}")
    res.encoding = "utf-8"
    return parse_offers(res.text)


def _effective(offer: dict) -> int:
    return offer["price"] + (offer["shipping"] or 0)


def rank_offers(offers: list[dict], product_name: str, top_n: int = 30) -> dict:
    """
    상품명 매칭으로 비교 가능한 경쟁 상품을 고르고 시장 지표를 계산.
    반환: cheapest(최저가+배송비), median_effective, matches, bundle_sizes 등
    """
    tokens = tokenize(product_name)
    need = max(1, round(len(tokens) * 0.5))
    # 규격·수량 숫자는 반드시 일치해야 함 (예: 40kg 물품에 20kg 상품을 끌어오지 않도록)
    required_nums = [t for t in tokens if len(t) >= 2 and re.search(r"\d", t)]

    scored = []
    for o in offers:
        if any(b in o["title"] for b in BAD_WORDS):
            continue
        sc = match_score(tokens, o["title"])
        title_up = o["title"].upper().replace(" ", "")
        strict = all(n.replace(" ", "") in title_up for n in required_nums)
        scored.append({**o, "score": sc, "strict": strict})

    scored.sort(key=lambda x: -x["score"])
    matched = [o for o in scored if o["score"] >= need and o["strict"]]
    if len(matched) < 3:
        matched = [o for o in scored if o["score"] >= need][:8] or scored[:5]
        stage = "완화"
    else:
        stage = "정밀"

    # 이상치 제거 (배송비 포함 실질가 기준)
    if len(matched) >= 5:
        vals = sorted(_effective(o) for o in matched)
        q1 = vals[len(vals) // 4]
        q3 = vals[(len(vals) * 3) // 4]
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        filtered = [o for o in matched if lo <= _effective(o) <= hi]
        if len(filtered) >= 3:
            matched = filtered

    if not matched:
        return {"ok": False, "matches": [], "stage": stage, "bundle_sizes": {}}

    matched.sort(key=lambda x: _effective(x))
    cheapest = matched[0]
    eff = [_effective(o) for o in matched]

    # 경쟁사 묶음 구성 탐지: 2개입/5개/10장/세트
    sizes: dict[int, int] = {}
    for o in matched:
        for n in BUNDLE_RE.findall(o["title"]):
            n = int(n)
            if 2 <= n <= 50:
                sizes[n] = sizes.get(n, 0) + 1

    return {
        "ok": True,
        "matches": matched[:top_n],
        "cheapest": cheapest,
        "low_eff": min(eff),
        "median_eff": int(median(eff)),
        "high_eff": max(eff),
        "match_count": len(matched),
        "free_ship_ratio": sum(1 for o in matched if (o["shipping"] or 0) == 0) / len(matched),
        "stage": stage,
        "bundle_sizes": dict(sorted(sizes.items(), key=lambda x: -x[1])),
    }


def analyze(product_name: str, session: requests.Session | None = None) -> dict:
    """상품 1건 조회 + 시장 분석."""
    try:
        offers = fetch_offers(clean_query(product_name) or product_name, session)
    except Exception as e:
        return {"ok": False, "error": str(e), "matches": [], "stage": "실패", "bundle_sizes": {}}
    if not offers:
        return {"ok": False, "error": "검색 결과 없음", "matches": [], "stage": "없음", "bundle_sizes": {}}
    return rank_offers(offers, product_name)
