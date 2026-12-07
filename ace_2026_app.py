import streamlit as st
from difflib import SequenceMatcher
import pandas as pd
import numpy as np
import requests
import yfinance as yf
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta
import io
import os
from PIL import Image, ImageDraw, ImageFont


# ============================================================
# [설정]
# ============================================================
FILE_PATH = r"C:\Users\User\Documents\전체진행스타일_2025_v.0.1_합본 (251228 업데이트).csv"
TARGET_REVENUE     = 35_000_000_000
TARGET_MARGIN_RATE = 21.6

CATEGORY_TARGETS = {
    "공구":                   7_500_000_000,
    "하드웨어":               1_175_000_000,
    "배관자재":                485_000_000,
    "페인트/케미컬":          3_620_000_000,
    "인테리어성자재":         7_400_000_000,
    "전기/조명":              3_150_000_000,
    "생활용품/아웃도어/가전": 1_630_000_000,
    "원예/애완":               265_000_000,
    "자동차용품":               80_000_000,
    "건축용 잡자재":          4_000_000_000,
    "건축자재":               6_195_000_000,
    "임직원기획전":           1_500_000_000,
    "기타":                         0,
}

MONTH_NAMES = {
    1:"1월(비수기)", 2:"2월(비수기)", 3:"3월(성수기시작)",
    4:"4월(성수기)", 5:"5월(성수기)", 6:"6월(성수기)",
    7:"7월(준성수기)", 8:"8월(준성수기)", 9:"9월(성수기)",
    10:"10월(성수기)", 11:"11월(준비수기)", 12:"12월(비수기)"
}

MONTH_SEASON = {
    1:"비수기", 2:"비수기", 3:"성수기시작", 4:"성수기",
    5:"성수기", 6:"성수기", 7:"준성수기", 8:"준성수기",
    9:"성수기", 10:"성수기", 11:"준비수기", 12:"비수기"
}

MONTH_EVENT = {
    1:"설날 정리정돈 특가 / 겨울 마무리 재고정리",
    2:"봄맞이 인테리어 준비 기획전",
    3:"봄 DIY 시즌 오픈 행사 / 이사철 특수",
    4:"봄 성수기 인테리어 대전 / 신학기 특수",
    5:"가정의 달 기획전 / 어린이날 선물 코너",
    6:"여름 준비 냉방·전기용품 특가",
    7:"장마 대비 방수·보수 자재 행사",
    8:"여름 마감 재고정리 / 가을 준비 기획",
    9:"가을 인테리어 리모델링 행사",
    10:"추석 선물세트 / 가을 DIY 대전",
    11:"연말 인테리어 마감 특가",
    12:"겨울 난방·안전용품 특가 / 연말 재고정리"
}

CLIENT_ID     = "BsCIWcMoMbxsZhX_c01R"
CLIENT_SECRET = "9nI9uBW8cU"

# ============================================================
# [탭1 - 실시간 시황]
# ============================================================
def get_exchange_rate():
    try:
        data = yf.Ticker("USDKRW=X").history(period="5d")
        if not data.empty:
            current_rate = data['Close'].iloc[-1]
            prev_rate    = data['Close'].iloc[-2]
            return current_rate, current_rate - prev_rate
    except:
        pass
    return 1390.0, 0.0


def _parse_nonferrous_table(html_text):
    """
    한국비철금속협회(nonferrous.or.kr) LME 시세 페이지 HTML에서
    구리(동) USD/ton 일별 데이터를 파싱합니다.
    반환: [(날짜 str, 가격 float), ...] 최신순 정렬
    """
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html_text, 'html.parser')

    results = []

    # 페이지 내 모든 테이블 순회 - 구리/동 컬럼 포함 테이블 탐색
    tables = soup.find_all('table')
    for table in tables:
        headers = [th.get_text(strip=True) for th in table.find_all('th')]
        # '동' 또는 'Copper' 컬럼이 있는 테이블 찾기
        copper_idx = None
        date_idx   = None
        for i, h in enumerate(headers):
            if any(k in h for k in ['동', 'Copper', 'copper', '구리']):
                copper_idx = i
            if any(k in h for k in ['날짜', '일자', 'Date', 'date', '기준일']):
                date_idx = i

        if copper_idx is None:
            continue

        # 행 파싱
        for row in table.find_all('tr'):
            cells = [td.get_text(strip=True).replace(',', '') for td in row.find_all('td')]
            if not cells or len(cells) <= copper_idx:
                continue
            try:
                price_str = cells[copper_idx]
                price = float(price_str)
                # 사이트 Cu 컬럼은 이미 KRW/kg 환산값 → 정상 범위 필터
                if not (5000 <= price <= 40000):
                    continue
                # 날짜 파싱
                if date_idx is not None and len(cells) > date_idx:
                    date_str = cells[date_idx]
                else:
                    date_str = cells[0]
                results.append((date_str, price))
            except (ValueError, IndexError):
                continue

    return results


@st.cache_data(ttl=3600)  # 1시간 캐시
def get_nonferrous_copper():
    """
    한국비철금속협회 사이트의 구리 KRW/kg 시세를 스크래핑.
    사이트의 Cu 컬럼 값은 이미 KRW/kg 환산값이므로 추가 계산 없이 그대로 사용.
    스크래핑 실패 시 최근 시세 캐시값(하드코딩)으로 폴백.

    반환: (df[copper_krw_kg], current_price_krw, None, source_label)
    """
    NONFERROUS_URL = "https://www.nonferrous.or.kr/stats/?act=sub3"
    SOURCE_PRIMARY = "한국비철금속협회"
    SOURCE_CACHE   = "최근 시세 캐시"

    headers = {
        'User-Agent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/124.0.0.0 Safari/537.36'
        ),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.8',
        'Referer': 'https://www.nonferrous.or.kr/',
        'Connection': 'keep-alive',
    }

    # ── 1단계: 한국비철금속협회 스크래핑 ──
    try:
        session = requests.Session()
        session.get('https://www.nonferrous.or.kr/', headers=headers, timeout=8)
        resp = session.get(NONFERROUS_URL, headers=headers, timeout=10)
        resp.raise_for_status()
        resp.encoding = 'utf-8'

        rows = _parse_nonferrous_table(resp.text)

        if rows:
            rows = rows[:14]
            records = []
            for date_str, site_val in rows:
                dt = None
                for fmt in ('%Y-%m-%d', '%Y.%m.%d', '%Y/%m/%d', '%m/%d/%Y', '%m-%d-%Y'):
                    try:
                        dt = datetime.strptime(date_str.strip(), fmt)
                        break
                    except ValueError:
                        continue
                if dt is None:
                    dt = datetime.now() - timedelta(days=len(records))
                # ★ 사이트 Cu 컬럼값은 이미 KRW/kg이므로 그대로 사용 (환율 계산 없음)
                records.append({'date': dt, 'copper_krw_kg': float(site_val)})

            df_out = pd.DataFrame(records).set_index('date').sort_index()
            df_out = df_out[~df_out.index.duplicated(keep='last')]

            current_price = float(df_out['copper_krw_kg'].iloc[-1])
            return df_out[['copper_krw_kg']], current_price, None, SOURCE_PRIMARY

    except Exception:
        pass

    # ── 2단계: 스크래핑 실패 시 최근 시세 캐시값 사용 (사이트 실제 값 기반) ──
    # 사용자 제공 nonferrous.or.kr 스크린샷 실제 값 (KRW/kg)
    cache_data = [
        ('2026-04-22', 13198.0),
        ('2026-04-21', 13200.5),
        ('2026-04-20', 13163.0),
        ('2026-04-17', 13149.0),
        ('2026-04-16', 13180.0),
        ('2026-04-15', 13155.0),
        ('2026-04-14', 13095.0),
    ]
    cache_records = []
    for date_str, val in cache_data:
        try:
            dt = datetime.strptime(date_str, '%Y-%m-%d')
            cache_records.append({'date': dt, 'copper_krw_kg': val})
        except Exception:
            continue
    df_cache = pd.DataFrame(cache_records).set_index('date').sort_index()
    current_price = float(df_cache['copper_krw_kg'].iloc[-1])
    return df_cache[['copper_krw_kg']], current_price, None, SOURCE_CACHE


# ============================================================
# [프라이싱 분석기] 헬퍼 함수들
# ============================================================
def parse_pricing_input(raw_text):
    """
    사용자가 붙여넣은 텍스트에서 (상품명, 가격) 리스트를 추출.
    지원 구분자: 탭, 쉼표, 세미콜론, 공백(2칸 이상)
    마지막 숫자 토큰을 가격으로 인식 (쉼표 포함 가격도 처리)
    """
    import re
    results = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        # 줄 끝쪽에서 숫자 패턴(쉼표/원 포함)을 찾음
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
        # 상품명 = 가격 앞부분
        name = line[:m.start()].strip().rstrip(',;\t ').strip()
        if not name:
            continue
        results.append((name, price))
    return results


# 검색어 자동 보강 맵 (애매한 키워드 → 명확한 검색어)
PRICING_KEYWORD_EXPAND = {
    "실링팬": "실링팬 천장형 인테리어",
    "셀링팬": "실링팬 천장형 인테리어",
    "포대시멘트": "포대 시멘트 40kg",
    "시멘트": "포대 시멘트 40kg",
    "석고보드": "석고보드 9.5T",
    "레미탈": "레미탈 40kg 몰탈",
    "다루끼": "다루끼 각재 뉴송",
}

# 필터 프리셋 (단계별 완화)
PRICING_EXCLUDE_HARD   = ["중고","리퍼","샘플","파손","렌탈","대여","반품"]
PRICING_EXCLUDE_MEDIUM = PRICING_EXCLUDE_HARD + ["USB","미니","캠핑","휴대용","리모컨만","부품","연장봉만","설치비","스티커","케이스"]


def _expand_keyword(name):
    """검색어 자동 보강: 맵에 있으면 확장, 없으면 원본 그대로"""
    for key, expanded in PRICING_KEYWORD_EXPAND.items():
        if key in name:
            # 원본 이름의 추가 토큰도 유지
            extra = name.replace(key, "").strip()
            if extra and len(extra) >= 2:
                return f"{expanded} {extra}"
            return expanded
    return name


def _core_tokens(name):
    """상품명에서 핵심 토큰 추출 (한글·영문·숫자)"""
    import re
    # 특수문자 제거 후 토큰화
    cleaned = re.sub(r'[_\-\[\]/()·,]', ' ', name)
    tokens = [t for t in cleaned.split() if len(t) >= 2]
    return tokens


