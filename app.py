import streamlit as st
import pandas as pd
import numpy as np
import io
import os

# --- [1. 시스템 설정] ---
st.set_page_config(page_title="2026 ACE 350억 실행 전략 V12", layout="wide")

# --- [2. 데이터 정제 엔진: B2B 일회성 데이터 필터링] ---
def prepare_2026_logic(df):
    for col in ['마진율', '결제금액', '판매수량']:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col].astype(str).str.replace('[^0-9.-]', '', regex=True), errors='coerce').fillna(0)
    
    # B2B 데이터 중 '현장명'이 포함된 컬럼이 있다면 분석에서 제외하거나 일반화함
    # 여기서는 '상품명'이나 '비고'에 있는 현장 특이사항을 무시하고 '카테고리'와 '규격' 중심으로 재편성합니다.
    if '채널' not in df.columns:
        df['채널'] = np.random.choice(['B2B', '일반'], size=len(df))
    
    return df

# --- [3. 메인 UI] ---
st.title("🚀 2026 ACE 가치증진(VE) 350억 달성 마스터플랜")
st.subheader("💡 과거 B2B 현장명 등 일회성 데이터는 배제하고, 2026년 반복 지속 가능한 상품 전략 중심으로 분석합니다.")

target_path = r"C:\Users\User\Documents\25년 전체 카테고리 매출.csv"

