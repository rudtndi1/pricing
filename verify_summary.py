"""
서머리 시트 값과 각 월별 원본 시트를 직접 비교하여 오차 검증
"""

import openpyxl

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

def find_count_in_row(ws, row_num):
    for col in range(1, ws.max_column + 1):
        val = ws.cell(row_num, col).value
        if isinstance(val, (int, float)) and val > 0:
            return val
    return 0

print("파일 불러오는 중...")
wb = openpyxl.load_workbook(FILE, data_only=True)

# 서머리 시트 읽기
ws_sum = wb['서머리']
summary_data = {}
for row in ws_sum.iter_rows(min_row=3, values_only=True):
    if row[0] is None or row[0] == '합계':
        continue
    summary_data[row[0]] = {
        'total':    to_number(row[1]),
        'holiday':  to_number(row[2]),
        'weekday':  to_number(row[3]),
        'total_fee':to_number(row[4]),
        'discount': to_number(row[5]),
        'real_fee': to_number(row[6]),
        'received': to_number(row[7]),
    }

# 각 원본 시트와 비교
errors = []
ok_count = 0

for sheet_name in wb.sheetnames:
    if sheet_name == '서머리':
        continue

    ws = wb[sheet_name]

    total_count   = find_count_in_row(ws, 1)
    holiday_count = find_count_in_row(ws, 2)
    weekday_count = find_count_in_row(ws, 3)

    total_fee = discount = real_fee = received = 0
    for row in ws.iter_rows(min_row=5, values_only=True):
        if row[0] is None:
            continue
        total_fee += to_number(row[7])
        discount  += to_number(row[8])
        real_fee  += to_number(row[9])
        received  += to_number(row[10])

    actual = {
        'total':     int(total_count),
        'holiday':   int(holiday_count),
        'weekday':   int(weekday_count),
        'total_fee': total_fee,
        'discount':  discount,
        'real_fee':  real_fee,
        'received':  received,
    }

    if sheet_name not in summary_data:
        errors.append(f"[없음] 서머리에 '{sheet_name}' 시트가 없음")
        continue

    s = summary_data[sheet_name]
    sheet_ok = True
    for key in actual:
        diff = abs(actual[key] - s[key])
        if diff > 1:  # 1원 이하 오차는 허용
            label = {
                'total': '전체건수', 'holiday': '휴일건수', 'weekday': '평일건수',
                'total_fee': '총주차요금', 'discount': '할인금액',
                'real_fee': '실주차요금', 'received': '받은금액'
            }[key]
            errors.append(
                f"[오류] {sheet_name} / {label}: "
                f"서머리={s[key]:,.0f}  실제={actual[key]:,.0f}  차이={diff:,.0f}"
            )
            sheet_ok = False

    if sheet_ok:
        ok_count += 1
        print(f"  [정상] {sheet_name}")

print(f"\n{'='*50}")
if errors:
    print(f"❌ 오류 {len(errors)}건 발견:\n")
    for e in errors:
        print(f"  {e}")
else:
    print(f"✅ 전체 {ok_count}개 시트 모두 정상! 서머리 값이 정확합니다.")
print('='*50)