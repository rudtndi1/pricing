import pandas as pd
import requests
import urllib.parse
import time
import re
import html
from statistics import median, stdev

print("===== 시장가 크롤링 시작 =====")

CLIENT_ID     = "BsCIWcMoMbxsZhX_c01R"
CLIENT_SECRET = "9nI9uBW8cU"

# ── 상품명 전처리 ───────────────────────────────────────────────────────────────
def clean_query(text: str) -> str:
    text = str(text)
    text = re.sub(r"[★☆◆◇●○□■▶▷\*]+.*?[★☆◆◇●○□■▶▷\*]+", "", text)  # 특수문자 광고 제거
    text = re.sub(r"\(.*?\)", "", text)          # 괄호 내용 제거
    text = re.sub(r"\[.*?\]", "", text)          # 대괄호 내용 제거
    text = re.sub(r"KC인증|KC|당일발송|무료배송|특가|할인|세일|신제품|국내산", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()

# ── 매칭 점수 계산 (핵심 개선) ────────────────────────────────────────────────
def score_item(query_tokens: list, item_title: str) -> int:
    """쿼리 토큰 중 몇 개가 제목에 포함되는지 점수화"""
    title = re.sub(r"<.*?>", "", item_title)
    title = html.unescape(title).upper()
    return sum(1 for token in query_tokens if token in title)

def tokenize(text: str) -> list:
    text = clean_query(text).upper()
    # 숫자+단위 패턴 (50W, 100A, M20 등)
    patterns = re.findall(r'\d+[A-Z]+|[A-Z]+\d+|\d+\.\d+|\d{2,}', text)
    # 2글자 이상 한글/영문 단어
    words = re.findall(r'[가-힣]{2,}|[A-Z]{2,}', text)
    tokens = list(set(patterns + words))
    # 너무 일반적인 단어 제거
    stopwords = {'EA', 'PCS', 'SET', 'NEW', 'THE', 'FOR'}
    return [t for t in tokens if t not in stopwords]

# ── 네이버 쇼핑 API 호출 (sim + lprice 두 번 조회) ────────────────────────────
def fetch_naver(keyword: str, sort: str = "sim", display: int = 10) -> list:
    encText = urllib.parse.quote(keyword)
    url = (f"https://openapi.naver.com/v1/search/shop.json"
           f"?query={encText}&display={display}&sort={sort}")
    headers = {
        "X-Naver-Client-Id":     CLIENT_ID,
        "X-Naver-Client-Secret": CLIENT_SECRET,
    }
    res = requests.get(url, headers=headers, timeout=5)
    if res.status_code != 200:
        raise Exception(f"API {res.status_code}: {res.text[:100]}")
    return res.json().get("items", [])

# ── 가격 리스트에서 시장가 산출 ───────────────────────────────────────────────
def calc_market_price(prices: list) -> int:
    if not prices:
        return None
    prices = sorted(prices)
    if len(prices) == 1:
        return prices[0]
    if len(prices) == 2:
        return int(sum(prices) / 2)
    # IQR 기반 이상치 제거 (상하위 25% 밖 제거)
    q1 = prices[len(prices) // 4]
    q3 = prices[(len(prices) * 3) // 4]
    iqr = q3 - q1
    filtered = [p for p in prices if (q1 - 1.5 * iqr) <= p <= (q3 + 1.5 * iqr)]
    if not filtered:
        filtered = prices  # 이상치 제거 후 빈 경우 원본 사용
    return int(sum(filtered) / len(filtered))

# ── 메인 ──────────────────────────────────────────────────────────────────────
try:
    df = pd.read_excel("viton crawler.xlsx", header=1)
    df.columns = df.columns.str.strip()

    if "상품명2" not in df.columns:
        print("❌ '상품명2' 컬럼 없음. 현재 컬럼:", df.columns.tolist())
        input("엔터 누르면 종료")
        exit()

    market_prices  = []
    match_counts   = []   # 매칭된 상품 수 (정확도 참고용)
    used_fallbacks = []   # 필터 실패로 전체 사용한 경우

    for idx, product in enumerate(df["상품명2"]):
        print(f"\n[{idx+1}/{len(df)}] {product}")
        query  = clean_query(str(product))
        tokens = tokenize(str(product))
        print(f"  토큰: {tokens}")

        try:
            # sim + lprice 두 정렬 기준으로 최대 20개 수집
            items_sim   = fetch_naver(query, sort="sim",    display=10)
            time.sleep(0.3)
            items_price = fetch_naver(query, sort="asc", display=10)
            all_items   = {item["productId"]: item
                           for item in items_sim + items_price}.values()  # 중복 제거

            # 점수 기반 필터링 (토큰의 50% 이상 매칭된 것만)
            threshold = max(1, len(tokens) // 2)
            scored = [
                (score_item(tokens, item["title"]), int(item["lprice"]))
                for item in all_items
            ]
            scored.sort(reverse=True)

            matched  = [(s, p) for s, p in scored if s >= threshold]
            fallback = False

            if matched:
                prices = [p for _, p in matched]
            else:
                # 매칭 실패 → 최고점 상위 5개로 fallback
                prices   = [p for _, p in scored[:5]]
                fallback = True
                print(f"  ⚠️  토큰 매칭 실패 → 상위 5개 fallback 사용")

            market_price = calc_market_price(prices)
            print(f"  ✅ 시장가: {market_price:,}원  (매칭 {len(matched)}개, fallback={fallback})")

        except Exception as e:
            print(f"  ❌ 오류: {e}")
            market_price = ""
            matched      = []
            fallback     = False

        market_prices.append(market_price)
        match_counts.append(len(matched) if isinstance(matched, list) else 0)
        used_fallbacks.append(fallback)
        time.sleep(0.5)

    df["시장가"]     = market_prices
    df["매칭수"]     = match_counts       # 정확도 확인용
    df["fallback여부"] = used_fallbacks   # 신뢰도 낮은 행 표시

    df.to_excel("result_market.xlsx", index=False)
    print("\n===== 완료: result_market.xlsx 저장됨 =====")

except Exception as e:
    import traceback
    print("🚨 전체 오류:", e)
    traceback.print_exc()

input("엔터 누르면 종료")