"""
네이버 쇼핑 상품 수집 모듈 (2026.08 쇼핑 검색 API 종료 이후 대응판)

- 네이버 쇼핑 검색 API는 2026-07-31 종료(404 SE05). 공식 대체 API 없음.
- search.shopping.naver.com / msearch.shopping.naver.com 은 봇 차단(418).
- m.search.naver.com 의 모바일 쇼핑 리스트는 일반 요청으로 조회 가능하며
  상품명·판매가·배송비·판매처·이미지·상품ID 를 포함한다. 이 모듈은 그 영역만 파싱한다.

카드 구조 (2026-12 확인)
- 카드 = li 중 '배송비'를 포함하고 하위에 li가 없는 것(가장 안쪽 li).
  바깥 li는 여러 카드를 감싸므로 링크가 섞인다. 반드시 leaf만 사용.
- 일반 카드: <a href="https://cr3.shopping.naver.com/v2/bridge/searchGate?nv_mid=...">
- 광고 카드: <a href="https://ader.naver.com/v1/..."> 만 있고 nv_mid가 없다.
- 이미지: <img src="https://shopping-phinf.pstatic.net/main_5949273/59492731255....jpg?type=f300">
  경로의 숫자가 상품ID와 같다.
"""
from __future__ import annotations

import html as html_lib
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

BASE = "https://m.search.naver.com/search.naver"
DESKTOP_BASE = "https://search.naver.com/search.naver"

# 경쟁 상품이 아닌 매물 — 부품·소모품, 다른 분야 신호.
# 상품명 자체에 들어 있는 단어는 rank_offers 에서 제외어로 쓰지 않는다.
BAD_WORDS = ["중고", "리퍼", "샘플", "파손", "렌탈", "대여", "반품", "부품만", "케이스만",
             "부품", "호환", "리필", "커버만", "소켓만", "파레트", "팔레트", "미포함",
             "연동기",
             "드론", "프로펠러", "블레이드", "교체키트", "교체 키트", "필름", "보호필름",
             "거치대", "충전기", "배터리", "케이스", "스티커"]

STOPWORDS = {"EA", "PCS", "SET", "NEW", "THE", "FOR", "ON", "AT", "AND", "OR", "OF", "TO", "IN"}

PRICE_RE = re.compile(r"^([0-9]{1,3}(?:,[0-9]{3})+)$")
MONEY_RE = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})+)\s*원")
NV_MID_RE = re.compile(r"nv_mid=(\d+)")
CATALOG_ID_RE = re.compile(r"/main_\d+/(\d{8,})")

# 카드 상단의 배지·프로모션 문구 (상품명이 아님)
BADGE_RE = re.compile(
    r"^(구매\s*[\d,]+\+?|[\d,.]+\s*(?:천|만)?\+|.*최저가?|무료배송!?|쿠팡 특가 바로가기|전국 최적가|"
    r"건축자재 생활용품|오늘출발|N 배송|네이버페이플러스|광고|최대\s*[\d,]+원.*|착불)$"
)

SKIP_LINES = {
    "광고", "네이버페이플러스", "오늘출발", "무료배송", "빠른배송", "공식인증",
    "색상", "N 배송", "네이버쇼핑", "쿠팡 특가 바로가기", "리뷰", "원", "%", "할인",
    "배송비", "판매가", "정가", "즉시할인", "카드할인", "쿠폰", "무료",
    "판매처", "상품명", "상품정보", "최저가", "쇼핑몰", "배송", "최저",
    "구매", "포인트", "적립", "네이버플러스", "스토어", "착불", "찜", "찜하기",
}
TITLE_NOISE = ("할인 전 판매가", "판매가", "최저가", "무료배송!", "구매", "리뷰", "광고", "최저")

# 묶음 수량 표기 (100장/50개입 등) — 앞뒤로 숫자가 붙은 경우 제외
BUNDLE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*(?:개입|개|매입|세트|팩|장|포|봉|롤|박스)(?![0-9A-Za-z가-힣])")