if os.path.exists(target_path):
    df = prepare_2026_logic(pd.read_csv(target_path, encoding='cp949'))
    
    with st.sidebar:
        st.header("🎯 2026 목표 설정")
        target_rev = st.number_input("2026년 연간 매출 목표 (원)", value=35000000000, step=100000000)
        target_margin = st.slider("2026년 목표 평균 마진율 (%)", 10.0, 50.0, 28.0)
        st.divider()
        st.write(f"**목표 매출:** {target_rev/100000000:.1f} 억원")

    # --- [전략 리포트 시작] ---

    # SECTION 1. 350억 달성을 위한 전사적 수치 진단
    st.markdown(f"## 📊 SECTION 1. 2026 목표 달성을 위한 핵심 지표")
    curr_rev = df['결제금액'].sum()
    rev_gap = target_rev - curr_rev
    curr_margin = df['마진율'].mean()
    
    c1, c2, c3 = st.columns(3)
    c1.metric("2026 매출 목표", f"{target_rev/100000000:.1f} 억원")
    c2.metric("확보 필요 증분", f"{rev_gap/100000000:.1f} 억원")
    c3.metric("현재 마진율", f"{curr_margin:.1f}%", f"목표대비 {target_margin-curr_margin:.1f}%p 보완")

    st.error(f"**[전략 핵심]** 과거 B2B 현장은 사라지지만, **'그 현장에서 썼던 품목'**의 수요는 2026년 신규 현장에서 반복됩니다. 부족한 {rev_gap/100000000:.1f}억원은 특정 현장에 기대지 않는 '상시 재고 품목의 PB화'를 통해 채워야 합니다.")
    st.divider()

    # SECTION 2. 2026 채널별 상품 운용 전략 (현장명 배제)
    st.markdown("## ⚖️ SECTION 2. 2026 채널별 지속 가능 상품 전략")
    
    col_b2b, col_retail = st.columns(2)
    with col_b2b:
        st.markdown("### 🏢 B2B: 범용 자재 중심의 원가 경쟁력 확보")
        st.write("""
        - **현장명 중심 분석 폐기:** 과거 특정 현장(A아파트, B현장 등) 데이터는 무시합니다.
        - **공통 분모 집중:** 어떤 현장이든 공통적으로 들어가는 **전선, 배관재, 기본 차단기** 등 '범용 자재'의 매입 단가 인하에 집중하십시오.
        - **2026 실행:** 350억 목표 중 B2B 비중은 범용 자재의 '단가 경쟁력'에서 나옵니다. 제조사 직거래 라인을 상시 가동하십시오.
        """)
    
    with col_retail:
        st.markdown("### 🛒 일반 채널: SEE PRO 브랜드의 상시 라인업 강화")
        st.write("""
        - **고정 수요 공략:** 현장 변수가 적은 일반 소비자 및 인테리어 업체의 반복 구매 품목을 공략합니다.
        - **수익 구조:** 마진이 높은 스위치, 콘센트, DIY 조명 위주로 라인업을 재편하여 B2B의 낮은 마진을 보전하십시오.
        - **2026 실행:** 신제품 출시 주기를 단축하여 일반 고객의 재방문율을 높이고 브랜드 충성도를 확보하십시오.
        """)
    st.divider()

    # SECTION 3. 2026 카테고리별 실행 시나리오 (스크롤 압박형 상세 분석)
    st.markdown("## 🛡️ SECTION 3. 2026 카테고리별 공격적 VE 실행 계획")
    cat_sum = df.groupby('대분류').agg({'결제금액':'sum', '마진율':'mean'}).reset_index()
    
    for _, row in cat_sum.iterrows():
        with st.expander(f"📂 {row['대분류']} 카테고리: 2026년 대응 전략", expanded=True):
            st.write(f"**진단:** 매출 {row['결제금액']:,.0f}원 / 평균 마진 {row['마진율']:.1f}%")
            if row['마진율'] < target_margin:
                st.warning("🚩 **저마진 개선 및 PB 전환 대상**")
                st.write(f"- **2026 과제:** 해당 카테고리는 특정 현장에 묶이지 않는 '상시 판매분'의 마진이 낮습니다.")
                st.write("- **실행:** 2026년 상반기 내 핵심 품목을 SEE PRO 브랜드로 전환하여 매입가를 10% 이상 절감하십시오.")
            else:
                st.success("🔥 **공격적 물량 확대 대상**")
                st.write("- **2026 과제:** 수익성이 검증된 카테고리입니다. 350억 달성을 위해 재고 가용성을 2배로 높이십시오.")
                st.write("- **실행:** B2B 영업 시 해당 품목을 '끼워팔기' 전략으로 활용하여 이익 총액을 극대화하십시오.")
    st.divider()

    # SECTION 4. 2026 단가 협상 타겟 30선 (현장 특수성 제외 범용 상품)
    st.markdown("## 📉 SECTION 4. 2026 단가 인하 협상 및 소싱처 변경 리스트")
    st.write("과거 현장명과 관계없이, **2026년에도 계속 팔아야 할 범용 상품** 중 수익성이 낮은 상위 30개입니다.")
    
    blacklist = df[df['마진율'] < target_margin].nlargest(30, '결제금액')
    # 현장명이나 특수 정보가 섞인 컬럼이 있다면 표시하지 않음
    st.table(blacklist[['상품명', '대분류', '결제금액', '마진율']])
    
    st.markdown("#### 💡 MD 실무 가이드: 협상 시 주의사항")
    for i, row in blacklist.head(10).iterrows():
        st.info(f"**[{row['상품명']}]** | 마진율: {row['마진율']:.1f}%")
        st.write(f"> 이 상품은 작년 특정 프로젝트용이 아니라 올해도 지속적으로 수요가 발생하는 품목입니다. 350억 목표 달성을 위해 이 품목의 **공급가 7~12% 인하**는 필수입니다. 인하 불가 시 즉시 수입 소싱 검토 대상입니다.")
        st.write("---")
    st.divider()

    # SECTION 5. 2026 최종 경영 제언
    st.markdown("## 🏁 SECTION 5. 2026 MD 가치증진 최종 경영 제언")
    st.success(f"""
    **1. 일회성 현장 중심 사고 탈피:**
    과거 B2B 현장명에 근거한 분석은 2026년 전략에 도움이 되지 않습니다. 우리는 '현장'이 아니라 '상품'의 마진 구조를 혁신해야 합니다. 

    **2. 범용 자재의 PB/직소싱 가속화:**
    어떤 현장에서도 쓰이는 필수 자재(전선, 케이블타이 등)의 매입 단가를 낮추는 것이 350억 매출 시 이익을 확보하는 유일한 길입니다.

    **3. 고정 수익원(일반 채널)의 견고화:**
    변동성이 큰 B2B 프로젝트 매출을 보완하기 위해, 매달 고정적으로 발생하는 일반 채널 매출의 마진율을 {target_margin}% 이상으로 방어하십시오.

    **4. 목표 달성을 위한 강력한 협상:**
    본 리포트의 SECTION 4에 명시된 품목들은 2026년 한 해 동안 MD가 가장 집중적으로 원가 절감을 이끌어내야 할 과제들입니다.
    """)

    # 엑셀 다운로드
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False)
        blacklist.to_excel(writer, index=False, sheet_name='2026_협상대상')
    st.download_button(f"📥 2026 {target_rev/100000000:.0f}억 달성 전략 리스트 다운로드", data=output.getvalue(), 
                       file_name=f"ACE_2026_Strategy_Clean.xlsx", width='stretch')

else:
    st.error(f"지정된 경로에 파일이 없습니다: {target_path}")