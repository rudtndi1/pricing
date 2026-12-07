import openpyxl
from openpyxl.styles import PatternFill, Font, Border, Side, Alignment
from openpyxl.utils import get_column_letter
import os

# ==========================================
# 1. 경로 설정
# ==========================================
input_file = r"C:\crawler\excel\강쌤철물_상품 리스트_20260319_가치증진팀.xlsx"
output_file = r"C:\crawler\excel\강쌤철물_최종_마스터_제안서_화려한그룹형.xlsx"

MAX_COL = 21  # A~U


def apply_colorful_grouped_process():
    if not os.path.exists(input_file):
        print("❌ 원본 파일을 찾을 수 없습니다. 경로를 확인해주세요.")
        return

    print("🎨 화려한 그룹형 스타일 적용 시작...")
    wb = openpyxl.load_workbook(input_file)

    # ==========================================
    # 2. 블록 정의
    # ==========================================
    # A:G / H:M / O:U 를 각각 독립 블록으로 스타일링
    blocks = [
        {
            "name": "left",
            "start": 1,
            "end": 7,
            "cat_cols": [1, 2],
            "theme": {
                "header": "2F75B5",   # 진한 블루
                "category": "D9EAF7",
                "band1": "F7FBFF",
                "band2": "EAF3FF",
                "border": "5B9BD5",
                "category_font": "1F4E78"
            }
        },
        {
            "name": "middle",
            "start": 8,
            "end": 13,
            "cat_cols": [8, 9],
            "theme": {
                "header": "70AD47",   # 진한 그린
                "category": "E2F0D9",
                "band1": "F7FCF4",
                "band2": "EDF7E8",
                "border": "70AD47",
                "category_font": "375623"
            }
        },
        {
            "name": "right",
            "start": 15,
            "end": 21,
            "cat_cols": [15, 16],
            "theme": {
                "header": "C0504D",   # 코랄/레드
                "category": "FCE4D6",
                "band1": "FFF8F5",
                "band2": "FDEEE8",
                "border": "C0504D",
                "category_font": "7F312F"
            }
        }
    ]

    # ==========================================
    # 3. 공통 스타일
    # ==========================================
    thin_gray = Side(style="thin", color="D9D9D9")
    white_side = Side(style="thin", color="FFFFFF")
    none_side = Side(style=None)

    font_header = Font(name="맑은 고딕", size=11, bold=True, color="FFFFFF")
    font_normal = Font(name="맑은 고딕", size=10, color="333333")
    font_bold_dark = Font(name="맑은 고딕", size=10, bold=True, color="222222")
    font_code = Font(name="Consolas", size=10, color="4F4F4F")

    font_alert = Font(name="맑은 고딕", size=10, bold=True, color="C00000")
    fill_alert = PatternFill("solid", fgColor="FDE9E7")

    align_left = Alignment(horizontal="left", vertical="center")
    align_center = Alignment(horizontal="center", vertical="center")
    align_right = Alignment(horizontal="right", vertical="center")
    align_wrap = Alignment(horizontal="left", vertical="center", wrap_text=True)

    def make_fill(color):
        return PatternFill("solid", fgColor=color)

    def make_border(left_color="D9D9D9", right_color="D9D9D9",
                    top_color="D9D9D9", bottom_color="D9D9D9",
                    left_style="thin", right_style="thin",
                    top_style="thin", bottom_style="thin"):
        return Border(
            left=Side(style=left_style, color=left_color),
            right=Side(style=right_style, color=right_color),
            top=Side(style=top_style, color=top_color),
            bottom=Side(style=bottom_style, color=bottom_color),
        )

    def get_header_border(block, c):
        theme_border = block["theme"]["border"]
        left_style = "medium" if c == block["start"] else "thin"
        right_style = "medium" if c == block["end"] else "thin"

        return make_border(
            left_color=theme_border if c == block["start"] else "FFFFFF",
            right_color=theme_border if c == block["end"] else "FFFFFF",
            top_color=theme_border,
            bottom_color=theme_border,
            left_style=left_style,
            right_style=right_style,
            top_style="medium",
            bottom_style="medium"
        )

    def get_category_border(block, c):
        theme_border = block["theme"]["border"]
        left_style = "medium" if c == block["start"] else "thin"
        right_style = "medium" if c == block["end"] else "thin"

        return make_border(
            left_color=theme_border if c == block["start"] else "D9D9D9",
            right_color=theme_border if c == block["end"] else "D9D9D9",
            top_color=theme_border,
            bottom_color=theme_border,
            left_style=left_style,
            right_style=right_style,
            top_style="medium",
            bottom_style="medium"
        )

    def get_data_border(block, c):
        theme_border = block["theme"]["border"]
        left_style = "medium" if c == block["start"] else "thin"
        right_style = "medium" if c == block["end"] else "thin"

        return make_border(
            left_color=theme_border if c == block["start"] else "D9D9D9",
            right_color=theme_border if c == block["end"] else "D9D9D9",
            top_color="E6E6E6",
            bottom_color="E6E6E6",
            left_style=left_style,
            right_style=right_style,
            top_style="thin",
            bottom_style="thin"
        )

    def spacer_border():
        return Border(left=none_side, right=none_side, top=none_side, bottom=none_side)

    def is_block_category_row(ws, row_idx, block):
        for c in block["cat_cols"]:
            val = str(ws.cell(row=row_idx, column=c).value or "").strip()
            if val.startswith("■"):
                return True
        return False

    def is_block_empty(ws, row_idx, block):
        for c in range(block["start"], block["end"] + 1):
            val = ws.cell(row=row_idx, column=c).value
            if val is not None and str(val).strip() != "":
                return False
        return True

    def get_alignment(col_idx, value):
        # 주요 텍스트 열
        if col_idx in [2, 3, 8, 9, 15, 16]:
            return align_wrap
        if isinstance(value, (int, float)):
            return align_right
        return align_center

    def get_font(col_idx):
        if col_idx in [8, 16]:
            return font_code
        return font_normal

    def style_spacer_col(ws, row_idx):
        cell = ws.cell(row=row_idx, column=14)  # N열
        cell.fill = make_fill("FFFFFF")
        cell.border = spacer_border()
        cell.font = font_normal
        cell.alignment = align_center

    def style_header_block(ws, block):
        fill = make_fill(block["theme"]["header"])

        for c in range(block["start"], block["end"] + 1):
            cell = ws.cell(row=1, column=c)
            cell.fill = fill
            cell.font = font_header
            cell.border = get_header_border(block, c)
            cell.alignment = align_center

    def style_category_block(ws, row_idx, block):
        fill = make_fill(block["theme"]["category"])
        font = Font(
            name="맑은 고딕",
            size=10,
            bold=True,
            color=block["theme"]["category_font"]
        )

        for c in range(block["start"], block["end"] + 1):
            cell = ws.cell(row=row_idx, column=c)
            cell.fill = fill
            cell.font = font
            cell.border = get_category_border(block, c)
            cell.alignment = align_left if c in block["cat_cols"] else align_center

    def style_data_block(ws, row_idx, block, band_fill_color):
        fill = make_fill(band_fill_color)

        for c in range(block["start"], block["end"] + 1):
            cell = ws.cell(row=row_idx, column=c)
            cell.fill = fill
            cell.font = get_font(c)
            cell.border = get_data_border(block, c)
            cell.alignment = get_alignment(c, cell.value)

            if isinstance(cell.value, (int, float)):
                cell.number_format = '#,##0'

    def set_layout(ws):
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(MAX_COL)}{ws.max_row}"
        ws.sheet_view.zoomScale = 90

        widths = {
            "A": 6,  "B": 24, "C": 12, "D": 8, "E": 8, "F": 8,  "G": 8,
            "H": 6,  "I": 24, "J": 12, "K": 8, "L": 8, "M": 8,
            "N": 3,
            "O": 12, "P": 34, "Q": 12, "R": 8, "S": 8, "T": 12, "U": 12
        }

        for col, width in widths.items():
            ws.column_dimensions[col].width = width

        ws.row_dimensions[1].height = 24

    def apply_order_response(ws, row_idx):
        # 기존 로직 유지
        client_item = ws.cell(row=row_idx, column=2).value   # B열
        our_name_cell = ws.cell(row=row_idx, column=15)      # O열
        our_code_val = str(ws.cell(row=row_idx, column=16).value or "").strip()  # P열
        our_price_val = str(ws.cell(row=row_idx, column=17).value or "").strip() # Q열

        has_our_info = any([
            our_name_cell.value and str(our_name_cell.value).strip(),
            our_code_val != "",
            our_price_val not in ["", "0", "None"]
        ])

        if client_item and not has_our_info:
            our_name_cell.value = "⚠ 주문대응"
            our_name_cell.fill = fill_alert
            our_name_cell.font = font_alert
            our_name_cell.alignment = align_center
            # 주문대응 셀만 살짝 더 또렷하게
            our_name_cell.border = make_border(
                left_color="E6A1A1", right_color="E6A1A1",
                top_color="E6A1A1", bottom_color="E6A1A1"
            )

    def auto_row_heights(ws):
        for r in range(2, ws.max_row + 1):
            long_text = False
            for c in [2, 8, 16]:
                val = ws.cell(r, c).value
                if val and len(str(val)) > 18:
                    long_text = True
                    break

            # 카테고리행이 하나라도 있으면 조금 더 높게
            if any(is_block_category_row(ws, r, block) for block in blocks):
                ws.row_dimensions[r].height = 22
            else:
                ws.row_dimensions[r].height = 24 if long_text else 20

    # ==========================================
    # 4. 시트별 처리
    # ==========================================
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        set_layout(ws)

        # 헤더는 블록별 컬러 적용
        for block in blocks:
            style_header_block(ws, block)
        style_spacer_col(ws, 1)

        # 블록별 그룹 상태를 독립 관리
        group_toggle = {block["name"]: 0 for block in blocks}

        for r in range(2, ws.max_row + 1):
            style_spacer_col(ws, r)

            for block in blocks:
                is_cat = is_block_category_row(ws, r, block)
                empty_row = is_block_empty(ws, r, block)

                if is_cat:
                    group_toggle[block["name"]] += 1
                    style_category_block(ws, r, block)
                else:
                    if empty_row:
                        # 빈 구간도 너무 칙칙하지 않게 밝게 유지
                        band_color = "FFFFFF"
                    else:
                        band_color = (
                            block["theme"]["band1"]
                            if group_toggle[block["name"]] % 2 == 0
                            else block["theme"]["band2"]
                        )
                    style_data_block(ws, r, block, band_color)

            apply_order_response(ws, r)

        auto_row_heights(ws)

    wb.save(output_file)

    print("=" * 60)
    print("✅ 화려한 그룹형 스타일 적용 완료!")
    print(f"📂 저장 파일: {output_file}")
    print("=" * 60)


if __name__ == "__main__":
    apply_colorful_grouped_process()
