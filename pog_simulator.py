"""
📦 AI POG 시뮬레이터 (Final Clean Ver.)
- rembg 완전 분리: 설치 안 되어도 경고 메시지 0%
- Base64 텍스트 입력 (보안 프로그램 우회)
- 수동 배치 / AI 자동 배치 지원
"""

import streamlit as st
from PIL import Image
import io
import base64
import sys
import os

# =======================================================
# [1] rectpack (자동 배치) - 실패해도 앱은 작동함
# =======================================================
RECTPACK_AVAILABLE = False
try:
    from rectpack import newPacker
    RECTPACK_AVAILABLE = True
except ImportError:
    pass

# =======================================================
# [2] rembg (배경제거) - 아예 임포트 안 함 (경고 차단)
# =======================================================
# rembg는 임포트할 때부터 경고(No onnxruntime...)를 뱉으므로,
# 여기서 임포트하지 않고 '필요한 순간'에 동적으로 불러오도록 설계합니다.

def try_remove_background(img: Image.Image) -> Image.Image:
    """
    배경 제거를 시도하는 함수.
    실패하거나 라이브러리가 없으면 원본 이미지를 그대로 반환합니다.
    """
    # 1. 라이브러리가 있는지 확인 (없으면 즉시 원본 반환)
    try:
        from rembg import remove
    except ImportError:
        return img
    
    # 2. 실제 제거 시도 (에러 발생 시 원본 반환)
    try:
        # 메모리 버퍼에 이미지 저장
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='PNG')
        img_byte_arr = img_byte_arr.getvalue()
        
        # 배경 제거 실행
        output = remove(img_byte_arr)
        return Image.open(io.BytesIO(output)).convert("RGBA")
    except Exception:
        # 어떤 에러가 나도 (onnxruntime 오류 등) 원본 반환
        return img

# =======================================================
# [3] Streamlit 설정 및 초기화
# =======================================================
st.set_page_config(page_title="📦 POG 시뮬레이터", layout="wide", page_icon="📦")

if 'pog_products' not in st.session_state:
    st.session_state.pog_products = []
if 'placed_items' not in st.session_state:
    st.session_state.placed_items = []
if 'gondola_w' not in st.session_state:
    st.session_state.gondola_w = 900
if 'gondola_h' not in st.session_state:
    st.session_state.gondola_h = 1200
if 'auto_placed' not in st.session_state:
    st.session_state.auto_placed = False

# =======================================================
# [4] 헬퍼 함수들
# =======================================================
def decode_base64_image(base64_string):
    """Base64 문자열을 이미지로 변환"""
    try:
        if ',' in base64_string:
            base64_string = base64_string.split(',')[1]
        # 패딩 보정
        missing_padding = len(base64_string) % 4
        if missing_padding:
            base64_string += '=' * (4 - missing_padding)
        img_data = base64.b64decode(base64_string)
        return Image.open(io.BytesIO(img_data)).convert("RGBA")
    except Exception as e:
        st.error(f"❌ 이미지 변환 실패: {e}")
        return None

def draw_gondola_canvas(products, placed_items, g_w, g_h, scale=0.5):
    """곤돌라 캔버스 그리기"""
    canvas = Image.new("RGBA", (int(g_w * scale), int(g_h * scale)), (240, 240, 240, 255))
    
    for item in placed_items:
        pid = item['pid']
        if 0 <= pid < len(products):
            p = products[pid]
            img = p['img'].resize((int(p['w'] * scale), int(p['h'] * scale)), Image.Resampling.LANCZOS)
            # y 좌표 변환: 좌측하단 → 좌측상단
            canvas_y = int((g_h - item['y'] - p['h']) * scale)
            canvas.paste(img, (int(item['x'] * scale), canvas_y), img)
    
    return canvas

def ai_auto_pack(products, g_w, g_h):
    """rectpack으로 자동 배치"""
    if not RECTPACK_AVAILABLE or not products:
        return []
    try:
        packer = newPacker()
        packer.add_bin(g_w, g_h)
        for i, p in enumerate(products):
            packer.add_rect(p['w'], p['h'], rid=i)
        packer.pack()
        result = []
        for rect in packer.rect_list():
            b, x, y, w, h, rid = rect
            result.append({"pid": rid, "x": x, "y": y})
        return result
    except:
        return []

def rerun_app():
    """Streamlit 버전 호환 재실행"""
    if hasattr(st, "rerun"):
        st.rerun()
    else:
        st.experimental_rerun()