# 평점/리뷰 줄: "4.72", "(", "81", ")"
RATING_RE = re.compile(r"^[0-5]\.\d{1,2}$")
COUNT_RE = re.compile(r"^\(?\s*[\d,]+\s*\)?$")

# 잠시 뒤 다시 시도할 만한 응답 — 네이버 쇼핑이 연속 조회를 막을 때
RETRY_STATUS = {429, 418, 403, 500, 502, 503, 504}


# ─────────────────────────────────────────────────────────────
# 검색어 정리 / 토큰화
# ─────────────────────────────────────────────────────────────
# 자사 PB 브랜드 — 상품명 앞에 붙어 있으면 경쟁 상품 검색을 막으므로 떼어내고도 조회한다
DEFAULT_BRANDS = ("에이스하드웨어", "SEE", "로그홈")

# 상품명 앞에 붙는 수식어 — 브랜드를 떼도 검색이 좁으면 이것까지 제거
GENERIC_WORDS = {"더", "밝은", "고급", "프리미엄", "국산", "정품", "신형", "업그레이드",
                  "대용량", "인기", "길이", "색상", "컬러"}

# 상품 종류가 아닌 수식어 — 같은 상품이라도 판매처마다 붙였다 뗐다 한다.
# 필수 조건이 아니라 match_score 가산으로만 쓴다.
MODIFIER_WORDS = {"주키", "푸시풀", "무타공", "디지털", "일체형", "레버형", "터치형",
                  "카드", "번호", "번호키", "현관", "아파트", "교체", "자가설치",
                  "수리", "설치", "구형", "신형", "버전", "버젼", "낱개"}
COLOR_WORDS = {"주광색", "전구색", "자연광", "백색", "흑색", "은색",
               "화이트", "블랙", "실버", "골드"}
# 상품 종류가 아닌 내부 채널·구분 표기 — 상품명에 섞여 있어도 종류로 쓰지 않는다
CHANNEL_WORDS = {"b2b", "일반사"}