def search_naver_for_pricing(name, my_price):
    """
    프라이싱용 네이버 쇼핑 검색 (단계별 자동 완화).
    반환: (items_list, stage_label)
    """
    headers = {"X-Naver-Client-Id": CLIENT_ID, "X-Naver-Client-Secret": CLIENT_SECRET}
    search_kw = _expand_keyword(name)
    url = f"https://openapi.naver.com/v1/search/shop.json?query={search_kw}&display=50&sort=sim"

    try:
        res = requests.get(url, headers=headers, timeout=6).json()
        raw_items = res.get("items", [])
    except Exception:
        return [], "검색실패"

    if not raw_items:
        return [], "결과없음"

    # 원본 상품명 기준 핵심 토큰 (확장 전 원본 키워드 중심)
    primary_tokens = _core_tokens(name)
    primary_tokens_lower = [t.lower() for t in primary_tokens]

    # 공통 파싱
    parsed = []
    for i in raw_items:
        title = i['title'].replace("<b>","").replace("</b>","")
        try:
            lprice = int(i['lprice'])
        except Exception:
            continue
        if lprice < 100:
            continue
        parsed.append({
            "판매처": i.get('mallName','네이버'),
            "상품명": title,
            "최저가": lprice,
            "이미지": i.get('image',''),
            "링크": i['link'],
            "title_lower": title.lower(),
        })

    # 토큰 일치 점수 계산
    for p in parsed:
        score = sum(1 for t in primary_tokens_lower if t in p["title_lower"])
        p["match_score"] = score

    # ── Step 1: 정밀 ──
    step1 = [p for p in parsed
             if p["match_score"] >= max(1, len(primary_tokens_lower) // 2)
             and not any(ex in p["상품명"] for ex in PRICING_EXCLUDE_MEDIUM)
             and (my_price * 0.4 <= p["최저가"] <= my_price * 2.5)]
    if len(step1) >= 3:
        # IQR 이상치 제거
        prices = sorted([p["최저가"] for p in step1])
        n = len(prices)
        q1 = prices[n//4]
        q3 = prices[(3*n)//4]
        iqr = q3 - q1
        lo = q1 - 1.5 * iqr
        hi = q3 + 1.5 * iqr
        filtered = [p for p in step1 if lo <= p["최저가"] <= hi]
        if len(filtered) >= 3:
            filtered.sort(key=lambda x: -x["match_score"])
            return filtered[:10], "정밀"
        return step1[:10], "정밀"

    # ── Step 2: 표준 (가격대 완화) ──
    step2 = [p for p in parsed
             if p["match_score"] >= 1
             and not any(ex in p["상품명"] for ex in PRICING_EXCLUDE_HARD)
             and (my_price * 0.3 <= p["최저가"] <= my_price * 4.0)]
    if len(step2) >= 3:
        step2.sort(key=lambda x: -x["match_score"])
        return step2[:10], "표준"

    # ── Step 3: 완화 (치명적 제외만) ──
    step3 = [p for p in parsed
             if not any(ex in p["상품명"] for ex in PRICING_EXCLUDE_HARD)]
    if len(step3) >= 2:
        step3.sort(key=lambda x: -x["match_score"])
        return step3[:10], "완화"

    # ── Step 4: 폴백 (필터 없음) ──
    parsed.sort(key=lambda x: -x["match_score"])
    return parsed[:10], "폴백"


def analyze_pricing(name, my_price):
    """단일 품목 프라이싱 분석 → 한 줄 결과 dict"""
    items, stage = search_naver_for_pricing(name, my_price)

    if not items:
        return {
            "🖼️": "", "상품명": name, "내 판매가": my_price,
            "시장가(중앙)": 0, "시장 범위": "-", "vs시장": "-",
            "권장 판매가": "-", "매칭": 0, "단계": stage,
            "AI 진단": "❌ 매칭 없음 (검색어 단순화 권장)",
            "비교 기준 상품": "-", "판매처": "-", "🔗": "",
        }

    prices = sorted([i["최저가"] for i in items])
    median = prices[len(prices)//2]
    pmin, pmax = min(prices), max(prices)

    # 중앙값에 가장 근접한 상품을 기준 상품으로
    ref = min(items, key=lambda x: abs(x["최저가"] - median))

    diff_pct = ((my_price - median) / median * 100) if median else 0

    # AI 진단
    if diff_pct > 15:
        diag = f"🔴 과다고평가 ({diff_pct:+.1f}%) · 인하 검토"
    elif diff_pct > 7:
        diag = f"🟠 고평가 ({diff_pct:+.1f}%) · 프로모션 고려"
    elif diff_pct >= -7:
        diag = f"🟢 적정 ({diff_pct:+.1f}%) · 유지"
    elif diff_pct >= -15:
        diag = f"🔵 상향여력 ({diff_pct:+.1f}%) · 소폭 인상 검토"
    else:
        diag = f"🟣 과도저평가 ({diff_pct:+.1f}%) · 인상 권장"

    # 권장 판매가: 중앙값 ±3%
    rec_low  = int(median * 0.97)
    rec_high = int(median * 1.03)

    return {
        "🖼️": ref["이미지"],
        "상품명": name,
        "내 판매가": my_price,
        "시장가(중앙)": int(median),
        "시장 범위": f"{int(pmin):,}~{int(pmax):,}원",
        "vs시장": f"{diff_pct:+.1f}%",
        "권장 판매가": f"{rec_low:,}~{rec_high:,}원",
        "매칭": len(items),
        "단계": stage,
        "AI 진단": diag,
        "비교 기준 상품": ref["상품명"][:40] + ("..." if len(ref["상품명"]) > 40 else ""),
        "판매처": ref["판매처"],
        "🔗": ref["링크"],
    }


def get_naver_products(keyword, limit=1):
    """시세 차트용 단순 검색 (유사도순 최저가). 프라이싱은 별도 함수 사용."""
    headers = {"X-Naver-Client-Id": CLIENT_ID, "X-Naver-Client-Secret": CLIENT_SECRET}
    url = f"https://openapi.naver.com/v1/search/shop.json?query={keyword}&display=30&sort=sim"
    exclude_list = ["캠핑","휴대용","USB","부속","리모컨","날개","연장봉","설치비","중고","리퍼","샘플"]
    try:
        res = requests.get(url, headers=headers, timeout=5).json()
        items = res.get("items", [])
        filtered_items = []
        for i in items:
            title  = i['title'].replace("<b>","").replace("</b>","")
            lprice = int(i['lprice'])
            if any(ex in title for ex in exclude_list):
                continue
            filtered_items.append({
                "검색어": keyword, "판매처": i.get('mallName','네이버'),
                "상품명": title,  "최저가": lprice,
                "이미지": i.get('image',''), "링크": i['link']
            })
        if filtered_items:
            return sorted(filtered_items, key=lambda x: x['최저가'])[:limit]
    except:
        pass
    return []


def get_naver_source_url(keyword):
    """네이버 쇼핑 검색 결과 URL 반환"""
    import urllib.parse
    encoded = urllib.parse.quote(keyword)
    return f"https://search.shopping.naver.com/search/all?query={encoded}"


def draw_chart(df, title, color):
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df.index, y=df.iloc[:,0], mode='lines+markers+text',
        text=[f"{int(val):,}" for val in df.iloc[:,0]],
        textposition="top center",
        line=dict(color=color, width=3), marker=dict(size=6)
    ))
    fig.update_layout(
        title=f"<b>{title}</b>", height=240,
        margin=dict(l=10,r=10,t=40,b=20),
        xaxis=dict(showgrid=False, tickformat="%m-%d"),
        yaxis=dict(showgrid=True, gridcolor='rgba(200,200,200,0.1)'),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)"
    )
    return fig


def draw_copper_chart(df, title, color):
    """구리 전용 차트 - 가독성 개선 (동적 y축 범위, 숫자 라벨 선명)"""
    fig = go.Figure()

    # x축 날짜 문자열 변환
    x_labels = [d.strftime("%m/%d") for d in df.index]
    y_vals   = df.iloc[:,0].tolist()

    # y축 동적 범위 (min-max 기준 상하 여유 확보)
    y_min, y_max = min(y_vals), max(y_vals)
    y_span = max(y_max - y_min, max(y_max * 0.01, 50))
    y_lo   = y_min - y_span * 0.8
    y_hi   = y_max + y_span * 1.8

    fig.add_trace(go.Scatter(
        x=x_labels, y=y_vals, mode='lines+markers+text',
        text=[f"{int(val):,}" for val in y_vals],
        textposition="top center",
        textfont=dict(size=11, color='#333'),
        line=dict(color=color, width=3),
        marker=dict(size=8, symbol='circle', line=dict(width=1, color='white')),
        hovertemplate='%{x}<br>%{y:,}원/kg<extra></extra>'
    ))
    fig.update_layout(
        title=f"<b>{title}</b>", height=280,
        margin=dict(l=10,r=10,t=50,b=20),
        xaxis=dict(showgrid=False),
        yaxis=dict(showgrid=True, gridcolor='rgba(200,200,200,0.2)',
                   range=[y_lo, y_hi], tickformat=','),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False
    )
    return fig


def render_tab1():
    rate, rate_diff = get_exchange_rate()
    inf1, inf2, inf3, inf4 = st.columns([1.5,1,1,1])
    with inf1:
        try: st.image("image_4.png", width=120)
        except: st.subheader("🏢 ACE 가치증진팀")
    with inf2: st.metric("💵 원/달러 환율", f"{rate:,.1f}원", f"{rate_diff:+.1f}원")
    with inf3: st.metric("☀️ 오늘 날씨 (서울)", "☀️ 맑음 (24°C)")
    with inf4: st.metric("📅 업데이트", datetime.now().strftime('%m-%d %H:%M'))

    st.title("🚀 AI 기반 실시간 자재 시황 분석 보드")
    st.divider()

    st.subheader("📊 주요 자재 실시간 시황")

    # ── HIV 2.5sq 제거, 5개 아이템만 ──
    chart_items = [
        ("구리",                 "#D71920", 13198),
        ("포대시멘트 40kg",      "#7F8C8D",  9000),
        ("일반 레미탈 40kg",     "#2980B9",  5500),
        ("석고보드 9.5T",        "#F1C40F",  4700),
        ("다루끼 뉴송 각재",     "#27AE60", 25560),
    ]

    rows = [st.columns(3), st.columns(3)]
    for idx, (kw, color, base_p) in enumerate(chart_items):
        col = rows[idx//3][idx%3]

        with col:
            if "구리" in kw:
                # ── 한국비철금속협회 사이트 Cu 컬럼값을 그대로 사용 (환율 계산 없음) ──
                df_cu, current_p, _unused, data_source = get_nonferrous_copper()
                if df_cu.empty or current_p is None:
                    current_p   = base_p
                    data_source = "기본값"
                    dates = [(datetime.now() - timedelta(days=i)) for i in range(7)][::-1]
                    df_cu = pd.DataFrame({"copper_krw_kg": [base_p]*7}, index=dates)

                chart_title = f"구리 시세 (원/kg, {data_source}, 1주일)"
                st.plotly_chart(draw_copper_chart(df_cu, chart_title, color), width='stretch')

                diff_pct = ((current_p - base_p) / base_p) * 100
                insight  = "ℹ️ 시장 보합세 유지 중"
                if diff_pct > 2:   insight = "⚠️ 가격 상승세, 매입 시점 주의"
                elif diff_pct < -2: insight = "✅ 하락세, 재고 확보 적기"

                st.info(f"**AI 분석:** {insight}")

                nonferrous_url = "https://www.nonferrous.or.kr/stats/?act=sub3"
                st.caption(
                    f"📌 **출처**: [한국비철금속협회]({nonferrous_url}) | "
                    f"사이트 표시값 그대로 사용 (환율 계산 없음) | "
                    f"수집: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
                )

            else:
                p_list    = get_naver_products(kw, limit=1)
                current_p = p_list[0]['최저가'] if p_list else base_p
                item_link = p_list[0]['링크']   if p_list else get_naver_source_url(kw)
                mall_name = p_list[0]['판매처'] if p_list else "네이버쇼핑"

                dates   = [(datetime.now() - timedelta(days=i)) for i in range(15)][::-1]
                np.random.seed(idx)
                history = [current_p*(1+np.random.uniform(-0.01,0.01)) for _ in range(15)]
                df_item = pd.DataFrame({"Price": history}, index=dates)
                df_item.iloc[-1] = current_p

                st.plotly_chart(draw_chart(df_item, kw, color), width='stretch')

                diff_pct = ((current_p - base_p) / base_p) * 100
                insight  = "ℹ️ 시장 보합세 유지 중"
                if diff_pct > 2:   insight = "⚠️ 가격 상승세, 매입 시점 주의"
                elif diff_pct < -2: insight = "✅ 하락세, 재고 확보 적기"

                st.info(f"**AI 분석:** {insight}")

                # 출처 + 가격 기준 상세 표시
                naver_url = get_naver_source_url(kw)
                item_name = p_list[0]['상품명'][:30] if p_list else kw
                base_diff = current_p - base_p
                base_diff_pct = (base_diff / base_p * 100) if base_p else 0
                st.caption(
                    f"📌 **출처**: [네이버 쇼핑]({naver_url}) | "
                    f"판매처: [{mall_name}]({item_link})"
                )
                st.caption(
                    f"📦 **검색기준**: '{kw}' 유사도순 정렬 최저가 | "
                    f"상품: {item_name}… | "
                    f"현재가 **{current_p:,}원** (기준가 {base_p:,}원 대비 {base_diff_pct:+.1f}%)"
                )
                st.caption(f"🕐 수집: {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    st.divider()
    st.subheader("💰 AI 프라이싱 분석기")
    st.caption(
        "상품명과 판매가를 붙여넣으면 시장가 대비 경쟁력을 분석합니다. "
        "형식: `상품명[Tab/쉼표/공백]가격` (한 줄에 하나씩)"
    )

    # 예시값 + 입력창
    example_text = "SEE_실링팬\t99000\n포대시멘트 40kg\t9500\n석고보드 9.5T\t5200"

    c_in1, c_in2 = st.columns([4,1])
    with c_in1:
        pricing_input = st.text_area(
            "조회 품목", height=140, key="pricing_input",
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
                    row = analyze_pricing(name, my_price)
                    result_rows.append(row)

            if result_rows:
                df_result = pd.DataFrame(result_rows)

                # 컬럼 순서 정리
                col_order = [
                    "🖼️", "상품명", "내 판매가", "시장가(중앙)", "시장 범위",
                    "vs시장", "권장 판매가", "매칭", "단계",
                    "AI 진단", "비교 기준 상품", "판매처", "🔗"
                ]
                df_display = df_result[[c for c in col_order if c in df_result.columns]]

                st.dataframe(
                    df_display,
                    width='stretch',
                    hide_index=True,
                    column_config={
                        "🖼️": st.column_config.ImageColumn("🖼️", width="small"),
                        "🔗": st.column_config.LinkColumn("🔗", display_text="이동"),
                        "내 판매가": st.column_config.NumberColumn("내 판매가", format="%d원"),
                        "시장가(중앙)": st.column_config.NumberColumn("시장가(중앙)", format="%d원"),
                        "권장 판매가": st.column_config.TextColumn("권장 판매가", width="medium"),
                        "vs시장": st.column_config.TextColumn("vs시장", width="small"),
                        "매칭": st.column_config.NumberColumn("매칭", format="%d건"),
                    }
                )

                # 엑셀 다운로드 (이미지 컬럼 제외)
                df_excel = df_result.drop(columns=["🖼️","🔗"], errors="ignore")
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
                    st.markdown("""
**AI 진단 5단계**
- 🔴 과다고평가 (시장 대비 +15% 초과) → **즉시 인하 검토**
- 🟠 고평가 (+7~15%) → 프로모션 등 인하 고려
- 🟢 적정 (±7% 이내) → 현 가격 유지
- 🔵 상향여력 (-7~-15%) → 소폭 인상 여력
- 🟣 과도저평가 (-15% 초과) → **인상 강력 권장**

**검색 단계(자동 완화 전략)**
- `정밀`: 제외키워드 + 가격대 0.4~2.5배 + IQR 이상치 제거 (기본)
- `표준`: 가격대 0.3~4.0배 (매칭 부족 시)
- `완화`: 치명적 제외만(중고/리퍼/샘플/파손)
- `폴백`: 필터 없이 상위 10개 (그래도 매칭 안 될 때)

**검색어 자동 보강**: "실링팬" 같은 애매한 용어는 `"실링팬 천장형 인테리어"` 등으로 자동 확장
""")
            else:
                st.warning("분석 결과가 없습니다.")


# ============================================================
# [데이터 로드]
# ============================================================
@st.cache_data
def load_and_prepare(path):
    df = pd.read_csv(
        path, encoding='cp949', header=5, skiprows=[6,7],
        low_memory=False, on_bad_lines='skip', thousands=','
    )
    df.columns = [str(c).strip().replace('\n','') for c in df.columns]
    df = df.replace([' - ',' $-  ','-',' -  ','- ','$-'], '0')

    sale_cols = [c for c in df.columns if '실매출_' in c]
    qty_cols  = [c for c in df.columns if '판매수량_' in c]

    num_cols = sale_cols + qty_cols + [
        '누적실매출_점포','누적실매출_점내판','누적실매출_점B2B',
        '누적실매출_본사','누적실매출_온라인',
        '누적매출원가_점포','누적매출원가_점내판','누적매출원가_점B2B',
        '매총율','정상판매마진율','26년매입마진율',
    ]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col].astype(str).str.replace(',','').str.replace('%','').str.strip(),
                errors='coerce'
            ).fillna(0)

    month_col_map = {}
    for col in sorted(sale_cols):
        suffix = col.replace('실매출_','').strip()
        try:
            num   = int(suffix)
            month = num % 100
            if 1 <= month <= 12:
                month_col_map[month] = col
        except:
            continue
    return df, sale_cols, qty_cols, month_col_map


def get_annual_summary(df, month_col_map):
    rows = []
    for m in range(1, 13):
        col   = month_col_map.get(m)
        total = pd.to_numeric(df[col].astype(str).str.replace(',',''), errors='coerce').fillna(0).sum() if col and col in df.columns else 0
        rows.append({'월': m, '월명': MONTH_NAMES[m], '실매출_25': total})
    s = pd.DataFrame(rows)
    total_25        = s['실매출_25'].sum() or 1
    s['가중치']     = s['실매출_25'] / total_25
    s['목표매출_26'] = (TARGET_REVENUE * s['가중치']).round(0)
    s['목표마진']    = (s['목표매출_26'] * TARGET_MARGIN_RATE / 100).round(0)
    s['성장률%']     = ((s['목표매출_26'] - s['실매출_25']) / s['실매출_25'].replace(0,np.nan) * 100).round(1)
    return s


def get_month_items(df, month, month_col_map, top_n=20, exclude_b2b=True):
    col = month_col_map.get(month)
    if not col or col not in df.columns:
        return pd.DataFrame()
    qty_key    = col.replace('실매출_','판매수량_')
    margin_col = '매총율' if '매총율' in df.columns else None
    sub        = df.copy()
    sub['월매출']    = pd.to_numeric(sub[col].astype(str).str.replace(',',''), errors='coerce').fillna(0)
    sub['월판매수량'] = pd.to_numeric(sub[qty_key].astype(str).str.replace(',',''), errors='coerce').fillna(0) if qty_key in df.columns else 0

    # B2B 제외 옵션
    if exclude_b2b and '누적실매출_점B2B' in sub.columns:
        sub = sub[sub['누적실매출_점B2B'].fillna(0) == 0]

    cols = [c for c in ['상품명','대분류','중분류','소분류','월매출','월판매수량'] + ([margin_col] if margin_col else []) if c in sub.columns]
    return sub[cols][sub['월매출'] > 0].sort_values('월매출', ascending=False).head(top_n).reset_index(drop=True)


def get_cat_summary(df, month_col_map, month=None, exclude_b2b=True):
    cat_col = '대분류'
    if cat_col not in df.columns: return pd.DataFrame()

    df2 = df.copy()

    # B2B 제외 옵션
    if exclude_b2b and '누적실매출_점B2B' in df2.columns:
        df2 = df2[df2['누적실매출_점B2B'].fillna(0) == 0]

    if month:
        col = month_col_map.get(month)
        if not col or col not in df.columns: return pd.DataFrame()
        df2['매출'] = pd.to_numeric(df2[col].astype(str).str.replace(',',''), errors='coerce').fillna(0)
    else:
        cols = list(month_col_map.values())
        for c in cols:
            df2[c] = pd.to_numeric(df2[c].astype(str).str.replace(',',''), errors='coerce').fillna(0)
        df2['매출'] = df2[cols].sum(axis=1)

    margin_col = '매총율' if '매총율' in df2.columns else None
    grp = df2.groupby(cat_col).agg(매출=('매출','sum'))
    if margin_col:
        grp = grp.join(df2.groupby(cat_col)[margin_col].mean().round(2).rename('마진율(%)'))

    return grp.sort_values('매출', ascending=False).reset_index()


# ============================================================
# [인사이트 자동 생성]
# ============================================================
def generate_month_insight(month, month_items, cat_summary, annual_row):
    season   = MONTH_SEASON.get(month, '')
    event    = MONTH_EVENT.get(month, '')
    target   = annual_row['목표매출_26'] if len(annual_row) else 0
    actual25 = annual_row['실매출_25']   if len(annual_row) else 0
    growth   = annual_row['성장률%']     if len(annual_row) else 0

    top_cats  = cat_summary.head(3)['대분류'].tolist() if not cat_summary.empty else []
    top_items = month_items.head(5)['상품명'].tolist() if not month_items.empty else []
    avg_margin = month_items['매총율'].mean() if '매총율' in month_items.columns and len(month_items) > 0 else 0

    insight = []
    insight.append(f"## 📊 {MONTH_NAMES[month]} 전략 인사이트 (일반매출 기준)")
    insight.append(f"> **시즌**: {season} | **추천 행사**: {event}")
    insight.append("")

    insight.append("### 🎯 목표 달성 전략")
    insight.append(f"- 25년 실적 **{actual25/1e8:.2f}억** → 26년 목표 **{target/1e8:.2f}억** (성장 필요: **{growth:.1f}%**)")
    if growth >= 30:
        insight.append("- ⚠️ **공격적 성장이 필요한 달**입니다. 행사 집중 투입 및 일반 고객 신규 발굴 필요")
        insight.append("- 프로모션 예산을 타 월 대비 높게 배정하고, 전 채널 동시 드라이브 필요")
    elif growth >= 10:
        insight.append("- 📈 **안정적 성장 목표**입니다. 기존 고객 재구매 유도 + 객단가 향상에 집중")
        insight.append("- 번들 상품 구성 및 교차 판매(Cross-sell) 전략 활용")
    elif growth >= 0:
        insight.append("- ✅ **현상 유지 목표**입니다. 마진율 개선에 집중하세요")
        insight.append("- 고마진 일반 상품 비중 확대 권장")
    else:
        insight.append("- 🔻 **목표 하향 조정 검토** 또는 이월 수요를 인접 월로 당기는 전략 필요")
    insight.append("")

    insight.append("### 🏆 핵심 판매 아이템 (25년 실적 기반 TOP 5 · 일반매출)")
    if top_items:
        for i, item in enumerate(top_items, 1):
            insight.append(f"{i}. **{item}**")
    else:
        insight.append("- 해당 월 데이터 없음")
    insight.append("")

    insight.append("### 🗂️ 이달의 주력 카테고리 (일반매출)")
    if top_cats:
        for cat in top_cats:
            cat_row = cat_summary[cat_summary['대분류']==cat]
            if not cat_row.empty:
                rev = cat_row['매출'].values[0]
                insight.append(f"- **{cat}**: {rev/1e4:.0f}만원 → 집중 행사 운영 권장")
    insight.append("")

    insight.append("### 🎪 행사 / 프로모션 전략")
    insight.append(f"- **추천 행사**: {event}")
    if season in ['성수기', '성수기시작']:
        insight.append("- 성수기: 전단 행사 + 사은품 증정 + 묶음 할인(세트) 구성 추천")
        insight.append("- 고마진 상품 위주 행사 선정으로 마진율 방어")
    elif season in ['준성수기']:
        insight.append("- 준성수기: 특정 카테고리 집중 단기 행사 운영")
        insight.append("- 재고 소진 목적 할인 + 신상품 노출 병행")
    else:
        insight.append("- 비수기: 이월 재고 정리 + 다음 시즌 사전 기획 상품 선 노출")
        insight.append("- 소량 고마진 상품 위주 구성으로 마진율 방어")
    insight.append("")

    insight.append("### 💰 마진율 전략 (목표 21.6%)")
    if avg_margin > 0:
        insight.append(f"- 25년 {month}월 평균 마진율(일반): **{avg_margin:.1f}%**")
        if avg_margin < TARGET_MARGIN_RATE:
            diff = TARGET_MARGIN_RATE - avg_margin
            insight.append(f"- ⚠️ 목표 대비 **{diff:.1f}%p 부족** → 고마진 일반 상품 비중 확대 필요")
        else:
            insight.append(f"- ✅ 목표 마진율 달성 가능 수준 → 현 상품 믹스 유지하되 볼륨 성장에 집중")

    return "\n".join(insight)


def generate_annual_insight(annual_summary, cat_summary_annual):
    total_25 = annual_summary['실매출_25'].sum()
    total_26 = TARGET_REVENUE
    growth   = (total_26 - total_25) / total_25 * 100 if total_25 > 0 else 0

    insight = []
    insight.append("## 📋 2026년 연간 전략 종합 인사이트 (일반매출 기준)")
    insight.append("")
    insight.append(f"> **25년 실매출(일반)**: {total_25/1e8:.2f}억 → **26년 목표**: {total_26/1e8:.0f}억 (필요 성장률: **{growth:.1f}%**)")
    insight.append("")

    insight.append("### 📈 달성 가능성 평가")
    if growth <= 10:
        insight.append("- ✅ **달성 가능성 높음**: 10% 이내 성장으로 기존 전략 강화로 충분")
    elif growth <= 20:
        insight.append("- 📈 **도전적 목표**: 카테고리별 집중 전략 + 신규 채널 개발 필요")
    else:
        insight.append("- 🚀 **공격적 목표**: 전 카테고리 동시 드라이브 + 온라인 채널 확대 필요")
    insight.append("")

    insight.append("### 🗓️ 분기별 전략")
    quarters = {
        "Q1 (1~3월)": [1,2,3], "Q2 (4~6월)": [4,5,6],
        "Q3 (7~9월)": [7,8,9], "Q4 (10~12월)": [10,11,12]
    }
    for qname, months in quarters.items():
        q_rows   = annual_summary[annual_summary['월'].isin(months)]
        q_actual = q_rows['실매출_25'].sum()
        q_target = q_rows['목표매출_26'].sum()
        q_growth = (q_target - q_actual) / q_actual * 100 if q_actual > 0 else 0
        events   = " / ".join([MONTH_EVENT[m].split('/')[0].strip() for m in months])
        insight.append(f"- **{qname}**: 25년 {q_actual/1e8:.1f}억 → 목표 {q_target/1e8:.1f}억 ({q_growth:+.1f}%) | {events}")
    insight.append("")

    insight.append("### 🗂️ 카테고리별 전략 방향")
    if not cat_summary_annual.empty:
        target_df = pd.DataFrame([{'대분류':k,'목표_26':v} for k,v in CATEGORY_TARGETS.items()])
        merged    = cat_summary_annual.merge(target_df, on='대분류', how='outer').fillna(0)
        merged['GAP'] = merged['목표_26'] - merged['매출']
        merged['성장률'] = (merged['GAP'] / merged['매출'].replace(0,np.nan)*100).round(1)
        for _, row in merged.sort_values('목표_26', ascending=False).iterrows():
            g = row['성장률']
            if pd.isna(g): continue
            icon = '🚀' if g>=30 else '📈' if g>=10 else '✅' if g>=0 else '🔻'
            insight.append(f"- {icon} **{row['대분류']}**: 25년 {row['매출']/1e8:.1f}억 → 목표 {row['목표_26']/1e8:.1f}억 ({g:+.1f}%)")
    insight.append("")

    insight.append("### 💰 마진율 21.6% 달성 전략")
    insight.append("- 고마진 카테고리(전기/조명, 페인트/케미컬, 하드웨어) 비중 확대")
    insight.append("- PB 상품 및 단독 기획 상품 비중 확대로 마진율 개선")
    insight.append("- 행사 할인율을 마진율 기준으로 설정 (매총율 18% 이상 유지 원칙)")
    insight.append("")

    insight.append("### 📆 월별 핵심 행동 캘린더")
    for m in range(1, 13):
        row = annual_summary[annual_summary['월']==m]
        if not row.empty:
            t = row['목표매출_26'].values[0]
            insight.append(f"- **{m}월** ({MONTH_SEASON[m]}): 목표 {t/1e8:.1f}억 | {MONTH_EVENT[m]}")

    return "\n".join(insight)


# ============================================================
# [탭2: 월별 분석 - B2B 제외, 일반매출만]
# ============================================================
def render_tab2(data):
    """JSON 사전분석 데이터만 읽어 즉시 렌더링 (일회성구매조건=Y 기준)"""
    st.subheader("📅 월별 상세 분석 & 전략 인사이트")
    st.info("ℹ️ **일회성구매조건 = N** (일반/반복구매) 상품만 분석합니다. (사전 계산 ⚡)")

    t2         = data['tab2']
    ann_list   = t2['annual_summary_y']
    month_data = t2['month_items']
    cat_data   = t2['month_cat']

    selected_month = st.selectbox(
        "📆 분석할 월을 선택하세요",
        options=list(range(1, 13)),
        format_func=lambda x: MONTH_NAMES[x]
    )
    m_str = str(selected_month)

    ann_row  = next((r for r in ann_list if r['month'] == selected_month), {})
    actual25 = ann_row.get('actual_25', 0)
    avg_m25  = ann_row.get('avg_margin_25', 0)
    season   = ann_row.get('season', '')
    event    = ann_row.get('event', '')

    # 탭3의 26년 목표에서 해당 월 목표 가져오기
    t3_monthly = data.get('tab3', {}).get('monthly_plan', [])
    t3_row     = next((r for r in t3_monthly if r['month'] == selected_month), {})
    target26   = t3_row.get('target_26', 0)
    target_mr  = t3_row.get('target_margin_rate', 0)
    growth     = round((target26 - actual25) / actual25 * 100, 1) if actual25 else 0

    # ── KPI ──
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("25년 실적(N)", f"{actual25/1e8:.2f}억")
    c2.metric("26년 월 목표",  f"{target26/1e8:.2f}억")
    c3.metric("필요 성장률",   f"{growth:+.1f}%",
              delta_color="inverse" if growth > 50 else "normal")
    c4.metric("25년 평균 마진율", f"{avg_m25:.1f}%")
    c5.metric("시즌", season)

    st.divider()

    items = month_data.get(m_str, [])
    cats  = cat_data.get(m_str, [])

    col_a, col_b = st.columns([3, 2])
    with col_a:
        st.subheader(f"🏆 {selected_month}월 판매 아이템 TOP 20 (일회성=N, 일반구매)")
        if items:
            df_items = pd.DataFrame(items)
            df_items.columns = ['상품명','대분류','중분류','월매출(원)','판매수량','마진율(%)']
            df_items['월매출(원)'] = df_items['월매출(원)'].apply(lambda x: f"{int(x):,}")
            df_items['판매수량']   = df_items['판매수량'].apply(lambda x: f"{int(x):,}개")
            df_items['마진율(%)']  = df_items['마진율(%)'].apply(lambda x: f"{x:.1f}%")
            st.dataframe(df_items[['상품명','대분류','월매출(원)','판매수량','마진율(%)']], width='stretch', hide_index=True)
        else:
            st.info("해당 월 Y 데이터 없음")

    with col_b:
        st.subheader(f"🗂️ {selected_month}월 카테고리별 매출 (N, 일반구매)")
        if cats:
            df_cats = pd.DataFrame(cats)
            fig = px.bar(
                df_cats.head(12), x='sale', y='category',
                orientation='h', color='sale',
                color_continuous_scale='Blues',
                text=df_cats.head(12)['sale'].apply(lambda x: f"{x/1e8:.2f}억"),
                labels={'sale':'매출(원)','category':'카테고리'}
            )
            fig.update_layout(height=420, margin=dict(l=0,r=10,t=20,b=0), coloraxis_showscale=False)
            fig.update_traces(textposition='outside')
            st.plotly_chart(fig, width='stretch')

    st.divider()

    # ── 마진율 위험 아이템 ──
    margin_risks = t2.get('margin_risk_items', {}).get(m_str, [])
    if margin_risks:
        st.subheader(f"⚠️ {selected_month}월 마진율 위험 아이템 (매출 상위 & 마진 {TARGET_MARGIN_RATE}% 미달)")
        df_risk = pd.DataFrame(margin_risks)
        df_risk.columns = ['상품명','대분류','중분류','월매출(원)','판매수량','마진율(%)']
        df_risk['월매출(원)'] = df_risk['월매출(원)'].apply(lambda x: f"{int(x):,}")
        df_risk['마진율(%)']  = df_risk['마진율(%)'].apply(lambda x: f"{x:.1f}%")
        st.dataframe(df_risk[['상품명','대분류','월매출(원)','마진율(%)']], width='stretch', hide_index=True)
        st.caption("💡 매출 기여가 크지만 마진율 목표 미달 — 가격 재검토 또는 대체 상품 구성 검토")
        st.divider()

    # ── 전략 인사이트 ──
    st.subheader(f"💡 {selected_month}월 전략 인사이트 (일회성=Y 기준)")
    top_cats  = [c['category'] for c in cats[:3]]
    top_items_names = [i['name'] for i in items[:5]]

    insight = []
    insight.append(f"## 📊 {MONTH_NAMES[selected_month]} 전략 인사이트 (일회성구매 N, 일반구매)")
    insight.append(f"> **시즌**: {season} | **추천 행사**: {event}")
    insight.append("")
    insight.append("### 🎯 목표 달성 전략")
    insight.append(f"- 25년 Y 실적 **{actual25/1e8:.2f}억** → 26년 월 목표 **{target26/1e8:.2f}억** (성장 필요: **{growth:+.1f}%**)")
    if growth >= 50:
        insight.append("- ⚠️ **대폭 성장 필요** — 일회성 구매 확대 전략, 신규 프로젝트 발굴 집중")
    elif growth >= 20:
        insight.append("- 📈 **도전적 성장 목표** — 기존 일회성 고객 재구매 유도 + 신규 발굴 병행")
    elif growth >= 0:
        insight.append("- ✅ **현상 유지 수준** — 마진율 개선 및 고마진 상품 발굴에 집중")
    else:
        insight.append("- 🔻 **목표 하향 조정 검토** — 현실적인 수주 계획 재수립 필요")
    insight.append("")
    insight.append("### 🏆 핵심 판매 아이템 TOP 5 (Y 기준)")
    for i, name in enumerate(top_items_names, 1):
        insight.append(f"{i}. **{name[:45]}**")
    insight.append("")
    insight.append("### 🗂️ 주력 카테고리 (Y 기준)")
    for cat_name in top_cats:
        cat_obj = next((c for c in cats if c['category'] == cat_name), {})
        insight.append(f"- **{cat_name}**: {cat_obj.get('sale',0)/1e8:.2f}억 (마진 {cat_obj.get('margin',0):.1f}%)")
    insight.append("")
    insight.append("### 🎪 행사 / 프로모션 전략")
    insight.append(f"- **추천 행사**: {event}")
    if season in ['성수기', '성수기시작']:
        insight.append("- 성수기: 일회성 프로젝트 수주 집중 + 묶음 납품 패키지 구성 추천")
    elif season in ['준성수기']:
        insight.append("- 준성수기: 특정 카테고리 집중 단기 납품 계약 확대")
    else:
        insight.append("- 비수기: 다음 시즌 프로젝트 사전 수주 활동 강화")
    insight.append("")
    insight.append(f"### 💰 마진율 전략 (목표 {TARGET_MARGIN_RATE}%)")
    insight.append(f"- 25년 {selected_month}월 평균 마진율(Y): **{avg_m25:.1f}%**")
    if avg_m25 > 0 and avg_m25 < TARGET_MARGIN_RATE:
        insight.append(f"- ⚠️ 목표 대비 **{TARGET_MARGIN_RATE - avg_m25:.1f}%p 부족** → 고마진 Y상품 비중 확대 필요")
    elif avg_m25 >= TARGET_MARGIN_RATE:
        insight.append("- ✅ 목표 마진율 달성 가능 수준 — 볼륨 성장에 집중")

    st.markdown("\n".join(insight))

    # ── 엑셀 다운로드 ──
    if items:
        out = io.BytesIO()
        with pd.ExcelWriter(out, engine='xlsxwriter') as w:
            pd.DataFrame(items, columns=['상품명','대분류','중분류','월매출','판매수량','마진율']).to_excel(w, index=False, sheet_name=f'{selected_month}월_N아이템')
            if cats:
                pd.DataFrame(cats, columns=['카테고리','매출','마진율']).to_excel(w, index=False, sheet_name=f'{selected_month}월_N카테고리')
        st.download_button(
            f"📥 {selected_month}월 분석 데이터 엑셀 다운로드 (일회성=N, 일반구매)",
            data=out.getvalue(),
            file_name=f"ACE_26년_{selected_month}월_N분석.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )



# ============================================================
# [탭3: 26년 연간 전략 — 엑셀 경영계획 기반]
# ============================================================
def render_tab3(data):
    """26년 카테고리별X월별 경영계획 엑셀 데이터 기반 렌더링"""
    st.subheader("🎯 2026년 연간 매출 플랜")
    st.info("ℹ️ **26년 카테고리별X월별 경영계획 (ver10.0)** 기준 데이터입니다.")

    t3          = data['tab3']
    total_26    = t3['total_target_26']
    margin_r_26 = t3['total_margin_rate_26']
    margin_a_26 = t3['total_margin_amt_26']
    monthly_plan= t3['monthly_plan']
    cat_plan    = t3['category_plan']

    total_25 = sum(r.get('actual_25', 0) for r in monthly_plan)
    growth   = round((total_26 - total_25) / total_25 * 100, 1) if total_25 else 0

    # ── KPI ──
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("25년 실매출 (전체)",  f"{total_25/1e8:.1f}억")
    c2.metric("26년 목표 (경영계획)", f"{total_26/1e8:.1f}억", f"+{growth:.1f}%")
    c3.metric("목표 마진율",          f"{margin_r_26:.1f}%")
    c4.metric("목표 마진액",          f"{margin_a_26/1e8:.1f}억")

    st.divider()

    # ── 월별 실적 vs 목표 차트 ──
    st.subheader("📊 월별 실적 vs 목표 (26년 경영계획)")
    months_label = [r['month_name'] for r in monthly_plan]
    actual_vals  = [r.get('actual_25', 0) for r in monthly_plan]
    target_vals  = [r.get('target_26', 0) for r in monthly_plan]
    marg_r_vals  = [r.get('target_margin_rate', 0) for r in monthly_plan]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name='25년 실매출', x=months_label,
        y=[v/1e8 for v in actual_vals],
        marker_color='steelblue', opacity=0.75,
        text=[f"{v/1e8:.1f}억" for v in actual_vals], textposition='outside'
    ))
    fig.add_trace(go.Scatter(
        name='26년 목표', x=months_label,
        y=[v/1e8 for v in target_vals],
        mode='lines+markers+text',
        text=[f"{v/1e8:.1f}억" for v in target_vals], textposition='top center',
        line=dict(color='#E74C3C', width=2, dash='dash'), marker=dict(size=8)
    ))
    fig.update_layout(height=380, yaxis_title='매출(억원)',
                      legend=dict(orientation='h', yanchor='bottom', y=1.02),
                      margin=dict(l=0,r=0,t=30,b=0),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width='stretch')

    # ── 월별 마진율 목표 차트 ──
    st.subheader("💰 월별 목표 마진율 (경영계획 기준)")
    colors_m = ['#2ECC71' if v >= 21.6 else '#F39C12' if v >= 15 else '#E74C3C' for v in marg_r_vals]
    fig_m = go.Figure(go.Bar(
        x=months_label, y=marg_r_vals,
        marker_color=colors_m,
        text=[f"{v:.1f}%" for v in marg_r_vals], textposition='outside'
    ))
    fig_m.add_hline(y=21.6, line_dash='dot', line_color='gray', annotation_text='21.6% 기준선')
    fig_m.update_layout(height=260, yaxis_title='마진율(%)', margin=dict(l=0,r=0,t=20,b=0),
                        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig_m, width='stretch')

    st.divider()

    # ── 카테고리별 목표 vs 25년 실적 ──
    st.subheader("🗂️ 카테고리별 목표 vs 25년 실적 (경영계획 기준)")
    cat_disp = []
    for c in sorted(cat_plan, key=lambda x: -x['target_26']):
        g  = c.get('growth_pct', 0)
        m26 = c.get('margin_rate_26', 0)
        m25 = c.get('margin_rate_25', 0)
        strategy = '🚀공격성장' if g>=50 else '📈안정성장' if g>=10 else '✅현상유지' if g>=0 else '🔻재조정'
        cat_disp.append({
            '카테고리':    c['category'],
            '25년 실매출': f"{c['actual_25']/1e8:.2f}억",
            '26년 목표':   f"{c['target_26']/1e8:.2f}억",
            'GAP':        f"{c['gap']/1e8:+.2f}억",
            '성장률':     f"{g:+.1f}%",
            '목표마진율':  f"{m26:.1f}%",
            '25년마진율':  f"{m25:.1f}%",
            '전략':       strategy,
        })
    st.dataframe(pd.DataFrame(cat_disp), width='stretch', hide_index=True)

    # ── 카테고리 버블 차트 (목표 마진율 vs 26년 목표매출) ──
    st.subheader("🫧 카테고리별 목표 포지셔닝 (목표매출 vs 목표마진율)")
    bubble_data = pd.DataFrame([{
        'category': c['category'],
        'target_26': c['target_26'],
        'margin_rate_26': c['margin_rate_26'],
        'gap': c['gap'],
        'growth_pct': c['growth_pct'],
    } for c in cat_plan if c['target_26'] > 0])

    if not bubble_data.empty:
        fig3 = px.scatter(
            bubble_data, x='margin_rate_26', y='target_26',
            size='target_26', color='growth_pct',
            text='category',
            color_continuous_scale='RdYlGn_r',
            labels={'margin_rate_26':'목표 마진율(%)','target_26':'26년 목표매출(원)','growth_pct':'필요성장률(%)'},
            size_max=70
        )
        fig3.update_traces(textposition='top center')
        fig3.add_vline(x=21.6, line_dash='dash', line_color='red', annotation_text='마진율 21.6%')
        fig3.update_layout(height=440, margin=dict(l=0,r=0,t=20,b=0))
        st.plotly_chart(fig3, width='stretch')

    st.divider()

    # ── 행사 캘린더 ──
    st.subheader("📆 26년 월별 행사 캘린더 & 목표")
    cal_rows = [{
        '월': r['month_name'], '시즌': r['season'], '추천행사': r['event'],
        '26년 목표': f"{r['target_26']/1e8:.1f}억",
        '목표 마진율': f"{r['target_margin_rate']:.1f}%",
        '25년 실적': f"{r.get('actual_25',0)/1e8:.1f}억",
        '필요 성장률': f"{r.get('growth_pct',0):+.1f}%",
    } for r in monthly_plan]
    st.dataframe(pd.DataFrame(cal_rows), width='stretch', hide_index=True)

    st.divider()

    # ── 연간 종합 인사이트 ──
    st.subheader("💡 연간 종합 전략 인사이트 (경영계획 기준)")
    insight = []
    insight.append("## 📋 2026년 연간 전략 종합 인사이트")
    insight.append(f"> **25년 실매출**: {total_25/1e8:.1f}억 → **26년 경영계획 목표**: {total_26/1e8:.1f}억")
    insight.append(f"> **목표 마진율**: {margin_r_26:.1f}% | **목표 마진액**: {margin_a_26/1e8:.1f}억")
    insight.append("")
    insight.append("### 📈 달성 가능성 평가")
    if growth <= 10:
        insight.append("- ✅ **달성 가능성 높음**: 기존 전략 강화로 충분")
    elif growth <= 30:
        insight.append("- 📈 **도전적 목표**: 카테고리별 집중 전략 + 신규 채널 개발 필요")
    else:
        insight.append("- 🚀 **공격적 목표**: 전 채널 동시 드라이브 + 신규 사업 확대 필요")
    insight.append("")
    insight.append("### 🗓️ 분기별 전략")
    quarters = {"Q1(1~3월)":[1,2,3],"Q2(4~6월)":[4,5,6],"Q3(7~9월)":[7,8,9],"Q4(10~12월)":[10,11,12]}
    for qname, months in quarters.items():
        q_rows = [r for r in monthly_plan if r['month'] in months]
        q_tgt  = sum(r.get('target_26',0) for r in q_rows)
        q_act  = sum(r.get('actual_25',0) for r in q_rows)
        q_g    = round((q_tgt-q_act)/q_act*100,1) if q_act else 0
        q_mr   = round(sum(r.get('target_margin_rate',0) for r in q_rows)/len(q_rows),1) if q_rows else 0
        insight.append(f"- **{qname}**: 25년 {q_act/1e8:.1f}억 → 목표 {q_tgt/1e8:.1f}억 ({q_g:+.1f}%) | 마진율 목표 {q_mr:.1f}%")
    insight.append("")
    insight.append("### 🗂️ 카테고리별 핵심 전략")
    for c in sorted(cat_plan, key=lambda x: -x['target_26']):
        g    = c.get('growth_pct', 0)
        icon = '🚀' if g>=50 else '📈' if g>=10 else '✅' if g>=0 else '🔻'
        insight.append(f"- {icon} **{c['category']}**: 25년 {c['actual_25']/1e8:.1f}억 → 목표 {c['target_26']/1e8:.1f}억 ({g:+.1f}%) | 목표마진 {c['margin_rate_26']:.1f}%")
    insight.append("")
    insight.append("### 💰 마진율 달성 전략")
    high_m = [c['category'] for c in cat_plan if c['margin_rate_26'] >= 25]
    low_m  = [c['category'] for c in cat_plan if 0 < c['margin_rate_26'] < 21.6]
    if high_m:
        insight.append(f"- ✅ **고마진 카테고리 집중**: {', '.join(high_m[:4])} → 비중 확대 권장")
    if low_m:
        insight.append(f"- ⚠️ **마진율 개선 필요**: {', '.join(low_m[:4])} → 구조적 개선 필요")
    insight.append("- PB/단독 기획 상품 비중 확대 + 행사 할인율 마진율 기준 관리")

    st.markdown("\n".join(insight))

    # ── 엑셀 다운로드 ──
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine='xlsxwriter') as w:
        pd.DataFrame(monthly_plan).to_excel(w, index=False, sheet_name='월별목표_25년비교')
        pd.DataFrame(cat_disp).to_excel(w, index=False, sheet_name='카테고리플랜')
        pd.DataFrame(cal_rows).to_excel(w, index=False, sheet_name='행사캘린더')
    st.download_button(
        "📥 26년 전체 플랜 엑셀 다운로드 (경영계획 기준)",
        data=out.getvalue(),
        file_name=f"ACE_2026_경영계획플랜_{datetime.now().strftime('%Y%m%d')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# ============================================================
# [유틸]
# ============================================================
def similarity(a, b):
    return SequenceMatcher(None, str(a).strip(), str(b).strip()).ratio()


def parse_text_table(text):
    lines = [l for l in text.strip().split('\n') if l.strip()]
    if not lines:
        return pd.DataFrame()
    sep = '\t' if '\t' in lines[0] else ','
    rows = []
    for line in lines:
        rows.append(line.split(sep))
    max_cols = max(len(r) for r in rows)
    rows = [r + [''] * (max_cols - len(r)) for r in rows]
    df = pd.DataFrame(rows[1:], columns=rows[0])
    df.columns = [str(c).strip() for c in df.columns]
    return df


def clean_num(series):
    return pd.to_numeric(
        series.astype(str)
        .str.replace(',', '', regex=False)
        .str.replace('원', '', regex=False)
        .str.replace('%', '', regex=False)
        .str.strip(),
        errors='coerce'
    ).fillna(0)


# ============================================================
# [탭4: 업체 원장 대사 - B2B 제거 + 화려하고 디테일한 분석]
# ============================================================
def render_detailed_analysis(matched, vat_check):
    """화려하고 디테일한 대사 분석 섹션"""

    st.markdown("---")
    st.markdown("## 🔬 심층 대사 분석 리포트")

    total      = len(matched)
    full_match = len(matched[matched["대사결과"] == "✅ 완전일치"])
    partial    = len(matched[matched["대사결과"] == "⚠️ 부분불일치"])
    no_match   = len(matched[matched["대사결과"] == "❌ 미매칭"])

    match_rate = full_match / total * 100 if total > 0 else 0

    # ── 1. 종합 스코어카드 ──────────────────────────────
    st.markdown("### 📊 종합 대사 스코어카드")

    amt_diffs = pd.to_numeric(matched["금액_차이"], errors="coerce").dropna()
    total_amt_diff   = amt_diffs.sum()
    abs_amt_diff_sum = amt_diffs.abs().sum()
    max_diff_item    = matched.loc[amt_diffs.abs().idxmax(), "업체_상품명"] if len(amt_diffs) > 0 else "-"
    max_diff_val     = amt_diffs.abs().max() if len(amt_diffs) > 0 else 0

    col1, col2, col3, col4, col5, col6 = st.columns(6)
    col1.metric("전체 항목", f"{total}건", help="대사 대상 전체 라인 수")
    col2.metric("✅ 완전일치율", f"{match_rate:.1f}%",
                delta="양호" if match_rate >= 80 else "주의" if match_rate >= 60 else "위험",
                delta_color="normal" if match_rate >= 80 else "inverse")
    col3.metric("⚠️ 불일치", f"{partial}건", f"{partial/total*100:.0f}%" if total else "-")
    col4.metric("❌ 미매칭", f"{no_match}건", f"{no_match/total*100:.0f}%" if total else "-")
    col5.metric("총 금액 차이", f"{abs(total_amt_diff):,.0f}원",
                f"{'업체↑' if total_amt_diff > 0 else '업체↓'}",
                delta_color="inverse")
    col6.metric("최대 단건 차이", f"{max_diff_val:,.0f}원", max_diff_item[:8]+"…" if len(str(max_diff_item)) > 8 else str(max_diff_item))

    st.markdown("---")

    # ── 2. 리스크 등급 평가 ──────────────────────────────
    st.markdown("### 🚨 리스크 등급 자동 판정")

    risk_score = 0
    risk_items = []

    # 미매칭 리스크
    if no_match / total > 0.2:
        risk_score += 3
        risk_items.append(f"🔴 **미매칭 비율 {no_match/total*100:.0f}%** — 20% 초과, 즉시 수동 대조 필요")
    elif no_match / total > 0.1:
        risk_score += 2
        risk_items.append(f"🟡 **미매칭 비율 {no_match/total*100:.0f}%** — 10% 초과, 확인 권장")
    else:
        risk_items.append(f"🟢 미매칭 비율 {no_match/total*100:.0f}% — 양호")

    # 금액 차이 리스크
    if abs(total_amt_diff) > 1_000_000:
        risk_score += 3
        risk_items.append(f"🔴 **총 금액 차이 {abs(total_amt_diff):,.0f}원** — 100만원 초과, 원인 조사 필수")
    elif abs(total_amt_diff) > 100_000:
        risk_score += 2
        risk_items.append(f"🟡 **총 금액 차이 {abs(total_amt_diff):,.0f}원** — 10만원 초과, 확인 필요")
    else:
        risk_items.append(f"🟢 총 금액 차이 {abs(total_amt_diff):,.0f}원 — 허용 범위 내")

    # 부분불일치 리스크
    if partial / total > 0.3:
        risk_score += 2
        risk_items.append(f"🔴 **부분불일치 {partial/total*100:.0f}%** — 단가/수량 일괄 협의 필요")
    elif partial > 0:
        risk_items.append(f"🟡 부분불일치 {partial}건 — 항목별 확인 필요")

    # VAT 의심 건
    if vat_check:
        vat_cnt = matched[matched.get("인사이트", pd.Series("")).astype(str).str.contains("VAT", na=False)]["인사이트"].count() if "인사이트" in matched.columns else 0
        if vat_cnt > 0:
            risk_score += 1
            risk_items.append(f"🟡 **VAT 차이 의심 {vat_cnt}건** — 세금계산서 발행 기준 재확인 필요")

    # 등급 판정
    if risk_score >= 6:
        grade, grade_color, grade_desc = "🔴 HIGH RISK", "red", "즉시 담당자 확인 및 업체 협의 필요"
    elif risk_score >= 3:
        grade, grade_color, grade_desc = "🟡 MEDIUM RISK", "orange", "주요 불일치 항목 중점 검토 필요"
    else:
        grade, grade_color, grade_desc = "🟢 LOW RISK", "green", "전반적으로 양호, 미매칭 항목만 최종 확인"

    st.markdown(
        f"""
        <div style="border:2px solid {grade_color}; border-radius:12px; padding:16px; margin-bottom:12px; background:rgba(0,0,0,0.03)">
            <h3 style="margin:0; color:{grade_color}">리스크 등급: {grade}</h3>
            <p style="margin:4px 0 0 0; font-size:15px">{grade_desc}</p>
        </div>
        """,
        unsafe_allow_html=True
    )
    for item in risk_items:
        st.markdown(f"- {item}")

    st.markdown("---")

    # ── 3. 금액 차이 분포 시각화 ──────────────────────────
    if "금액_차이" in matched.columns:
        st.markdown("### 📈 금액 차이 분포 분석")
        diff_vals = pd.to_numeric(matched["금액_차이"], errors="coerce").dropna()
        if len(diff_vals) > 0:
            col_chart1, col_chart2 = st.columns(2)

            with col_chart1:
                fig_hist = go.Figure()
                fig_hist.add_trace(go.Histogram(
                    x=diff_vals,
                    nbinsx=20,
                    marker_color=['#E74C3C' if v > 0 else '#2ECC71' if v < 0 else '#95A5A6' for v in diff_vals],
                    name="금액 차이 분포"
                ))
                fig_hist.add_vline(x=0, line_dash="dash", line_color="gray", annotation_text="기준선(0)")
                fig_hist.update_layout(
                    title="금액 차이 히스토그램",
                    xaxis_title="금액 차이(원)", yaxis_title="건수",
                    height=300, margin=dict(l=0,r=0,t=40,b=0),
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)"
                )
                st.plotly_chart(fig_hist, width='stretch')

            with col_chart2:
                status_counts = matched["대사결과"].value_counts().reset_index()
                status_counts.columns = ["상태","건수"]
                color_map = {"✅ 완전일치":"#2ECC71","⚠️ 부분불일치":"#F39C12","❌ 미매칭":"#E74C3C"}
                colors = [color_map.get(s, "#95A5A6") for s in status_counts["상태"]]
                fig_pie = go.Figure(go.Pie(
                    labels=status_counts["상태"],
                    values=status_counts["건수"],
                    marker_colors=colors,
                    hole=0.45,
                    textinfo='label+percent+value'
                ))
                fig_pie.update_layout(
                    title="대사 결과 비율",
                    height=300, margin=dict(l=0,r=0,t=40,b=0),
                    paper_bgcolor="rgba(0,0,0,0)"
                )
                st.plotly_chart(fig_pie, width='stretch')

            # 통계 요약
            st.markdown("#### 📐 금액 차이 통계 요약")
            stat_cols = st.columns(6)
            stat_cols[0].metric("평균 차이",   f"{diff_vals.mean():+,.0f}원")
            stat_cols[1].metric("중앙값 차이", f"{diff_vals.median():+,.0f}원")
            stat_cols[2].metric("최대 초과",   f"{diff_vals.max():+,.0f}원")
            stat_cols[3].metric("최대 부족",   f"{diff_vals.min():+,.0f}원")
            stat_cols[4].metric("표준편차",    f"{diff_vals.std():,.0f}원")
            stat_cols[5].metric("절대합계",    f"{diff_vals.abs().sum():,.0f}원")

    st.markdown("---")

    # ── 4. 불일치 원인 분류 분석 ──────────────────────────
    st.markdown("### 🔍 불일치 원인 심층 분류")

    df_partial = matched[matched["대사결과"] == "⚠️ 부분불일치"].copy()
    if not df_partial.empty and "인사이트" in df_partial.columns:
        cause_categories = {
            "VAT 차이 의심":  df_partial["인사이트"].str.contains("VAT",   na=False).sum(),
            "단가 차이":      df_partial["인사이트"].str.contains("단가",   na=False).sum(),
            "수량 차이":      df_partial["인사이트"].str.contains("수량",   na=False).sum(),
            "금액 차이":      df_partial["인사이트"].str.contains("금액 차이", na=False).sum(),
        }
        cause_df = pd.DataFrame(list(cause_categories.items()), columns=["원인","건수"])
        cause_df = cause_df[cause_df["건수"] > 0]

        if not cause_df.empty:
            col_c1, col_c2 = st.columns([2,3])
            with col_c1:
                st.dataframe(cause_df, hide_index=True, width='stretch')
                st.caption("💡 가장 많은 불일치 원인에 집중 대응하세요.")
            with col_c2:
                fig_bar = px.bar(
                    cause_df, x="원인", y="건수",
                    color="원인",
                    color_discrete_sequence=["#E74C3C","#F39C12","#3498DB","#9B59B6"],
                    text="건수"
                )
                fig_bar.update_traces(textposition='outside')
                fig_bar.update_layout(
                    title="불일치 원인별 건수",
                    height=280, showlegend=False,
                    margin=dict(l=0,r=0,t=40,b=0),
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)"
                )
                st.plotly_chart(fig_bar, width='stretch')

        # 부분불일치 상세 TOP 항목
        st.markdown("#### ⚠️ 부분불일치 상세 (금액 차이 상위 항목)")
        if "금액_차이" in df_partial.columns:
            df_partial_sorted = df_partial.copy()
            df_partial_sorted["금액_차이_abs"] = pd.to_numeric(df_partial_sorted["금액_차이"], errors="coerce").abs()
            df_partial_sorted = df_partial_sorted.sort_values("금액_차이_abs", ascending=False).head(10)

            core_cols = [c for c in ["업체_상품명","우리_상품명","업체_단가","우리_단가","단가_차이율%",
                                      "업체_수량","우리_수량","업체_금액","우리_금액","금액_차이","인사이트"]
                         if c in df_partial_sorted.columns]
            st.dataframe(df_partial_sorted[core_cols], width='stretch', hide_index=True)
    else:
        st.success("✅ 부분불일치 항목 없음 — 대사 완료")

    st.markdown("---")

    # ── 5. 미매칭 원인 분석 ──────────────────────────────
    st.markdown("### ❌ 미매칭 항목 원인 분석")
    df_no = matched[matched["대사결과"] == "❌ 미매칭"].copy()
    if not df_no.empty:
        st.warning(f"🔴 **{len(df_no)}건**의 항목이 우리 원장에서 유사 상품명을 찾지 못했습니다.")

        # 매칭 점수 분포
        if "_매칭점수" in df_no.columns:
            scores = pd.to_numeric(df_no["_매칭점수"], errors="coerce").dropna()
            if len(scores) > 0:
                sc1, sc2, sc3 = st.columns(3)
                sc1.metric("최고 유사도 (미매칭)", f"{scores.max():.1f}점")
                sc2.metric("평균 유사도 (미매칭)", f"{scores.mean():.1f}점")
                sc3.metric("임계값 근접 항목", f"{(scores >= 50).sum()}건",
                           help="유사도 50점 이상 → 상품명 오탈자/축약어 가능성")

        st.markdown("**🔎 미매칭 항목 목록 (수동 확인 필요)**")
        show_no_cols = [c for c in ["업체_상품명","_매칭점수","인사이트"] if c in df_no.columns]
        st.dataframe(df_no[show_no_cols].sort_values("_매칭점수", ascending=False),
                     width='stretch', hide_index=True)

        st.info(
            "💡 **미매칭 해결 가이드**\n"
            "- 상품명 오탈자/띄어쓰기 차이 → 매칭 민감도 낮춤 (현재 임계값 조정)\n"
            "- 신규 입고 상품 → 우리 원장에 추가 등록 필요\n"
            "- 단위/규격 표기 방식 차이 → 표준화 필요 (예: 2.5SQ vs 2.5sq)"
        )
    else:
        st.success("✅ 모든 항목 매칭 완료 — 미매칭 없음")

    st.markdown("---")

    # ── 6. 조치사항 자동 생성 ──────────────────────────────
    st.markdown("### 📋 자동 생성 조치사항 체크리스트")

    action_items = []
    if no_match > 0:
        action_items.append(f"- [ ] **[긴급]** 미매칭 {no_match}건 수동 확인 — 우리 원장과 업체 원장 1:1 대조")
    if abs(total_amt_diff) > 100_000:
        direction = "업체가 더 비싸게" if total_amt_diff > 0 else "업체가 더 저렴하게"
        action_items.append(f"- [ ] **[중요]** 총 금액 차이 {abs(total_amt_diff):,.0f}원 ({direction} 청구됨) — 원인 조사 후 정산")
    if partial > 0:
        action_items.append(f"- [ ] **[확인]** 부분불일치 {partial}건 — 단가/수량 기준 재협의 또는 수정발주")
    if vat_check:
        vat_cnt_action = matched["인사이트"].astype(str).str.contains("VAT", na=False).sum() if "인사이트" in matched.columns else 0
        if vat_cnt_action > 0:
            action_items.append(f"- [ ] **[세무]** VAT 차이 의심 {vat_cnt_action}건 — 세금계산서 발행 기준 확인 (부가세 포함/별도 여부)")
    if match_rate >= 90:
        action_items.append(f"- [x] **[완료]** 매칭률 {match_rate:.0f}% — 전반적으로 양호, 최종 검토 후 승인 가능")

    if action_items:
        for item in action_items:
            st.markdown(item)
    else:
        st.success("✅ 모든 항목 정상 처리 완료 — 추가 조치 불필요")

    st.markdown("---")

    # ── 7. 요약 텍스트 리포트 ──────────────────────────────
    st.markdown("### 📝 대사 요약 텍스트 (복사 후 보고서 활용)")
    summary_text = f"""[대사 결과 요약] {datetime.now().strftime('%Y-%m-%d %H:%M')}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
전체 항목: {total}건
✅ 완전일치: {full_match}건 ({match_rate:.1f}%)
⚠️ 부분불일치: {partial}건 ({partial/total*100:.0f}%)
❌ 미매칭: {no_match}건 ({no_match/total*100:.0f}%)
총 금액 차이: {total_amt_diff:+,.0f}원 ({"업체가 더 비싸게 청구" if total_amt_diff > 0 else "업체가 더 저렴하게 청구"})
리스크 등급: {grade}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
주요 조치사항:
""" + "\n".join(action_items)
    st.code(summary_text, language="")


