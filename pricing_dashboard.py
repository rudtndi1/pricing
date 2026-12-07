import streamlit as st
import pandas as pd
import numpy as np
import re
import html
from statistics import median
import io
from datetime import datetime

# ============================================================
# [설정 및 상수]
# ============================================================
st.set_page_config(page_title="가격 매칭 대시보드", layout="wide")

# ネイバー 쇼핑 API 설정
CLIENT_ID     = "BsCIWcMoMbxsZhX_c01R"
CLIENT_SECRET = "9nI9uBW8cU"

# 일회용 정리어 (핵심 단어만 제거)
STOPWORDS = {
    'EA', 'PCS', 'SET', 'NEW', 'THE', 'FOR', 'ON', 'AT', 'AND',
    'OR', 'OF', 'TO', 'IN', 'A', 'AN',
}

# 키워드 자동 보강 맵 (매칭 정확도 상승)
PRICING_KEYWORD_EXPAND = {
    "실링팬": "실링팬 천장형 인테리어",
    "셀링팬": "실링팬 천장형 인테리어",
    "포대시멘트": "포대 시멘트 40kg",
    "시멘트": "포대 시멘트 40kg",
    "석고보드": "석고보드 9.5T",
    "레미탈": "레미탈 40kg 몰탈",
    "다루끼": "다루끼 각재 뉴송",
    "환풍기": "환풍기 욕실 인테리어",
    "수전": "주방 수전 배수구",
    "조명": "조명 fixture 등기구",
    "케이블": "케이블 선 전선",
    "콘센트": "콘센트 전기 배선",
    "차단기": "차단기 전기 안전",
    "배관": "배관 동관 강관",
    "펌프": "펌프 수중 펌프",
    "모터": "모터 감속 모터",
    "밸브": "밸브 수도 밸브",
}

# 단계별 필터 설정 (민감도 조절)
PRICING_EXCLUDE_HARD   = ["중고","리퍼","샘플","파손","렌탈","대여","반품","용도불명"]
PRICING_EXCLUDE_MEDIUM = PRICING_EXCLUDE_HARD + ["USB","미니","캠핑","휴대용","리모컨만","부품","연장봉만","설치비","스티커","케이스"]


# ============================================================
# [향상된 토큰화 및 매칭 엔진]
# ============================================================