def clean_query(text: str) -> str:
    text = str(text)
    text = re.sub(r"\(.*?\)|\[.*?\]|\{.*?\}", " ", text)
    text = re.sub(r"[★☆◆◇●○□■▶▷*#]+", " ", text)
    text = re.sub(r"KC인증|KC|당일발송|무료배송|특가|할인|세일|신제품|국내산|정품", " ", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def _normalize(text: str) -> str:
    text = str(text).replace("_", " ")
    text = re.sub(r"[\"'“”‘’]", " ", text)
    # 괄호는 기호만 지우고 내용은 남긴다 — "(지문인식)" 같은 옵션이 사라지면
    # 다른 모델(비지문)과 섞여서 가격 비교가 틀어진다.
    text = re.sub(r"[()\[\]{}]", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def query_variants(product_name: str, brands=DEFAULT_BRANDS) -> list[str]:
    """
    조사 우선순위: 브랜드+상품명 → 상품명(브랜드 제거) → 종류+모델코드 → 핵심 상품명.

    자사 PB 브랜드가 상품명에 들어 있으면 그 브랜드의 판매처만 잡혀 가격 조사가
    되지 않는다. 그래서 브랜드를 떼어낸 검색어까지 순서대로 시도한다.
    모델코드 단독 검색(L900)은 다른 분야 상품만 끌어오므로 만들지 않고,
    상품 종류가 빠진 검색어도 버린다.
    """
    base = _normalize(product_name)
    variants = [clean_query(base) or base]

    stripped = base
    for brand in brands:
        m = re.match(rf"^{re.escape(brand)}\s*[-_/]?\s*", stripped, flags=re.I)
        if m and m.end() < len(stripped):
            stripped = stripped[m.end():]
            variants.append(clean_query(stripped) or stripped)
            break

    cats = category_words(product_name, brands)
    codes = model_codes(base)
    tokens = (clean_query(stripped) or stripped).split()

    # 종류 명사 + 모델코드 (예: "디지털도어락 L900")
    if cats and codes:
        head = [t for t in tokens
                if t not in MODIFIER_WORDS and t not in GENERIC_WORDS
                and _norm_code(t) != _norm_code(codes[0])]
        if head:
            variants.append(f"{' '.join(head)} {codes[0]}")

    if len(tokens) >= 2:
        shorter = " ".join(tokens[1:])
        if _has_category(shorter, cats):
            variants.append(shorter)
        core = " ".join(t for t in tokens if t not in GENERIC_WORDS)
        if core and core.split() != tokens and _has_category(core, cats):
            variants.append(core)

    seen, out = set(), []
    for q in variants:
        q = q.strip()
        if not q or q in seen:
            continue
        if cats and not _has_category(q, cats):
            continue
        seen.add(q)
        out.append(q)
    return out


def strip_brand(product_name: str, brands=DEFAULT_BRANDS) -> str:
    """상품명 앞의 자사 PB 브랜드를 떼어낸 시장 조사용 이름."""
    base = _normalize(product_name)
    for brand in brands:
        m = re.match(rf"^{re.escape(brand)}\s*[-_/]?\s*", base, flags=re.I)
        if m and m.end() < len(base):
            return (clean_query(base[m.end():]) or base[m.end():]).strip()
    return clean_query(base) or base


def detect_brand(product_name: str, brands=DEFAULT_BRANDS) -> str:
    """상품명 앞에 붙은 브랜드 이름(없으면 빈 문자열)."""
    base = _normalize(product_name)
    for brand in brands:
        if re.match(rf"^{re.escape(brand)}\s*[-_/]?\s*", base, flags=re.I):
            return brand
    return ""


def category_words(product_name: str, brands=DEFAULT_BRANDS) -> list[str]:
    """
    상품 '종류'를 가리키는 한글 명사를 뽑는다 (도어락·멀티탭·십자등·용접봉).

    모델코드가 있어도 이 단어가 제목에 없으면 다른 상품이다.
    수식어(주키·무타공)·색상·규격은 종류가 아니므로 뺀다.
    """
    text = clean_query(_normalize(strip_brand(product_name, brands) or product_name))
    words = []
    for tok in re.findall(r"[가-힣]{2,}", text):
        if tok in GENERIC_WORDS or tok in MODIFIER_WORDS or tok in COLOR_WORDS:
            continue
        if tok in CHANNEL_WORDS:
            continue
        if re.search(r"\d", tok):
            continue
        if tok not in words:
            words.append(tok)
    if not words:
        # 한글 종류 명사가 없는 이름(CV 25SQ 4C 등)은 영문 계열명을 종류로 쓴다
        words = [t for t in re.findall(r"[A-Za-z]{2,}", text)
                 if t.upper() not in STOPWORDS][:1]
    return words


def _has_category(query: str, cats: list[str]) -> bool:
    """검색어에 상품 종류 단어가 들어 있는지 (띄어쓰기 무시)."""
    if not cats:
        return True
    flat = query.replace(" ", "")
    return any(c in flat or _word_ok(c, query) for c in cats)


def tokenize(text: str) -> list[str]:
    body = clean_query(text).upper()
    patterns = re.findall(r"\d+[A-Z]+|[A-Z]+\d+|\d+\.\d+|\d{2,}", body)
    words = re.findall(r"[가-힣]{2,}|[A-Z]{2,}", body)
    return [t for t in dict.fromkeys(patterns + words) if t not in STOPWORDS]


# 규격(용량·전력·치수) — 상품명과 제목의 규격이 다르면 다른 상품으로 본다
SPEC_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(kg|g|watt|w|mm|cm|ml|mah|v|a|t|인치|개|장|매|롤|박스|box|l)(?![a-z0-9])",
    re.I)
DIAM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:Ø|ø|Φ|파이)")
UNIT_ALIASES = {"watt": "w", "매": "장", "box": "박스"}