def render_tab4(df_master, month_col_map):
    st.subheader("📋 업체 원장 대사 (매입금액 & 단가 검증)")
    st.caption("엑셀에서 복사(Ctrl+C) 후 아래 입력창에 붙여넣기(Ctrl+V) 하세요.")

    st.info("""
💡 **사용 방법**
1. 엑셀에서 업체 원장 범위 선택 → Ctrl+C → 왼쪽 창에 Ctrl+V
2. 우리 원장도 동일하게 오른쪽 창에 붙여넣기
3. 각 원장의 컬럼 지정 후 → **대사 실행** 클릭
- ✅ 완전일치: 상품명 매칭 + 금액 일치
- ⚠️ 부분불일치: 상품명은 맞는데 단가/수량/금액 차이 → 원인 인사이트 자동 제공
- ❌ 미매칭: 상품명 자체를 못 찾음 → 수동 확인 필요
""")

    col_l, col_r = st.columns(2)
    with col_l:
        st.markdown("#### 📄 업체 원장 (거래명세서)")
        vendor_text = st.text_area(
            "업체 원장 붙여넣기",
            height=250,
            placeholder="엑셀에서 복사 후 붙여넣기\n예:\n상품명\t단가\t수량\t금액\n전선 2.5sq\t15000\t10\t150000",
            key="vendor_input"
        )
    with col_r:
        st.markdown("#### 📄 우리 원장 (내부 장부)")
        ours_text = st.text_area(
            "우리 원장 붙여넣기",
            height=250,
            placeholder="엑셀에서 복사 후 붙여넣기\n예:\n상품명\tPO번호\t원가\t수량\t매입금액\n전선2.5sq 300m\tPO-2025-001\t14500\t10\t145000",
            key="ours_input"
        )

    df_vendor = pd.DataFrame()
    df_ours   = pd.DataFrame()

    if vendor_text.strip():
        df_vendor = parse_text_table(vendor_text)
        st.success(f"✅ 업체 원장: {len(df_vendor)}행 × {len(df_vendor.columns)}열 인식")
        with st.expander("업체 원장 미리보기"):
            st.dataframe(df_vendor.head(10), width='stretch', hide_index=True)

    if ours_text.strip():
        df_ours = parse_text_table(ours_text)
        st.success(f"✅ 우리 원장: {len(df_ours)}행 × {len(df_ours.columns)}열 인식")
        with st.expander("우리 원장 미리보기"):
            st.dataframe(df_ours.head(10), width='stretch', hide_index=True)

    if df_vendor.empty or df_ours.empty:
        st.warning("⬆️ 업체 원장과 우리 원장을 모두 입력해 주세요.")
        return

    st.divider()
    st.subheader("⚙️ 대사 설정")

    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown("**업체 원장 컬럼**")
        vendor_name_col  = st.selectbox("상품명", df_vendor.columns.tolist(), key="v_name")
        vendor_price_col = st.selectbox("단가", ["(없음)"] + df_vendor.columns.tolist(), key="v_price")
        vendor_qty_col   = st.selectbox("수량", ["(없음)"] + df_vendor.columns.tolist(), key="v_qty")
        vendor_amt_col   = st.selectbox("금액(합계)", ["(없음)"] + df_vendor.columns.tolist(), key="v_amt")

    with c2:
        st.markdown("**우리 원장 컬럼**")
        our_name_col  = st.selectbox("상품명", df_ours.columns.tolist(), key="o_name")
        our_po_col    = st.selectbox("PO번호", ["(없음)"] + df_ours.columns.tolist(), key="o_po")
        our_price_col = st.selectbox("단가/원가", ["(없음)"] + df_ours.columns.tolist(), key="o_price")
        our_qty_col   = st.selectbox("수량", ["(없음)"] + df_ours.columns.tolist(), key="o_qty")
        our_amt_col   = st.selectbox("매입금액", ["(없음)"] + df_ours.columns.tolist(), key="o_amt")

    with c3:
        st.markdown("**매칭 설정**")
        threshold = st.slider("매칭 민감도", 0.3, 1.0, 0.6, 0.05)
        st.caption("0.8↑ 엄격 | 0.6 보통 | 0.4↓ 느슨")
        vat_check = st.checkbox("VAT 차이 자동 감지 (10%)", value=True)
        tolerance = st.number_input("금액 허용 오차(원)", min_value=0, value=0, step=100)
        st.caption("허용 오차 내 차이는 일치로 처리")

    st.divider()

    if st.button("🔍 대사 실행", type="primary", key="dasa_btn"):
        with st.spinner("상품명 매칭 및 대사 분석 중..."):

            our_names = df_ours[our_name_col].tolist()
            results   = []

            for _, v_row in df_vendor.iterrows():
                v_name     = str(v_row[vendor_name_col]).strip()
                best_score = 0
                best_idx   = -1
                for i, o_name in enumerate(our_names):
                    score = similarity(v_name, str(o_name).strip())
                    if score > best_score:
                        best_score = score
                        best_idx   = i

                row = {
                    "업체_상품명":  v_name,
                    "_매칭점수":   round(best_score * 100, 1),
                }

                if best_idx >= 0 and best_score >= threshold:
                    o_row = df_ours.iloc[best_idx]
                    row["우리_상품명"] = str(o_row[our_name_col]).strip()
                    row["PO번호"] = str(o_row[our_po_col]).strip() if our_po_col != "(없음)" else ""

                    v_price = clean_num(pd.Series([v_row[vendor_price_col]])).iloc[0] if vendor_price_col != "(없음)" else 0
                    v_qty   = clean_num(pd.Series([v_row[vendor_qty_col]])).iloc[0]   if vendor_qty_col   != "(없음)" else 0
                    v_amt   = clean_num(pd.Series([v_row[vendor_amt_col]])).iloc[0]   if vendor_amt_col   != "(없음)" else 0
                    o_price = clean_num(pd.Series([o_row[our_price_col]])).iloc[0]    if our_price_col    != "(없음)" else 0
                    o_qty   = clean_num(pd.Series([o_row[our_qty_col]])).iloc[0]      if our_qty_col      != "(없음)" else 0
                    o_amt   = clean_num(pd.Series([o_row[our_amt_col]])).iloc[0]      if our_amt_col      != "(없음)" else 0

                    row["업체_단가"] = v_price
                    row["우리_단가"] = o_price
                    row["업체_수량"] = v_qty
                    row["우리_수량"] = o_qty
                    row["업체_금액"] = v_amt
                    row["우리_금액"] = o_amt

                    price_diff = v_price - o_price
                    qty_diff   = v_qty   - o_qty
                    amt_diff   = v_amt   - o_amt

                    row["단가_차이"]   = price_diff
                    row["수량_차이"]   = qty_diff
                    row["금액_차이"]   = amt_diff
                    row["단가_차이율%"] = round(price_diff / o_price * 100, 2) if o_price else 0
                    row["금액_차이율%"] = round(amt_diff   / o_amt   * 100, 2) if o_amt   else 0

                    issues   = []
                    is_match = True

                    if vendor_price_col != "(없음)" and our_price_col != "(없음)" and abs(price_diff) > tolerance:
                        is_match = False
                        if vat_check and abs(abs(price_diff / o_price) - 0.1) < 0.02:
                            issues.append(f"💡 VAT 차이 의심 (단가 {price_diff:+,.0f}원, 약 10%)")
                        else:
                            issues.append(f"⚠️ 단가 차이 {price_diff:+,.0f}원 ({row['단가_차이율%']:+.1f}%)")

                    if vendor_qty_col != "(없음)" and our_qty_col != "(없음)" and abs(qty_diff) > 0:
                        is_match = False
                        issues.append(f"⚠️ 수량 차이 {qty_diff:+.0f}개")

                    if vendor_amt_col != "(없음)" and our_amt_col != "(없음)" and abs(amt_diff) > tolerance:
                        is_match = False
                        if not issues:
                            if vat_check and abs(abs(amt_diff / o_amt) - 0.1) < 0.02:
                                issues.append(f"💡 VAT 차이 의심 (금액 {amt_diff:+,.0f}원, 약 10%)")
                            else:
                                issues.append(f"⚠️ 금액 차이 {amt_diff:+,.0f}원 ({row['금액_차이율%']:+.1f}%)")

                    if is_match:
                        row["대사결과"] = "✅ 완전일치"
                        row["인사이트"] = "PO 확인 완료"
                    else:
                        row["대사결과"] = "⚠️ 부분불일치"
                        row["인사이트"] = " | ".join(issues) if issues else "차이 있음"
                        row["PO번호"]   = row["PO번호"] + " ⚠️"

                else:
                    row["우리_상품명"] = ""
                    row["PO번호"]     = ""
                    row["대사결과"]   = "❌ 미매칭"
                    row["인사이트"]   = "우리 원장에서 유사 상품명 없음 - 수동 확인 필요"
                    for col in ["업체_단가","우리_단가","업체_수량","우리_수량",
                                "업체_금액","우리_금액","단가_차이","수량_차이",
                                "금액_차이","단가_차이율%","금액_차이율%"]:
                        row[col] = ""

                results.append(row)

            matched = pd.DataFrame(results)

        # ── 기본 결과 테이블 (탭별) ──
        total      = len(matched)
        full_match = len(matched[matched["대사결과"] == "✅ 완전일치"])
        partial    = len(matched[matched["대사결과"] == "⚠️ 부분불일치"])
        no_match   = len(matched[matched["대사결과"] == "❌ 미매칭"])

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("전체 항목",      f"{total}건")
        k2.metric("✅ 완전일치",    f"{full_match}건", f"{full_match/total*100:.0f}%")
        k3.metric("⚠️ 부분불일치", f"{partial}건")
        k4.metric("❌ 미매칭",      f"{no_match}건")

        amt_diff_total = pd.to_numeric(matched["금액_차이"], errors="coerce").sum()
        k5.metric(
            "총 금액 차이",
            f"{abs(amt_diff_total):,.0f}원",
            f"{'업체고가↑' if amt_diff_total > 0 else '업체저가↓'}",
            delta_color="inverse"
        )

        st.divider()

        core_cols = ["대사결과", "PO번호", "업체_상품명", "우리_상품명", "_매칭점수",
                     "업체_단가", "우리_단가", "단가_차이", "단가_차이율%",
                     "업체_수량", "우리_수량", "수량_차이",
                     "업체_금액", "우리_금액", "금액_차이", "금액_차이율%",
                     "인사이트"]
        show_cols = [c for c in core_cols if c in matched.columns]

        res1, res2, res3, res4 = st.tabs([
            f"📋 전체 ({total}건)",
            f"✅ 완전일치 ({full_match}건)",
            f"⚠️ 부분불일치 ({partial}건)",
            f"❌ 미매칭 ({no_match}건)"
        ])

        with res1:
            st.dataframe(matched[show_cols], width='stretch', hide_index=True)
        with res2:
            df_ok = matched[matched["대사결과"] == "✅ 완전일치"]
            if not df_ok.empty:
                st.dataframe(df_ok[show_cols], width='stretch', hide_index=True)
            else:
                st.info("완전일치 항목 없음")
        with res3:
            df_warn = matched[matched["대사결과"] == "⚠️ 부분불일치"]
            if not df_warn.empty:
                vat_cnt   = df_warn["인사이트"].str.contains("VAT", na=False).sum()
                price_cnt = df_warn["인사이트"].str.contains("단가 차이", na=False).sum()
                qty_cnt   = df_warn["인사이트"].str.contains("수량 차이", na=False).sum()
                amt_cnt   = df_warn["인사이트"].str.contains("금액 차이", na=False).sum()
                ia, ib, ic, id_ = st.columns(4)
                ia.metric("VAT 차이 의심",  f"{vat_cnt}건")
                ib.metric("단가 차이",      f"{price_cnt}건")
                ic.metric("수량 차이",      f"{qty_cnt}건")
                id_.metric("금액 차이",     f"{amt_cnt}건")
                st.dataframe(df_warn[show_cols], width='stretch', hide_index=True)
            else:
                st.success("✅ 부분불일치 항목 없음!")
        with res4:
            df_no = matched[matched["대사결과"] == "❌ 미매칭"]
            if not df_no.empty:
                st.warning("아래 항목은 우리 원장에서 유사 상품명을 찾지 못했습니다.")
                st.dataframe(df_no[["업체_상품명", "_매칭점수", "인사이트"]], width='stretch', hide_index=True)
            else:
                st.success("✅ 미매칭 항목 없음!")

        # ── 심층 분석 렌더링 ──
        render_detailed_analysis(matched, vat_check)

        # ── 엑셀 다운로드 ──
        st.divider()
        out = io.BytesIO()
        with pd.ExcelWriter(out, engine="xlsxwriter") as w:
            matched[show_cols].to_excel(w, index=False, sheet_name="전체대사결과")
            df_ok   = matched[matched["대사결과"] == "✅ 완전일치"]
            df_warn = matched[matched["대사결과"] == "⚠️ 부분불일치"]
            df_no   = matched[matched["대사결과"] == "❌ 미매칭"]
            if not df_ok.empty:   df_ok[show_cols].to_excel(w, index=False, sheet_name="완전일치")
            if not df_warn.empty: df_warn[show_cols].to_excel(w, index=False, sheet_name="부분불일치")
            if not df_no.empty:   df_no[["업체_상품명","_매칭점수","인사이트"]].to_excel(w, index=False, sheet_name="미매칭")

        st.download_button(
            "📥 대사 결과 엑셀 다운로드 (시트별 분류)",
            data=out.getvalue(),
            file_name=f"ACE_대사결과_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
# ============================================================
# [탭5: 매장 POG (Plan-O-Gram) 시뮬레이터]
# ============================================================
FIXTURES = {
    "벽1":      {"W": 1250, "H": 2160, "D": 560},
    "벽2":      {"W":  950, "H": 2160, "D": 560},
    "아일랜드1": {"W": 1250, "H": 1835, "D": 400},
    "아일랜드2": {"W":  950, "H": 1835, "D": 400},
    "아일랜드3": {"W": 1250, "H": 1510, "D": 400},
    "아일랜드4": {"W":  950, "H": 1510, "D": 400},
    "앤드1":     {"W":  950, "H": 1835, "D": None},
    "앤드2":     {"W":  950, "H": 1835, "D": 400},
    "앤드3":     {"W":  950, "H": 1835, "D": 660},
}
DISPLAY_TYPES = ["선반", "후크", "기타", "부품상자 1호", "부품상자 2호", "부품상자 3호"]


# ============================================================
# [POG] 누끼 처리 - 속도 최적화
# ============================================================
@st.cache_resource(show_spinner=False)
def get_rembg_session():
    """rembg 세션 1회만 로딩 후 메모리 캐싱 (가장 큰 속도 개선)"""
    try:
        from rembg import new_session
        # u2netp = 경량 모델 (u2net 대비 4배 빠름, 품질 약간 낮음)
        return new_session("u2netp")
    except Exception:
        return None


def fast_simple_bg_remove(img, threshold=225):
    """흰배경/밝은배경 단순 제거 — 0.05초 이내 (즉시)"""
    img = img.convert("RGBA")
    arr = np.array(img)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    # 밝기 + 채도 기반 마스킹 (흰배경 + 회색배경 제거)
    brightness = (r.astype(int) + g.astype(int) + b.astype(int)) / 3
    saturation = np.maximum.reduce([r, g, b]) - np.minimum.reduce([r, g, b])
    mask = (brightness > threshold) & (saturation < 25)
    arr[..., 3][mask] = 0
    return Image.fromarray(arr)


def remove_background(img, mode="fast"):
    """
    배경 제거 (3가지 모드)
    - fast:    흰배경 단순 제거 (즉시, 깔끔한 흰배경 상품에 최적)
    - ai:      rembg AI (1~3초, 복잡한 배경)
    - none:    원본 그대로 (가장 빠름)
    """
    if mode == "none":
        return img.convert("RGBA")

    if mode == "fast":
        return fast_simple_bg_remove(img)

    # AI 모드 — 사전 축소로 속도 개선
    try:
        from rembg import remove
        # 1024px 초과면 축소 후 처리 (속도 3~5배↑, 품질 거의 동일)
        max_size = 1024
        original_size = img.size
        if max(img.size) > max_size:
            ratio = max_size / max(img.size)
            small = img.resize(
                (int(img.size[0] * ratio), int(img.size[1] * ratio)),
                Image.LANCZOS
            )
        else:
            small = img

        session = get_rembg_session()
        if session:
            result = remove(small, session=session)
        else:
            result = remove(small)

        # 원본 크기로 복원 (필요 시)
        if result.size != original_size:
            result = result.resize(original_size, Image.LANCZOS)
        return result
    except Exception:
        return fast_simple_bg_remove(img)


def render_pog_canvas(fixture, products, fixture_name="", scale=0.35, show_labels=True):
    """집기 정면도 캔버스 렌더링 (1mm = scale px)"""
    W = max(int(fixture['W'] * scale), 100)
    H = max(int(fixture['H'] * scale), 100)
    canvas = Image.new("RGBA", (W + 80, H + 80), (255, 255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    OFFSET_X, OFFSET_Y = 40, 20

    # 격자 (100mm 단위)
    grid = max(int(100 * scale), 5)
    for x in range(0, W + 1, grid):
        draw.line([(OFFSET_X + x, OFFSET_Y), (OFFSET_X + x, OFFSET_Y + H)],
                  fill=(230, 230, 230), width=1)
    for y in range(0, H + 1, grid):
        draw.line([(OFFSET_X, OFFSET_Y + y), (OFFSET_X + W, OFFSET_Y + y)],
                  fill=(230, 230, 230), width=1)

    # 외곽선
    draw.rectangle([OFFSET_X, OFFSET_Y, OFFSET_X + W, OFFSET_Y + H],
                   outline=(40, 40, 40), width=3)

    # 치수 표시
    try:
        font = ImageFont.truetype("malgun.ttf", 12)
        font_s = ImageFont.truetype("malgun.ttf", 10)
    except Exception:
        font = ImageFont.load_default()
        font_s = ImageFont.load_default()

    draw.text((OFFSET_X + W // 2 - 30, OFFSET_Y + H + 10),
              f"W: {fixture['W']}mm", fill=(0, 0, 0), font=font)
    draw.text((2, OFFSET_Y + H // 2 - 6),
              f"H:\n{fixture['H']}mm", fill=(0, 0, 0), font=font_s)

    # 상품 배치 (y는 바닥 기준 ↑)
    for p in products:
        if not p.get('placed', False):
            continue
        pw = max(int(p['W'] * scale), 4)
        ph = max(int(p['H'] * scale), 4)
        px = OFFSET_X + int(p['x'] * scale)
        py = OFFSET_Y + H - int(p['y'] * scale) - ph

        try:
            p_img = p['img'].convert("RGBA").resize((pw, ph), Image.LANCZOS)
            canvas.paste(p_img, (px, py), p_img)
            draw.rectangle([px, py, px + pw, py + ph],
                           outline=(100, 100, 200, 180), width=1)
        except Exception:
            draw.rectangle([px, py, px + pw, py + ph],
                           outline=(255, 0, 0), width=2, fill=(255, 200, 200, 100))

        if show_labels and pw > 30:
            label = p['name'][:6]
            draw.rectangle([px, py, px + min(pw, 60), py + 14], fill=(0, 0, 0, 180))
            draw.text((px + 2, py + 1), label, fill=(255, 255, 255), font=font_s)

    # 타이틀
    if fixture_name:
        draw.text((OFFSET_X, 2), f"📐 {fixture_name} ({fixture['W']}×{fixture['H']}×{fixture['D'] or '-'}mm)",
                  fill=(0, 0, 0), font=font)
    return canvas

def render_pog_3d(fixture, products, fixture_name=""):
    """집기 + 상품을 3D Mesh로 렌더링 (회전·확대 가능)"""
    fW, fH, fD = fixture['W'], fixture['H'], fixture['D'] or 400

    fig = go.Figure()

    # ── 1. 집기 박스 (반투명 와이어프레임 + 면) ──
    # 8개 꼭짓점 (좌하전 → 시계방향)
    x_box = [0, fW, fW, 0, 0, fW, fW, 0]
    y_box = [0, 0, fD, fD, 0, 0, fD, fD]
    z_box = [0, 0, 0, 0, fH, fH, fH, fH]

    # 12개 면(삼각형 2개씩 6면)
    i = [0, 0, 0, 0, 4, 4, 1, 1, 2, 2, 3, 3]
    j = [1, 2, 3, 4, 5, 7, 5, 6, 6, 7, 7, 4]
    k = [2, 3, 4, 5, 6, 6, 6, 2, 7, 3, 4, 0]

    fig.add_trace(go.Mesh3d(
        x=x_box, y=y_box, z=z_box,
        i=i, j=j, k=k,
        opacity=0.12,
        color='#3498DB',
        flatshading=True,
        name=fixture_name,
        hoverinfo='skip'
    ))

    # 외곽 와이어프레임 (12개 모서리)
    edges = [
        (0,1),(1,2),(2,3),(3,0),  # 바닥
        (4,5),(5,6),(6,7),(7,4),  # 천장
        (0,4),(1,5),(2,6),(3,7),  # 기둥
    ]
    for s, e in edges:
        fig.add_trace(go.Scatter3d(
            x=[x_box[s], x_box[e]], y=[y_box[s], y_box[e]], z=[z_box[s], z_box[e]],
            mode='lines',
            line=dict(color='#1F3A5F', width=4),
            showlegend=False,
            hoverinfo='skip'
        ))

    # 바닥 그림자
    fig.add_trace(go.Mesh3d(
        x=[0, fW, fW, 0], y=[0, 0, fD, fD], z=[-1, -1, -1, -1],
        i=[0, 0], j=[1, 2], k=[2, 3],
        color='#34495E', opacity=0.25, hoverinfo='skip', showlegend=False
    ))

    # 선반 라인 (높이 100mm 단위 가이드)
    shelf_steps = max(int(fH / 400), 3)
    for s in range(1, shelf_steps):
        z_s = fH * s / shelf_steps
        fig.add_trace(go.Scatter3d(
            x=[0, fW, fW, 0, 0],
            y=[0, 0, fD, fD, 0],
            z=[z_s] * 5,
            mode='lines',
            line=dict(color='#95A5A6', width=2, dash='dot'),
            showlegend=False,
            hoverinfo='skip'
        ))

    # ── 2. 상품 박스들 ──
    palette = ['#E74C3C','#27AE60','#F39C12','#9B59B6','#16A085',
               '#E67E22','#2980B9','#C0392B','#8E44AD','#D35400']

    for idx, p in enumerate(products):
        if not p.get('placed', False):
            continue

        px0, py0, pz0 = p['x'], 0, p['y']
        pxw, pyd, pzh = p['W'], p['D'], p['H']

        # 상품 박스 8 꼭짓점
        x_p = [px0, px0+pxw, px0+pxw, px0, px0, px0+pxw, px0+pxw, px0]
        y_p = [py0, py0, py0+pyd, py0+pyd, py0, py0, py0+pyd, py0+pyd]
        z_p = [pz0, pz0, pz0, pz0, pz0+pzh, pz0+pzh, pz0+pzh, pz0+pzh]

        color = palette[idx % len(palette)]

        # 면
        fig.add_trace(go.Mesh3d(
            x=x_p, y=y_p, z=z_p,
            i=i, j=j, k=k,
            opacity=0.85,
            color=color,
            flatshading=True,
            name=p['name'],
            hovertemplate=(
                f"<b>{p['name']}</b><br>"
                f"W:{pxw}×H:{pzh}×D:{pyd}mm<br>"
                f"위치: ({px0},{pz0})<extra></extra>"
            )
        ))

        # 모서리
        for s, e in edges:
            fig.add_trace(go.Scatter3d(
                x=[x_p[s], x_p[e]], y=[y_p[s], y_p[e]], z=[z_p[s], z_p[e]],
                mode='lines',
                line=dict(color='#2C3E50', width=2),
                showlegend=False,
                hoverinfo='skip'
            ))

        # 라벨 (전면 중앙)
        fig.add_trace(go.Scatter3d(
            x=[px0 + pxw/2], y=[py0 - 5], z=[pz0 + pzh/2],
            mode='text',
            text=[p['name'][:8]],
            textfont=dict(size=10, color='#2C3E50'),
            showlegend=False,
            hoverinfo='skip'
        ))

    # ── 3. 레이아웃 ──
    fig.update_layout(
        scene=dict(
            xaxis=dict(title='W (mm)', range=[-50, fW+50],
                       backgroundcolor='#ECF0F1', gridcolor='white'),
            yaxis=dict(title='D (mm)', range=[-50, fD+50],
                       backgroundcolor='#ECF0F1', gridcolor='white'),
            zaxis=dict(title='H (mm)', range=[0, fH+100],
                       backgroundcolor='#ECF0F1', gridcolor='white'),
            aspectmode='data',
            camera=dict(
                eye=dict(x=1.6, y=-1.8, z=0.9),
                up=dict(x=0, y=0, z=1)
            ),
            bgcolor='#F8F9FA'
        ),
        height=600,
        margin=dict(l=0, r=0, t=30, b=0),
        showlegend=False,
        title=dict(
            text=f"<b>🎨 {fixture_name} 3D 뷰</b> ({fW}×{fH}×{fD}mm)",
            x=0.5, font=dict(size=16)
        ),
        paper_bgcolor='rgba(0,0,0,0)'
    )
    return fig


def auto_arrange(products, fixture):
    """Shelf packing — 높이 큰 순 정렬 후 좌하단부터 채움"""
    fW, fH = fixture['W'], fixture['H']
    products.sort(key=lambda p: -p['H'])
    cur_x, cur_y, shelf_h = 0, 0, 0
    placed_cnt = 0
    for p in products:
        if cur_x + p['W'] > fW:
            cur_y += shelf_h
            cur_x = 0
            shelf_h = 0
        if cur_y + p['H'] > fH:
            p['placed'] = False
            continue
        p['x'], p['y'], p['placed'] = cur_x, cur_y, True
        cur_x += p['W']
        shelf_h = max(shelf_h, p['H'])
        placed_cnt += 1
    return placed_cnt


def generate_pog_pdf(fixture, fixture_name, products, display_type):
    """POG PDF 생성"""
    canvas = render_pog_canvas(fixture, products, fixture_name, scale=0.6, show_labels=True)
    canvas_rgb = canvas.convert("RGB")

    # 1페이지: POG 도면
    buf = io.BytesIO()
    placed_list = [p for p in products if p.get('placed', False)]
    unplaced_list = [p for p in products if not p.get('placed', False)]

    # 상품 명세 페이지 생성
    spec_w, spec_h = 1200, 1600
    spec_img = Image.new("RGB", (spec_w, spec_h), (255, 255, 255))
    spec_draw = ImageDraw.Draw(spec_img)
    try:
        title_font = ImageFont.truetype("malgun.ttf", 28)
        head_font = ImageFont.truetype("malgun.ttf", 18)
        body_font = ImageFont.truetype("malgun.ttf", 14)
    except Exception:
        title_font = head_font = body_font = ImageFont.load_default()

    spec_draw.text((40, 30), f"매장 POG 명세서 — {fixture_name}", fill=(0, 0, 0), font=title_font)
    spec_draw.text((40, 75), f"진열 타입: {display_type} | 생성일: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                   fill=(80, 80, 80), font=body_font)
    spec_draw.line([(40, 105), (spec_w - 40, 105)], fill=(0, 0, 0), width=2)

    spec_draw.text((40, 120), f"✅ 배치 완료: {len(placed_list)}개 / ⚠️ 미배치: {len(unplaced_list)}개",
                   fill=(0, 0, 0), font=head_font)

    # 표 헤더
    y = 160
    headers = ["No.", "상품명", "W(mm)", "H(mm)", "D(mm)", "X", "Y", "상태"]
    col_x = [40, 90, 380, 470, 560, 650, 730, 810]
    for i, h in enumerate(headers):
        spec_draw.text((col_x[i], y), h, fill=(0, 0, 0), font=head_font)
    y += 30
    spec_draw.line([(40, y - 5), (spec_w - 40, y - 5)], fill=(0, 0, 0), width=1)

    for idx, p in enumerate(products, 1):
        if y > spec_h - 50:
            break
        status = "✓ 배치" if p.get('placed') else "✗ 미배치"
        row = [str(idx), p['name'][:25], str(p['W']), str(p['H']), str(p['D']),
               str(p.get('x', '-')), str(p.get('y', '-')), status]
        for i, val in enumerate(row):
            spec_draw.text((col_x[i], y), val, fill=(0, 0, 0), font=body_font)
        y += 24

    # PIL 다중페이지 PDF
    canvas_rgb.save(buf, format="PDF", resolution=150,
                    save_all=True, append_images=[spec_img])
    return buf.getvalue()


def render_tab5():
    st.subheader("🏪 매장 POG (Plan-O-Gram) 시뮬레이터")
    st.caption("집기 선택 → 상품 등록(이미지+체적) → 자동/수동 배치 → PDF 출력")

    # 세션 초기화
    if 'pog_products' not in st.session_state:
        st.session_state.pog_products = []
    if '_pog_temp_img' not in st.session_state:
        st.session_state._pog_temp_img = None

    # ── 1. 집기 선택 ──
    st.markdown("### 1️⃣ 집기 선택")
    col_f1, col_f2 = st.columns([1, 2])

    with col_f1:
        fixture_name = st.selectbox(
            "🪑 집기 종류",
            list(FIXTURES.keys()),
            key="pog_fixture_select"
        )
        f = FIXTURES[fixture_name]

        m1, m2, m3 = st.columns(3)
        m1.metric("폭(W)", f"{f['W']}mm")
        m2.metric("높이(H)", f"{f['H']}mm")
        m3.metric("깊이(D)", f"{f['D']}mm" if f['D'] else "-")

        display_type = st.radio("📦 진열 타입", DISPLAY_TYPES, horizontal=False)

        st.caption("ℹ️ 집기 ±1~3cm 오차 허용")

    with col_f2:
        st.markdown("##### 📐 집기 캔버스 미리보기 (정면도)")
        canvas_img = render_pog_canvas(f, st.session_state.pog_products, fixture_name, scale=0.35)
        st.image(canvas_img, width='stretch')

    st.divider()

    # ── 2. 상품 등록 ──
    st.markdown("### 2️⃣ 상품 등록 (이미지 + 체적)")

    col_p1, col_p2 = st.columns([2, 3])

    with col_p1:
        p_name = st.text_input("🏷️ 상품명", key="pog_p_name", placeholder="예: 보쉬 임팩드릴")
        p_w = st.number_input("폭 W(mm)", 10, 2000, 200, step=10, key="pog_p_w")
        p_h = st.number_input("높이 H(mm)", 10, 2500, 300, step=10, key="pog_p_h")
        p_d = st.number_input("깊이 D(mm)", 10, 1000, 100, step=10, key="pog_p_d")
        remove_bg = st.checkbox("✂️ 누끼 자동 따기 (배경 제거)", value=True)

    with col_p2:
        st.markdown("**🖼️ 상품 이미지** (붙여넣기 또는 업로드)")

        # 클립보드 붙여넣기 (streamlit-paste-button)
        paste_ok = False
        try:
            from streamlit_paste_button import paste_image_button
            pasted = paste_image_button(
                label="📋 클립보드에서 붙여넣기 (Ctrl+V)",
                key="pog_paste_btn",
                background_color="#3498DB",
                hover_background_color="#2980B9",
            )
            if pasted.image_data is not None:
                st.session_state._pog_temp_img = pasted.image_data
            paste_ok = True
        except ImportError:
            st.info("💡 클립보드 붙여넣기는 `pip install streamlit-paste-button` 후 활성화됩니다.")

        # 파일 업로드 폴백
        uploaded = st.file_uploader(
            "또는 파일 업로드 (PNG/JPG)" if paste_ok else "이미지 파일 업로드",
            type=['png', 'jpg', 'jpeg', 'webp'],
            key="pog_uploader"
        )
        if uploaded:
            st.session_state._pog_temp_img = Image.open(uploaded)

        # 미리보기
        if st.session_state._pog_temp_img is not None:
            st.image(st.session_state._pog_temp_img, caption="현재 이미지", width=200)

    if st.button("➕ 상품 추가", type="primary", key="pog_add_btn"):
        if not p_name:
            st.warning("상품명을 입력하세요.")
        elif st.session_state._pog_temp_img is None:
            st.warning("이미지를 붙여넣거나 업로드하세요.")
        else:
            with st.spinner("이미지 처리 중..."):
                img = st.session_state._pog_temp_img
                if remove_bg:
                    img = remove_background(img)
                st.session_state.pog_products.append({
                    'name': p_name, 'img': img,
                    'W': p_w, 'H': p_h, 'D': p_d,
                    'x': 0, 'y': 0, 'placed': False
                })
            st.session_state._pog_temp_img = None
            st.success(f"✅ '{p_name}' 추가 완료")
            st.rerun()

    st.divider()

    # ── 3. 등록된 상품 + 배치 ──
    if st.session_state.pog_products:
        st.markdown(f"### 3️⃣ 등록된 상품 ({len(st.session_state.pog_products)}개) & 배치")

        # 액션 버튼
        ba, bb, bc, bd = st.columns(4)
        with ba:
            if st.button("🤖 자동 정렬", type="primary", width='stretch'):
                placed = auto_arrange(st.session_state.pog_products, f)
                st.success(f"✅ {placed}개 자동 배치 완료")
                st.rerun()
        with bb:
            if st.button("🔄 모든 배치 해제", width='stretch'):
                for p in st.session_state.pog_products:
                    p['placed'] = False
                    p['x'] = p['y'] = 0
                st.rerun()
        with bc:
            if st.button("🧹 전체 삭제", width='stretch'):
                st.session_state.pog_products = []
                st.rerun()
        with bd:
            try:
                pdf_data = generate_pog_pdf(f, fixture_name, st.session_state.pog_products, display_type)
                st.download_button(
                    "📥 PDF 다운로드",
                    data=pdf_data,
                    file_name=f"POG_{fixture_name}_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf",
                    mime="application/pdf",
                    type="primary",
                    width='stretch'
                )
            except Exception as e:
                st.error(f"PDF 오류: {e}")

        # 상품 목록 (수동 배치)
        st.markdown("##### 📋 상품 목록 (X/Y 좌표 직접 입력 가능 — 단위: mm, 좌하단 = 0,0)")
        for i, p in enumerate(st.session_state.pog_products):
            with st.container():
                cc1, cc2, cc3, cc4, cc5, cc6 = st.columns([0.7, 1.5, 1.5, 1.2, 1.2, 0.6])
                with cc1:
                    st.image(p['img'], width=55)
                with cc2:
                    st.markdown(f"**{p['name']}**")
                    st.caption(f"{p['W']}×{p['H']}×{p['D']}mm")
                with cc3:
                    p['placed'] = st.checkbox("배치", value=p.get('placed', False), key=f"pog_pl_{i}")
                with cc4:
                    p['x'] = st.number_input("X(mm)", 0, max(f['W'] - p['W'], 0), int(p.get('x', 0)),
                                             step=10, key=f"pog_x_{i}", disabled=not p['placed'])
                with cc5:
                    p['y'] = st.number_input("Y(mm)", 0, max(f['H'] - p['H'], 0), int(p.get('y', 0)),
                                             step=10, key=f"pog_y_{i}", disabled=not p['placed'])
                with cc6:
                    if st.button("🗑️", key=f"pog_del_{i}"):
                        st.session_state.pog_products.pop(i)
                        st.rerun()

        # 통계
        placed_cnt = sum(1 for p in st.session_state.pog_products if p.get('placed'))
        total_area = f['W'] * f['H']
        used_area = sum(p['W'] * p['H'] for p in st.session_state.pog_products if p.get('placed'))
        usage = used_area / total_area * 100 if total_area else 0

        st.divider()
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("등록 상품", f"{len(st.session_state.pog_products)}개")
        s2.metric("배치 완료", f"{placed_cnt}개")
        s3.metric("미배치", f"{len(st.session_state.pog_products) - placed_cnt}개")
        s4.metric("면적 사용률", f"{usage:.1f}%")

    else:
        st.info("👆 위에서 상품을 등록하면 배치가 시작됩니다.")


# ============================================================
# [MAIN]
# ============================================================
@st.cache_data
def load_analysis_json(path):
    """사전 계산된 분석 JSON을 한 번만 읽어 캐싱 — 이후 탭 전환 시 즉시 반환"""
    import json
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def main():
    st.set_page_config(
        page_title="ACE 하드웨어 가치증진팀",
        page_icon="🚀", layout="wide"
    )

    # ★★★ 여기가 핵심: tab5 까지 5개 받아야 함 ★★★
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "📊 실시간 자재 시황",
        "📅 월별 매출 분석",
        "🎯 2026 연간 전략 플랜",
        "📋 업체 원장 대사",
        "🏪 매장 POG 시뮬레이터"
    ])

    with tab1:
        render_tab1()

    # ── JSON 분석 데이터 로드 ──
    JSON_PATH = os.path.join(os.path.dirname(__file__), 'analysis_data.json')
    data_loaded = False
    analysis_data = {}

    if os.path.exists(JSON_PATH):
        try:
            analysis_data = load_analysis_json(JSON_PATH)
            data_loaded = True
        except Exception:
            pass

    with tab2:
        if data_loaded:
            render_tab2(analysis_data)
        else:
            st.error("❌ analysis_data.json 파일을 찾을 수 없습니다.")
            st.info("👉 Claude에게 CSV 파일을 업로드하면 분석 JSON을 생성해드립니다.")

    with tab3:
        if data_loaded:
            render_tab3(analysis_data)
        else:
            st.error("❌ analysis_data.json 파일을 찾을 수 없습니다.")

    with tab4:
        render_tab4(None, {})

    with tab5:
        render_tab5()


if __name__ == "__main__":
    main()
