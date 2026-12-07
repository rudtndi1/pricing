"""
2-2자입출차기록 데이터.xlsx 의 제일 앞에 서머리 시트 추가
- 각 월별: 전체/휴일/평일 건수, 총주차요금, 할인금액, 실주차요금, 받은금액 합계
"""

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

FILE = r'C:\Users\User\Documents\센터원\2-2자입출차기록 데이터.xlsx'

def to_number(val):
    if val is None:
        return 0
    if isinstance(val, (int, float)):
        return val
    try:
        return float(str(val).replace(',', ''))
    except:
        return 0

print("파일 불러오는 중...")
wb = openpyxl.load_workbook(FILE, data_only=True)

# 서머리 데이터 수집
summary_rows = []

for sheet_name in wb.sheetnames:
    ws = wb[sheet_name]

    # 1~3행에서 전체/휴일/평일 개수 읽기 (열 위치가 시트마다 다를 수 있으므로 동적 탐색)
    def find_count_in_row(row_num):
        for col in range(1, ws.max_column + 1):
            val = ws.cell(row_num, col).value
            if isinstance(val, (int, float)) and val > 0:
                return val
        return 0

    total_count   = find_count_in_row(1)
    holiday_count = find_count_in_row(2)
    weekday_count = find_count_in_row(3)

    # 5행부터 데이터 (4행 = 헤더)
    # 컬럼: 총주차요금=8, 할인금액=9, 실주차요금=10, 받은금액=11
    total_fee = 0
    discount = 0
    real_fee = 0
    received = 0

    for row in ws.iter_rows(min_row=5, values_only=True):
        if row[0] is None:
            continue
        total_fee += to_number(row[7])
        discount   += to_number(row[8])
        real_fee   += to_number(row[9])
        received   += to_number(row[10])

    summary_rows.append({
        'month': sheet_name,
        'total': int(total_count),
        'holiday': int(holiday_count),
        'weekday': int(weekday_count),
        'total_fee': total_fee,
        'discount': discount,
        'real_fee': real_fee,
        'received': received,
    })

    print(f"  [{sheet_name}] 완료")

# 서머리 시트 생성 (제일 앞에)
if '서머리' in wb.sheetnames:
    del wb['서머리']

ws_sum = wb.create_sheet('서머리', 0)

# 스타일 정의
header_font   = Font(name='맑은 고딕', bold=True, size=11, color='FFFFFF')
header_fill   = PatternFill('solid', start_color='2F5496')
title_font    = Font(name='맑은 고딕', bold=True, size=14)
body_font     = Font(name='맑은 고딕', size=10, color='000000')
total_font    = Font(name='맑은 고딕', bold=True, size=10, color='000000')
total_fill    = PatternFill('solid', start_color='D9E1F2')
center        = Alignment(horizontal='center', vertical='center')
right_align   = Alignment(horizontal='right', vertical='center')
thin          = Side(style='thin', color='BFBFBF')
border        = Border(left=thin, right=thin, top=thin, bottom=thin)
num_fmt       = '#,##0'

# 제목
ws_sum.merge_cells('A1:I1')
ws_sum['A1'] = '입출차 현황 서머리'
ws_sum['A1'].font = title_font
ws_sum['A1'].alignment = center

# 헤더
headers = ['월', '전체건수', '휴일건수', '평일건수', '총주차요금', '할인금액', '실주차요금', '받은금액', '할인율(%)']
for col, h in enumerate(headers, 1):
    cell = ws_sum.cell(row=2, column=col, value=h)
    cell.font = header_font
    cell.fill = header_fill
    cell.alignment = center
    cell.border = border

# 데이터 행
for r_idx, row in enumerate(summary_rows, start=3):
    discount_rate = round(row['discount'] / row['total_fee'] * 100, 1) if row['total_fee'] else 0

    values = [
        row['month'],
        row['total'],
        row['holiday'],
        row['weekday'],
        row['total_fee'],
        row['discount'],
        row['real_fee'],
        row['received'],
        discount_rate,
    ]
    for col, val in enumerate(values, 1):
        cell = ws_sum.cell(row=r_idx, column=col, value=val)
        cell.font = body_font
        cell.border = border
        if col == 1:
            cell.alignment = center
        elif col in (2, 3, 4):
            cell.alignment = center
            cell.number_format = num_fmt
        elif col in (5, 6, 7, 8):
            cell.alignment = right_align
            cell.number_format = num_fmt
        elif col == 9:
            cell.alignment = center
            cell.number_format = '0.0"%"'

# 합계 행
total_row = len(summary_rows) + 3
ws_sum.cell(total_row, 1, '합계').font = total_font
ws_sum.cell(total_row, 1).alignment = center
ws_sum.cell(total_row, 1).fill = total_fill
ws_sum.cell(total_row, 1).border = border

for col in range(2, 9):
    col_letter = get_column_letter(col)
    cell = ws_sum.cell(total_row, col)
    cell.value = f'=SUM({col_letter}3:{col_letter}{total_row-1})'
    cell.font = total_font
    cell.fill = total_fill
    cell.border = border
    if col in (2, 3, 4):
        cell.alignment = center
        cell.number_format = num_fmt
    else:
        cell.alignment = right_align
        cell.number_format = num_fmt

# 할인율 합계
disc_cell = ws_sum.cell(total_row, 9)
disc_cell.value = f'=ROUND(F{total_row}/E{total_row}*100,1)'
disc_cell.font = total_font
disc_cell.fill = total_fill
disc_cell.border = border
disc_cell.alignment = center
disc_cell.number_format = '0.0"%"'

# 열 너비
col_widths = [16, 12, 12, 12, 16, 14, 14, 14, 12]
for i, w in enumerate(col_widths, 1):
    ws_sum.column_dimensions[get_column_letter(i)].width = w

ws_sum.row_dimensions[1].height = 30
ws_sum.row_dimensions[2].height = 22

wb.save(FILE)
print(f'\n✅ 서머리 시트 생성 완료: {FILE}')