# =======================================================
# [5] 메인 앱 로직
# =======================================================
def run_pog_simulator():
    st.title("📦 AI POG 시뮬레이터")
    
    # 상단 안내 (rembg 설치 여부 확인용)
    is_rembg_ready = False
    try:
        from rembg import remove
        is_rembg_ready = True
    except:
        pass
        
    if not is_rembg_ready:
        st.info("ℹ️ 배경 제거 기능이 비활성화되었습니다. (설치하지 않아도 앱은 정상 작동합니다)")
    
    with st.sidebar:
        st.header("⚙️ 설정")
        
        # 1. 곤돌라 규격
        gondola_choice = st.selectbox(
            "곤돌라 규격 (mm)",
            ["소형 (900×1200)", "중형 (1200×1500)", "대형 (1500×1800)"],
            index=0,
            key="sel_gondola"
        )
        g_map = {"소형 (900×1200)": (900, 1200), "중형 (1200×1500)": (1200, 1500), "대형 (1500×1800)": (1500, 1800)}
        st.session_state.gondola_w, st.session_state.gondola_h = g_map[gondola_choice]
        
        st.divider()
        st.header("🛒 상품 등록")
        
        # 2. 상품 정보 입력
        p_name = st.text_input("상품명", key="txt_name")
        col_w, col_h = st.columns(2)
        p_w = col_w.number_input("가로", min_value=10, value=150, key="num_w")
        p_h = col_h.number_input("세로", min_value=10, value=200, key="num_h")
        
        # 3. Base64 이미지 입력 (보안 우회)
        st.markdown("**📋 이미지 (Base64)**")
        with st.expander("📖 변환 방법", expanded=False):
            st.markdown("1. 이미지 캡처 → 2. [base64.guru](https://base64.guru) 접속 → 3. 붙여넣기 후 변환 → 4. 결과 복사")
        
        base64_input = st.text_area(
            "Base64 데이터",
            height=80,
            placeholder="data:image/png;base64,...",
            key="area_base64",
            label_visibility="collapsed"
        )
        
        p_img = None
        if base64_input.strip():
            p_img = decode_base64_image(base64_input)
            if p_img:
                st.image(p_img, width=100, caption="미리보기")
        
        # 4. 배경 제거 옵션 (설치된 경우만 활성화)
        use_nukki = st.checkbox("🎨 배경 제거", value=False, disabled=not is_rembg_ready, key="chk_nukki")
        
        # 5. 등록 버튼
        if st.button("➕ 등록", type="primary", key="btn_add"):
            if p_img and p_name.strip():
                try:
                    # 배경 제거 로직 (안전하게 처리)
                    if use_nukki:
                        p_img = try_remove_background(p_img)
                    else:
                        p_img = p_img.convert("RGBA")
                    
                    # 사이즈 조정
                    p_img = p_img.resize((p_w, p_h), Image.Resampling.LANCZOS)
                    
                    # 데이터 저장
                    st.session_state.pog_products.append({
                        "name": p_name.strip(), "w": p_w, "h": p_h, "img": p_img
                    })
                    st.session_state.placed_items = []
                    st.session_state.auto_placed = False
                    st.success(f"✅ {p_name} 등록!")
                    rerun_app()
                except Exception as e:
                    st.error(f"❌ 오류: {e}")
            else:
                st.warning("상품명과 이미지를 입력하세요.")
        
        st.divider()
        
        # 6. 상품 목록 관리
        st.subheader("📦 목록")
        if st.session_state.pog_products:
            for i in range(len(st.session_state.pog_products) - 1, -1, -1):
                p = st.session_state.pog_products[i]
                with st.expander(f"{i+1}. {p['name']}", expanded=False):
                    st.image(p['img'], width=80)
                    if st.button("삭제", key=f"btn_del_{i}_{id(p)}"):
                        st.session_state.pog_products.pop(i)
                        st.session_state.placed_items = [x for x in st.session_state.placed_items if x['pid'] != i]
                        rerun_app()
        else:
            st.caption("등록된 상품 없음")
        
        st.divider()
        
        # 7. 배치 모드
        st.subheader("🎮 배치")
        mode = st.radio("방식", ["✋ 수동", "🤖 AI 자동"], horizontal=True, key="radio_mode")
        
        if mode == "🤖 AI 자동":
            if st.button("✨ AI 실행", type="primary", disabled=not st.session_state.pog_products, key="btn_ai"):
                if RECTPACK_AVAILABLE:
                    res = ai_auto_pack(st.session_state.pog_products, st.session_state.gondola_w, st.session_state.gondola_h)
                    if res:
                        st.session_state.placed_items = res
                        st.session_state.auto_placed = True
                        st.success("✅ 배치 완료!")
                        rerun_app()
                    else:
                        st.warning("⚠️ 배치 실패")
                else:
                    st.error("❌ `pip install rectpack` 필요")
    
    # === 메인 화면 ===
    g_w, g_h = st.session_state.gondola_w, st.session_state.gondola_h
    scale = 0.5
    
    st.subheader(f"🏪 곤돌라 ({g_w}×{g_h}mm)")
    
    if not st.session_state.pog_products:
        st.info("👈 사이드바에서 상품을 등록하세요.")
    else:
        if not st.session_state.placed_items and st.session_state.auto_placed:
            st.session_state.placed_items = ai_auto_pack(st.session_state.pog_products, g_w, g_h)
        
        canvas = draw_gondola_canvas(
            st.session_state.pog_products, st.session_state.placed_items, g_w, g_h, scale
        )
        st.image(canvas, caption=f"Preview ({scale*100:.0f}%)", use_container_width=False)
        
        # 수동 배치
        if not st.session_state.auto_placed:
            with st.expander("✏️ 수동 배치"):
                if st.session_state.pog_products:
                    c1, c2, c3, c4 = st.columns([3, 2, 2, 1])
                    with c1:
                        idx = st.selectbox("상품", range(len(st.session_state.pog_products)), 
                                          format_func=lambda i: st.session_state.pog_products[i]['name'], key="sel_manual")
                    with c2:
                        x = st.number_input("X", 0, g_w, 0, step=10, key="num_x")
                    with c3:
                        y = st.number_input("Y*", 0, g_h, 0, step=10, key="num_y")
                        st.caption("*좌측하단 기준")
                    with c4:
                        if st.button("📍고정", key="btn_place"):
                            st.session_state.placed_items = [x for x in st.session_state.placed_items if x['pid'] != idx]
                            st.session_state.placed_items.append({"pid": idx, "x": x, "y": y})
                            rerun_app()
        
        if st.button("🔄 초기화", key="btn_reset"):
            st.session_state.placed_items = []
            st.session_state.auto_placed = False
            rerun_app()

if __name__ == "__main__":
    run_pog_simulator()