def clean_query(text: str) -> str:
    """검색어 전처리 - 광고 특수문자, 괄호, 불필요 단어 제거"""
    text = str(text)
    text = re.sub(r"[★☆◆◇●○□■▶▷\*]+.*?[★☆◆◇●○□■▶▷\*]+", "", text)
    text = re.sub(r"\(.*?\)", "", text)
    text = re.sub(r"\[.*?\]", "", text)
    text = re.sub(r"KC인증|KC|당일발송|무료배송|특가|할인|세일|신제품|국내산", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def tokenize_advanced(text: str) -> list:
    """향상된 토큰화: 숫자+단위, 한글/영문 단어, 특수 패턴 포함"""
    text = clean_query(text).upper()
    # 숫자+단위 패턴 (50W, 100A, M20 등)
    patterns = re.findall(r'\d+[A-Z]+|[A-Z]+\d+|\d+\.\d+|\d{2,}', text)
    # 2글자 이상 한글/영문 단어
    words = re.findall(r'[가-힣]{2,}|[A-Z]{2,}', text)
    # 특수 기호 제거 후 남은 알파벳 숫자 조합
    extra = re.findall(r'[A-Z]{1,3}\d{1,3}', text)
    tokens = list(set(patterns + words + extra))
    # 너무 일반적인 단어 제거
    return [t for t in tokens if t not in STOPWORDS and len(t) >= 2]


def score_item_advanced(query_tokens: list, item_title: str) -> int:
    """향상된 매칭 점수: 토큰 일치도 + 부분 일치 가중치"""
    title = re.sub(r"<.*?>", "", item_title)
    title = html.unescape(title).upper()
    score = 0
    for token in query_tokens:
        if token in title:
            score += 2  # 완전 매칭 가중치 2배
        # 부분 매칭: 토큰의 일부가 제목에 포함됨
        elif any(token[:i] in title for i in range(2, len(token))):
            score += 1  # 부분 매칭 가중치 1배
    return score


def expand_keyword_advanced(name: str) -> str:
    """키워드 자동 보강: 맵에 있으면 확장, 없으면 원본 유지하지만 토큰 추가"""
    base = name.upper()
    for key, expanded in PRICING_KEYWORD_EXPAND.items():
        if key in base:
            extra = base.replace(key, "").strip()
            if extra and len(extra) >= 2:
                return f"{expanded} {extra}"
            return expanded
    return name


# ============================================================
# [네이버 쇼핑 API 호출]
# ============================================================

def fetch_naver(keyword: str, sort: str = "sim", display: int = 10) -> list:
    """네이버 쇼핑 API 호출"""
    import urllib.parse
    encText = urllib.parse.quote(keyword)
    url = (f"https://openapi.naver.com/v1/search/shop.json"
           f"?query={encText}&display={display}&sort={sort}")
    headers = {
        "X-Naver-Client-Id":     CLIENT_ID,
        "X-Naver-Client-Secret": CLIENT_SECRET,
    }
    import requests
    res = requests.get(url, headers=headers, timeout=5)
    if res.status_code != 200:
        raise Exception(f"API {res.status_code}: {res.text[:100]}")
    return res.json().get("items", [])


# ============================================================
# [시장가 산출 - IQR 기반 이상치 제거]
# ============================================================

def calc_market_price(prices: list) -> int:
    """IQR 기반 이상치 제거로 안정적인 시장가 산출"""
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


# ============================================================
# [핵심 프라이싱 분석 함수 - 개선된 버전]
# ============================================================

def search_naver_pricing_improved(name: str, my_price: int) -> dict:
    """
    개선된 네이버 쇼핑 프라이싱 검색.
    - 키워드 자동 보강
    - 단계별 자동 완화 (정밀 → 표준 → 완화 → 폴백)
    - IQR 기반 이상치 제거
    - 향상된 매칭 점수 계산
    반환: 분석 결과 dict
    """
    import urllib.parse

    # 1. 키워드 보강 (매칭 레벨 상승)
    expanded = expand_keyword_advanced(name)
    search_kw = expanded if expanded != name.upper() else name

    # 2. API 호출
    headers = {"X-Naver-Client-Id": CLIENT_ID, "X-Naver-Client-Secret": CLIENT_SECRET}
    url = f"https://openapi.naver.com/v1/search/shop.json?query={search_kw}&display=50&sort=sim"

    try:
        res = requests.get(url, headers=headers, timeout=6).json()
        raw_items = res.get("items", [])
    except Exception:
        return {"[이미지]": "", "상품명": name, "내 판매가": my_price,
                "시장가(중앙)": 0, "시장 범위": "-", "vs시장": "-",
                "권장 판매가": "-", "매칭": 0, "단계": "검색실패",
                "AI 진단": "❌ API 호출 실패", "비교 기준 상품": "-", "판매처": "-", "[링크]": ""}

    if not raw_items:
        return {"[이미지]": "", "상품명": name, "내 판매가": my_price,
                "시장가(중앙)": 0, "시장 범위": "-", "vs시장": "-",
                "권장 판매가": "-", "매칭": 0, "단계": "결과없음",
                "AI 진단": "❌ 검색 결과 없음 (키워드 보강 권장)", "비교 기준 상품": "-", "판매처": "-", "[링크]": ""}

    # 상품 정보 파싱
    parsed = []
    for i in raw_items:
        title = i['title'].replace("<b>", "").replace("</b>", "")
        try:
            lprice = int(i['lprice'])
        except Exception:
            continue
        if lprice < 100:
            continue
        parsed.append({
            "판매처": i.get('mallName', '네이버'),
            "상품명": title,
            "최저가": lprice,
            "이미지": i.get('image', ''),
            "링크": i['link'],
            "title_lower": title.lower(),
        })

    # 3. 향상된 토큰 기반 매칭 점수 계산
    tokens = tokenize_advanced(name)
    primary_tokens_lower = [t.lower() for t in tokens]

    for p in parsed:
        # 향상된 매칭 점수 계산 (완전 + 부분 매칭)
        score = score_item_advanced(tokens, p["상품명"])
        p["match_score"] = score

    # 4. Step 1: 정밀 검색 (매칭 임계치 높임 - 전체 토큰의 60% 이상)
    step1 = [p for p in parsed
             if p["match_score"] >= max(1, int(len(primary_tokens_lower) * 0.6))
             and not any(ex in p["상품명"] for ex in PRICING_EXCLUDE_MEDIUM)
             and (my_price * 0.3 <= p["최저가"] <= my_price * 3.0)]
    
    if len(step1) >= 3:
        # IQR 이상치 제거
        prices = sorted([p["최저가"] for p in step1])
        n = len(prices)
        q1 = prices[n // 4]
        q3 = prices[(3 * n) // 4]
        iqr = q3 - q1
        lo = q1 - 1.5 * iqr
        hi = q3 + 1.5 * iqr
        filtered = [p for p in step1 if lo <= p["최저가"] <= hi]
        
        if len(filtered) >= 3:
            filtered.sort(key=lambda x: -x["match_score"])
            return {
                "[이미지]": filtered[0]["이미지"],
                "상품명": name,
                "내 판매가": my_price,
                "시장가(중앙)": int(median([p["최저가"] for p in filtered])),
                "시장 범위": f"{int(min(p['최저가'] for p in filtered)):,}~{int(max(p['최저가'] for p in filtered)):,}원",
                "vs시장": _calc_vs_market(my_price, int(median([p["최저가"] for p in filtered]))),
                "권장 판매가": f"{int(median([p['최저가'] for p in filtered]) * 0.97)}~{int(median([p['최저가'] for p in filtered]) * 1.03)}원",
                "매칭": len(filtered),
                "단계": "정밀",
                "AI 진단": _diagnose_market(int(my_price), int(median([p["최저가"] for p in filtered]))),
                "비교 기준 상품": filtered[0]["상품명"][:40] + ("..." if len(filtered[0]["상품명"]) > 40 else ""),
                "판매처": filtered[0]["판매처"],
                "[링크]": filtered[0]["링크"],
            }

    # 5. Step 2: 표준 검색 (가격대 완화, 매칭 임계치 낮춤)
    step2 = [p for p in parsed
             if p["match_score"] >= 1
             and not any(ex in p["상품명"] for ex in PRICING_EXCLUDE_HARD)
             and (my_price * 0.25 <= p["최저가"] <= my_price * 5.0)]
    
    if len(step2) >= 3:
        step2.sort(key=lambda x: -x["match_score"])
        return {
            "[이미지]": step2[0]["이미지"],
            "상품명": name,
            "내 판매가": my_price,
            "시장가(중앙)": int(median([p["최저가"] for p in step2])),
            "시장 범위": f"{int(min(p['최저가'] for p in step2)):,}~{int(max(p['최저가'] for p in step2)):,}원",
            "vs시장": _calc_vs_market(my_price, int(median([p["최저가"] for p in step2]))),
            "권장 판매가": f"{int(median([p['최저가'] for p in step2]) * 0.97)}~{int(median([p['최저가'] for p in step2]) * 1.03)}원",
            "매칭": len(step2),
            "단계": "표준",
            "AI 진단": _diagnose_market(int(my_price), int(median([p["최저가"] for p in step2]))),
            "비교 기준 상품": step2[0]["상품명"][:40] + ("..." if len(step2[0]["상품명"]) > 40 else ""),
            "판매처": step2[0]["판매처"],
            "[링크]": step2[0]["링크"],
        }

    # 6. Step 3: 완화 (치명적 제외만)
    step3 = [p for p in parsed
             if not any(ex in p["상품명"] for ex in PRICING_EXCLUDE_HARD)]
    
    if len(step3) >= 2:
        step3.sort(key=lambda x: -x["match_score"])
        return {
            "[이미지]": step3[0]["이미지"],
            "상품명": name,
            "내 판매가": my_price,
            "시장가(중앙)": int(median([p["최저가"] for p in step3])),
            "시장 범위": f"{int(min(p['최저가'] for p in step3)):,}~{int(max(p['최저가'] for p in step3)):,}원",
            "vs시장": _calc_vs_market(my_price, int(median([p["최저가"] for p in step3]))),
            "권장 판매가": f"{int(median([p['최저가'] for p in step3]) * 0.97)}~{int(median([p['최저가'] for p in step3]) * 1.03)}원",
            "매칭": len(step3),
            "단계": "완화",
            "AI 진단": _diagnose_market(int(my_price), int(median([p["최저가"] for p in step3]))),
            "비교 기준 상품": step3[0]["상품명"][:40] + ("..." if len(step3[0]["상품명"]) > 40 else ""),
            "판매처": step3[0]["판매처"],
            "[링크]": step3[0]["링크"],
        }

    # 7. Step 4: 폴백 (필터 없음)
    parsed.sort(key=lambda x: -x["match_score"])
    if parsed:
        best = parsed[0]
        return {
            "[이미지]": best["이미지"],
            "상품명": name,
            "내 판매가": my_price,
            "시장가(중앙)": int(best["최저가"]),
            "시장 범위": f"{int(min(p['최저가'] for p in parsed)):,}~{int(max(p['최저가'] for p in parsed)):,}원",
            "vs시장": _calc_vs_market(my_price, int(best["최저가"])),
            "권장 판매가": f"{int(best['최저가'] * 0.97)}~{int(best['최저가'] * 1.03)}원",
            "매칭": len(parsed),
            "단계": "폴백",
            "AI 진단": "⚠️ 저매칭 검색 - 상품명 철자 확인 권장",
            "비교 기준 상품": best["상품명"][:40] + ("..." if len(best["상품명"]) > 40 else ""),
            "판매처": best["판매처"],
            "[링크]": best["링크"],
        }

    return {"[이미지]": "", "상품명": name, "내 판매가": my_price,
            "시장가(중앙)": 0, "시장 범위": "-", "vs시장": "-",
            "권장 판매가": "-", "매칭": 0, "단계": "폴백",
            "AI 진단": "❌ 매칭 불가능", "비교 기준 상품": "-", "판매처": "-", "[링크]": ""}


def _calc_vs_market(my_price: int, market_price: int) -> str:
    """시장가 대비 현 판매가 차이 계산"""
    if not market_price or market_price == 0:
        return "-"
    diff_pct = ((my_price - market_price) / market_price) * 100
    return f"{diff_pct:+.1f}%"


def _diagnose_market(my_price: int, market_price: int) -> str:
    """시장가 대비 진단"""
    if not market_price or market_price == 0:
        return "❌ 시장가 없음"
    diff_pct = ((my_price - market_price) / market_price) * 100
    if diff_pct > 15:
        return f"🔴 과다고평가 ({diff_pct:+.1f}%) · 인하 검토"
    elif diff_pct > 7:
        return f"🟠 고평가 ({diff_pct:+.1f}%) · 프로모션 고려"
    elif diff_pct >= -7:
        return f"🟢 적정 ({diff_pct:+.1f}%) · 유지"
    elif diff_pct >= -15:
        return f"🔵 상향여력 ({diff_pct:+.1f}%) · 소폭 인상 검토"
    else:
        return f"🟣 과도저평가 ({diff_pct:+.1f}%) · 인상 강력 권장"


# ============================================================
# [데이터 파싱 헤퍼]
# ============================================================

def parse_pricing_input(raw_text: str) -> list:
    """사용자 입력 텍스트에서 (상품명, 가격) 리스트 추출"""
    results = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.search(r'([\d,]+)\s*원?\s*$', line)
        if not m:
            continue
        price_str = m.group(1).replace(',', '')
        try:
            price = int(price_str)
        except ValueError:
            continue
        if price < 100:
            continue
        name = line[:m.start()].strip().rstrip(',;\t ').strip()
        if not name:
            continue
        results.append((name, price))
    return results


# ============================================================
# [메인 대시보드 UI]
# ============================================================

def main():
    st.title("📊 향상된 가격 매칭 대시보드")
    st.subheader("네이버 쇼핑 시장가 분석 및 매칭 레벨 향상 시스템")
    st.divider()

    # 사이드바 설명
    with st.sidebar:
        st.header("ℹ️ 시스템 정보")
        st.markdown("**매칭 알고리즘 향상 사항:**")
        st.markdown("- 향상된 토큰화 (숫자+단위, 한글/영문 2글자 이상)")
        st.markdown("- 이중 가중치 매칭 점수 (완전 매칭 2배, 부분 매칭 1배)")
        st.markdown("- 키워드 자동 보강 매핑 확장")
        st.markdown("- 단계별 민감도 조절 필터")
        st.markdown("- IQR 기반 안정적 시장가 산출")
        st.divider()
        st.header("📋 사용법")
        st.markdown("1. 상품명과 가격을 입력하세요")
        st.markdown("2. '프라이싱 분석 실행' 버튼 클릭")
        st.markdown("3. 매칭 단계와 시장가 결과를 확인하세요")

    # 입력 영역
    st.subheader("🔍 프라이싱 분석기")
    
    example_text = "SEE_실링팬\t99000\n포대시멘트 40kg\t9500\n석고보드 9.5T\t5200"
    
    c_in1, c_in2 = st.columns([4, 1])
    with c_in1:
        pricing_input = st.text_area(
            "조회 품목 (한 줄당 상품명+가격)", height=140, key="pricing_input",
            placeholder=f"예시:\n{example_text}"
        )
    with c_in2:
        st.write("")
        st.write("")
        use_example = st.button("📋 예시값으로 실행", width='stretch')
        run_pricing = st.button("🔍 프라이싱 분석 실행", type="primary", width='stretch')

    if use_example:
        pricing_input = example_text
        run_pricing = True

    if run_pricing and pricing_input.strip():
        parsed_items = parse_pricing_input(pricing_input)
        if not parsed_items:
            st.warning("입력 형식을 인식하지 못했습니다. 예: `상품명  99000`")
        else:
            with st.spinner(f"{len(parsed_items)}개 품목 시장가 분석 중..."):
                result_rows = []
                for name, my_price in parsed_items:
                    row = search_naver_pricing_improved(name, my_price)
                    result_rows.append(row)

            if result_rows:
                df_result = pd.DataFrame(result_rows)

                # 표시용 컬럼 순서
                col_order = [
                    "[이미지]", "상품명", "내 판매가", "시장가(중앙)", "시장 범위",
                    "vs시장", "권장 판매가", "매칭", "단계",
                    "AI 진단", "비교 기준 상품", "판매처", "[링크]"
                ]
                df_display = df_result[[c for c in col_order if c in df_result.columns]]

                st.dataframe(
                    df_display,
                    width='stretch',
                    hide_index=True,
                    column_config={
                        "[이미지]": st.column_config.ImageColumn("[이미지]", width="small"),
                        "[링크]": st.column_config.LinkColumn("[링크]", display_text="이동"),
                        "내 판매가": st.column_config.NumberColumn("내 판매가", format="%d원"),
                        "시장가(중앙)": st.column_config.NumberColumn("시장가(중앙)", format="%d원"),
                        "권장 판매가": st.column_config.TextColumn("권장 판매가", width="medium"),
                        "vs시장": st.column_config.TextColumn("vs시장", width="small"),
                        "매칭": st.column_config.NumberColumn("매칭", format="%d건"),
                    }
                )

                # 엑셀 다운로드 (이미지/링크 컬럼 제외)
                df_excel = df_result.drop(columns=["[이미지]", "[링크]"], errors="ignore")
                output = io.BytesIO()
                with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                    df_excel.to_excel(writer, index=False, sheet_name='프라이싱분석')
                st.download_button(
                    label="📥 엑셀 다운로드",
                    data=output.getvalue(),
                    file_name=f"프라이싱분석_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )

                with st.expander("📖 분석 기준 · 진단 단계 안내"):
                    st.markdown("**AI 진단 5단계**")
                    st.markdown("- 🔴 과다고평가 (시장 대비 +15% 초과) → 즉시 인하 검토")
                    st.markdown("- 🟠 고평가 (+7~15%) → 프로모션 등 인하 고려")
                    st.markdown("- 🟢 적정 (±7% 이내) → 현 가격 유지")
                    st.markdown("- 🔵 상향여력 (-7~-15%) → 소폭 인상 여력")
                    st.markdown("- 🟣 과도저평가 (-15% 초과) → 인상 강력 권장")
                    st.markdown("")
                    st.markdown("**검색 단계(자동 완화 전략)**")
                    st.markdown("- `정밀`: 제외키워드 + 가격대 0.3~3.0배 + IQR 이상치 제거 (기본)")
                    st.markdown("- `표준`: 가격대 0.25~5.0배 (매칭 부족 시)")
                    st.markdown("- `완화`: 치명적 제외만(중고/리퍼/샘플/파손)")
                    st.markdown("- `폴백`: 필터 없이 상위 매칭 상품 (그래도 매칭 안 될 때)")
                    st.markdown("")
                    st.markdown("**검색어 자동 보강**: '실링팬' 같은 애매한 용어는 '실링팬 천장형 인테리어' 등으로 자동 확장")

    # 하단: 참조 데이터 현황
    st.divider()
    st.subheader("📁 참조 데이터 현황 (C:\\crawler 폴더)")
    
    col1, col2, col3 = st.columns(3)
    with col1:
        st.info("naver_price_crawler.py\n- 토큰 기반 매칭\n- IQR 시장가 산출\n- 엑셀 출력 지원")
    with col2:
        st.info("analysis_data.json\n- 월별 매출 분석\n- 계절성 및 이벤트 데이터\n- 마진율 통계")
    with col3:
        st.info("wire_price_history.csv\n- 시계열 가격 히스토리\n- 간단 가격 추이 확인")

    # 푸터
    st.caption(f"🕐 업데이트: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | 가격 매칭 대시보드 v2.0 (매칭 레벨 상승)")


if __name__ == "__main__":
    main()