def _num(v: str) -> str:
    return f"{float(v):g}"


def spec_signature(text: str) -> tuple[set[tuple[str, str]], set[str]]:
    """'60W', '20kg', '100장' 같은 (값, 단위)와 '3.2Ø' 같은 지름을 뽑는다."""
    t = str(text)
    specs = {(_num(n), UNIT_ALIASES.get(u.lower(), u.lower()))
             for n, u in SPEC_RE.findall(t)}
    diams = {_num(n) for n in DIAM_RE.findall(t)}
    return specs, diams


# 모델명 (LH850, L201P-F, CR-13 …) — 상품을 특정하는 코드
MODEL_RE = re.compile(r"[A-Z]{1,5}-?\d{2,4}[A-Z]{0,3}(?:-[A-Z]{1,2})?")


def model_codes(text: str) -> list[str]:
    """상품명에서 모델 코드를 뽑는다. (예: 로그홈 LH850 → LH850)"""
    body = clean_query(_normalize(text)).upper()
    found = []
    for m in MODEL_RE.findall(body):
        code = m.strip("-")
        if len(re.sub(r"[^A-Z0-9]", "", code)) >= 4 and code not in found:
            found.append(code)
    return found


def _norm_code(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


# L900·A100 처럼 알파벳 1~2자 + 숫자 3자리인 짧은 코드는 여러 분야에서 흔히 쓰인다
GENERIC_MODEL_RE = re.compile(r"^[A-Z]{1,2}-?\d{3}(?:-[A-Z]{1,2})?$")


def is_generic_model(code: str) -> bool:
    """범용 모델코드인지 — 일치만으로 같은 상품이라 판단하면 안 되는 코드."""
    return bool(GENERIC_MODEL_RE.match(_norm_code(code)))


def _title_words(title: str) -> list[str]:
    return re.findall(r"[가-힣]{2,}", title)


def _word_ok(word: str, title: str) -> bool:
    """'아크용접봉'과 '용접봉'처럼 합성어·띄어쓰기만 다른 경우도 같은 단어로 본다."""
    if word.upper() in title.upper().replace(" ", ""):
        return True
    return any(tok in word for tok in _title_words(title))


# 수량·중량은 표기가 없으면 다른 상품으로 본다 (1개짜리 낱개 매물 제외)
QTY_UNITS = {"kg", "g", "개", "장", "롤", "박스", "l", "ml"}


def specs_compatible(name_specs: set[tuple[str, str]],
                     title_specs: set[tuple[str, str]]) -> bool:
    """
    규격 비교: 같은 단위에 다른 값이 적혀 있으면 다른 상품,
    수량·중량이 통째로 빠져 있으면 다른 상품, 규격(전력·직경) 표기 생략은 허용.
    """
    hits = 0
    for num, unit in name_specs:
        values = {n for n, u in title_specs if u == unit}
        if num in values:
            hits += 1
            continue
        if not values and unit not in QTY_UNITS:
            continue
        return False
    # 규격이 있는 상품인데 제목에 하나도 안 맞으면 다른 상품이다 (예: 보강판 550mm)
    return hits > 0 or not name_specs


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
        return int(re.sub(r"[^\d]", "", str(s)))
    except Exception:
        return None


def _norm_url(u: str | None) -> str:
    if not u:
        return ""
    u = html_lib.unescape(str(u)).strip()
    if u.startswith("//"):
        u = "https:" + u
    return u


def _is_leaf_card(li) -> bool:
    if li.find("li") is not None:
        return False
    text = li.get_text(" ", strip=True)
    return "배송비" in text and len(text) > 15


def _card_payload(li) -> dict | None:
    lines = [x.strip() for x in li.get_text("\n", strip=True).split("\n") if x.strip()]
    if not lines:
        return None

    # 링크 / 상품ID
    bridge_link, ad_link, pid = "", "", ""
    for a in li.find_all("a", href=True):
        href = _norm_url(a["href"])
        m = NV_MID_RE.search(href)
        if m:
            if not bridge_link:
                bridge_link = href
                pid = m.group(1)
        elif "ader.naver.com" in href and not ad_link:
            ad_link = href

    # 이미지 (없으면 빈 문자열)
    image = ""
    img = li.find("img")
    if img:
        image = _norm_url(img.get("src") or img.get("data-src") or "")
    if not pid and image:
        m = CATALOG_ID_RE.search(image)
        if m:
            pid = m.group(1)

    # 배송비 위치
    ship_idx = None
    for i, ln in enumerate(lines):
        if ln == "배송비" or ln.startswith("배송비"):
            ship_idx = i
            break

    shipping = None
    shipping_note = ""
    if ship_idx is not None:
        for ln in lines[ship_idx + 1: ship_idx + 4]:
            if ln in ("무료", "무료배송"):
                shipping = 0
                break
            if "조건" in ln:
                shipping_note = "조건부 무료"
                break
            if "착불" in ln:
                shipping_note = "착불"
            m = MONEY_RE.search(ln)
            if m:
                shipping = _to_int(m.group(1))
                break

    # 판매가: '배송비' 앞쪽의 마지막 가격 숫자
    price = None
    head_end = ship_idx if ship_idx is not None else len(lines)
    for ln in reversed(lines[:head_end]):
        if PRICE_RE.match(ln):
            price = _to_int(ln)
            break
    if price is None:
        return None

    # 판매처 / 평점 / 리뷰수 / 판매처 수
    mall = ""
    rating = None
    reviews = None
    sellers = None
    tail = lines[ship_idx:] if ship_idx is not None else lines
    for i, ln in enumerate(tail):
        if RATING_RE.match(ln) and rating is None:
            rating = float(ln)
            if i + 2 < len(tail) and COUNT_RE.match(tail[i + 1]) and COUNT_RE.match(tail[i + 2]):
                reviews = _to_int(tail[i + 2])
            continue
        if ln == "판매처" and i + 1 < len(tail):
            sellers = _to_int(tail[i + 1])
            continue
        if ln in SKIP_LINES or BADGE_RE.match(ln):
            continue
        if PRICE_RE.match(ln) or MONEY_RE.search(ln) or "%" in ln:
            continue
        if COUNT_RE.match(ln) or "(" in ln or ")" in ln:
            continue
        if not mall and re.search(r"[가-힣A-Za-z]", ln) and "까지 주문" not in ln:
            mall = ln

    # 상품명: 첫 가격 이전 텍스트에서 배지 제외
    title_parts = []
    for ln in lines[:head_end]:
        if PRICE_RE.match(ln) or ln in ("원", "%", "할인"):
            break
        if ln in SKIP_LINES or BADGE_RE.match(ln) or ln.startswith("최대"):
            continue
        if RATING_RE.match(ln) or COUNT_RE.match(ln):
            continue
        title_parts.append(ln)
    title = " ".join(title_parts).strip()
    for noise in TITLE_NOISE:
        title = title.replace(noise, " ")
    title = re.sub(r"^[\d,.]+\s*(?:천|만)?\+\s*", "", title)  # '1천+' 배지
    title = re.sub(r"\s{2,}", " ", title).strip(" ,")

    if not title or price < 100:
        return None

    catalog = f"https://search.shopping.naver.com/catalog/{pid}" if pid else ""
    search_link = BASE + "?" + urllib.parse.urlencode({"where": "m_shp", "query": title})
    link = catalog or bridge_link or ad_link or search_link

    return {
        "title": title,
        "price": price,
        "shipping": shipping,
        "shipping_note": shipping_note,
        "mall": mall,
        "sellers": sellers,
        "rating": rating,
        "reviews": reviews,
        "image": image,
        "link": link,
        "catalog_link": catalog,
        "bridge_link": bridge_link,
        "search_link": search_link,
        "product_id": pid,
        "is_ad": bool(ad_link),
    }


def parse_offers(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    offers, seen = [], {}
    for li in soup.find_all("li"):
        if not _is_leaf_card(li):
            continue
        item = _card_payload(li)
        if not item:
            continue
        key = item["product_id"] or f"{item['title'][:30]}|{item['mall']}|{item['price']}"
        # 같은 상품ID가 여러 번 나오면 이미지 있는 쪽을 남긴다
        if key in seen:
            if item["image"] and not seen[key]["image"]:
                seen[key] = item
            continue
        seen[key] = item
        offers.append(item)
    return offers


# ─────────────────────────────────────────────────────────────
# 조회
# ─────────────────────────────────────────────────────────────
def _get_page(session: requests.Session, url: str, params: dict,
              tries: int = 3) -> requests.Response:
    """
    페이지 조회 + 제한(429·418·5xx) 대응 재시도.
    상품을 수십 개 연속 조회하면 네이버가 잠시 막는데, 그때 바로 포기하면
    "시장 최저가 없음"이 되어버린다. 몇 번 쉬었다 다시 시도한다.
    """
    delay = 1.5
    last = "조회 실패"
    for i in range(tries):
        try:
            res = session.get(url, params=params, headers=HEADERS, timeout=15)
        except Exception as e:                     # noqa: BLE001 — 네트워크 오류 전반
            last = f"{type(e).__name__}: {e}"
        else:
            if res.status_code == 200:
                return res
            last = f"HTTP {res.status_code}"
            if res.status_code not in RETRY_STATUS:
                break
        if i + 1 < tries:
            time.sleep(delay)
            delay *= 2
    raise RuntimeError(last)


def fetch_offers(keyword: str, session: requests.Session | None = None) -> list[dict]:
    """
    키워드로 네이버 쇼핑 상품 목록을 반환.

    모바일 검색(m_shp)을 먼저 시도하고, 서버 IP 차단(403) 등으로 결과가 없으면
    데스크톱 쇼핑 검색(where=shopping)으로 자동 폴백한다. 두 페이지의 카드 구조는 같다.
    """
    s = session or requests.Session()
    errors = []
    for base, where in ((BASE, "m_shp"), (DESKTOP_BASE, "shopping")):
        try:
            res = _get_page(s, base, {"where": where, "query": keyword})
        except Exception as e:
            errors.append(f"{where}: {e}")
            continue
        res.encoding = "utf-8"
        offers = parse_offers(res.text)
        if offers:
            return offers
        errors.append(f"{where}: 결과 없음")
    raise RuntimeError("네이버 조회 실패(" + ", ".join(errors) + ")")


def _lead_word(title: str) -> str:
    """제목 맨 앞의 제조사·브랜드 후보 낱말 (모델코드면 빈값)."""
    t = re.sub(r"^[\s\[\]()【】,·]+", "", title)
    parts = t.split()
    if not parts:
        return ""
    word = parts[0].strip("[](),·/")
    if not re.search(r"[가-힣A-Za-z]", word) or re.search(r"\d", word):
        return ""          # CR-13, EN950 같은 모델코드는 브랜드가 아니다
    return word


def market_brand(matched: list[dict], cats: list[str]) -> str:
    """
    매칭된 상품들이 공통으로 제목 앞에 붙인 낱말 = 그 상품의 브랜드/제조사.
    한두 건에서만 보이는 낱말은 우연일 수 있으므로 쓰지 않는다.
    """
    skip = set(MODIFIER_WORDS) | GENERIC_WORDS | set(cats)
    counts: dict[str, int] = {}
    for o in matched:
        w = _lead_word(o["title"])
        if not w or len(w) > 12 or w.replace(" ", "") in skip:
            continue
        counts[w] = counts.get(w, 0) + 1
    if not counts:
        return ""
    best, n = max(counts.items(), key=lambda x: x[1])
    if n < 3 or n < len(matched) * 0.7:      # 거의 모든 매물이 붙였을 때만 브랜드로 인정
        return ""
    return best


def _effective(offer: dict, include_shipping: bool = True) -> int:
    return offer["price"] + ((offer["shipping"] or 0) if include_shipping else 0)


def _confidence(stage: str, count: int, suspicious: bool, generic_model: bool) -> str:
    """매칭 단계·건수·의심 플래그로 신뢰도를 정한다. 의심이면 한 단계 낮춘다."""
    if stage == "정밀" and count >= 5:
        level = 2
    elif stage in ("정밀", "준정밀"):
        level = 1
    else:
        level = 0
    if generic_model:
        level = min(level, 1)   # L900 같은 범용 코드만으로는 '높음'이 될 수 없다
    if suspicious:
        level -= 1
    return ("낮음", "보통", "높음")[max(0, level)]


def rank_offers(offers: list[dict], product_name: str, top_n: int = 30,
                include_shipping: bool = True, my_price: float | None = None,
                brand_hint: str | None = None, brands=DEFAULT_BRANDS) -> dict:
    """
    상품명 매칭으로 비교 가능한 경쟁 상품을 고르고 시장 지표를 계산.
    광고(is_ad) 상품은 시장 최저가 계산에서 제외한다.

    매칭 규칙
    - 상품 종류 명사(도어락·십자등)는 모델코드가 있어도 제목에 있어야 한다.
      L900 처럼 짧은 범용 코드는 다른 분야 제품에도 붙기 때문이다.
    - 수식어(주키·무타공)와 브랜드는 필수가 아니라 점수 가산만 한다.
    - 최저가가 중앙값·자사 판매가의 40% 미만이면 제외하지 않고 '의심' 플래그만 단다.
    """
    organic = [o for o in offers if not o.get("is_ad")]
    tokens = tokenize(product_name)
    cats = category_words(product_name, brands)
    name_flat = _normalize(product_name).replace(" ", "")
    mods = [w for w in MODIFIER_WORDS if w in name_flat]
    # 사용자가 상품명에 직접 쓴 단어는 제외어로 쓰지 않는다
    bad = [b for b in BAD_WORDS if b.replace(" ", "") not in name_flat]
    brand = (brand_hint or "").strip()

    need_specs, need_diams = spec_signature(product_name)
    need_specs = set(need_specs) | {(d, "mm") for d in need_diams}
    need_models = [_norm_code(c) for c in model_codes(product_name)]
    generic_model = bool(need_models) and all(is_generic_model(c) for c in need_models)

    scored = []
    for o in organic:
        title = o["title"]
        title_flat = title.replace(" ", "")
        if any(b in title or b.replace(" ", "") in title_flat for b in bad):
            continue
        # 상품 종류가 같아야 같은 상품이다 (L900 도어락 ↔ L900 드론 키트)
        cat_ok = (not cats) or any(_word_ok(w, title) for w in cats)
        title_norm = _norm_code(title)
        models_ok = all(code in title_norm for code in need_models)
        offer_specs, _ = spec_signature(title)
        score = match_score(tokens, title)
        score += 2 * sum(1 for m in mods if m in title_flat)          # 수식어는 가산만
        score += 2 if (brand and brand in title) else 0                # 브랜드도 가산만
        score += 3 if (need_models and models_ok and not generic_model) else 0
        scored.append({**o, "score": score,
                       "strict": (cat_ok and models_ok
                                  and specs_compatible(need_specs, offer_specs)),
                       "words_ok": cat_ok,
                       "models_ok": models_ok,
                       "spec_full": need_specs.issubset(offer_specs)})

    scored.sort(key=lambda x: -x["score"])
    matched = [o for o in scored if o["strict"]]
    if matched:
        stage = "정밀" if all(o["spec_full"] for o in matched) else "준정밀"
    else:
        # 규격 표기가 빠진 매물은 상품 종류가 같을 때만 받아준다
        matched = [o for o in scored if o["words_ok"] and o["models_ok"]]
        stage = "완화"

    if len(matched) >= 5:
        vals = sorted(_effective(o, include_shipping) for o in matched)
        q1 = vals[len(vals) // 4]
        q3 = vals[(len(vals) * 3) // 4]
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        filtered = [o for o in matched if lo <= _effective(o, include_shipping) <= hi]
        if len(filtered) >= 3:
            matched = filtered

    if not matched:
        return {"ok": False, "matches": [], "stage": stage, "bundle_sizes": {},
                "match_count": 0, "suspicious": False, "suspect_reason": "",
                "confidence": "낮음", "generic_model": generic_model, "brand": "",
                "ad_count": sum(1 for o in offers if o.get("is_ad"))}

    matched.sort(key=lambda x: _effective(x, include_shipping))
    cheapest = matched[0]
    eff = [_effective(o, include_shipping) for o in matched]
    low = min(eff)

    # 5건 미만에서도 돌아가는 이상치 검사 — 제외하지 않고 표시만 한다
    suspects = []
    med = median(eff)
    if med and low < med * 0.4:
        suspects.append(f"최저가 {low:,}원이 매칭 중앙값 {int(med):,}원의 40% 미만")
    if my_price and low < float(my_price) * 0.4:
        suspects.append(f"최저가 {low:,}원이 자사 판매가 {int(my_price):,}원의 40% 미만")
    suspicious = bool(suspects)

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
        "low_eff": low,
        "median_eff": int(med),
        "high_eff": max(eff),
        "match_count": len(matched),
        "free_ship_ratio": sum(1 for o in matched if (o["shipping"] or 0) == 0) / len(matched),
        "stage": stage,
        "suspicious": suspicious,
        "suspect_reason": " / ".join(suspects),
        "confidence": _confidence(stage, len(matched), suspicious, generic_model),
        "generic_model": generic_model,
        "brand": market_brand(matched, cats),
        "category": cats[0] if cats else "",
        "bundle_sizes": dict(sorted(sizes.items(), key=lambda x: -x[1])),
        "ad_count": sum(1 for o in offers if o.get("is_ad")),
    }


def analyze(product_name: str, session: requests.Session | None = None,
            min_matches: int = 3, include_shipping: bool = True,
            my_price: float | None = None) -> dict:
    """
    상품 1건 조회 + 시장 분석.

    브랜드+상품명, 브랜드 제거, 핵심 상품명 순으로 최대 3번 조회해 결과를 합친 뒤,
    브랜드를 뺀 상품명으로 한 번만 매칭한다. 브랜드 때문에 결과가 0건이 되거나
    검색어마다 결과가 달라지는 문제를 막는다.
    """
    variants = query_variants(product_name)[:3]
    market_name = strip_brand(product_name) or product_name
    offers, seen, tried = [], set(), []
    last_error = ""

    for query in variants:
        try:
            got = fetch_offers(query, session)
        except Exception as e:
            last_error = str(e)
            tried.append({"query": query, "error": last_error})
            continue
        tried.append({"query": query, "count": len(got)})
        for o in got:
            key = o.get("product_id") or f"{o['title']}|{o.get('mall')}|{o['price']}"
            if key in seen:
                continue
            seen.add(key)
            offers.append(o)

    if not offers:
        return {"ok": False, "error": last_error or "검색 결과 없음", "matches": [],
                "stage": "없음", "bundle_sizes": {}, "match_count": 0,
                "suspicious": False, "suspect_reason": "", "confidence": "낮음",
                "queries_tried": tried}

    result = rank_offers(offers, market_name, include_shipping=include_shipping,
                         my_price=my_price, brand_hint=detect_brand(product_name))
    result["query_used"] = " / ".join(variants)
    result["queries_tried"] = tried
    result["offer_count"] = len(offers)
    return result
