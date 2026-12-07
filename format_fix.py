"""
2-2자료백업_통합.xlsx 의 모든 시트에
- 폰트: 맑은 고딕
- 가로 줄맞춤: 가운데 (center)
- 세로 줄맞춤: 가운데 (center)
를 적용하는 스크립트

실행:
    python format_fix.py
"""

import openpyxl
from openpyxl.styles import Font, Alignment
from copy import copy

FILE = r"C:\Users\User\Documents\센터원\2-2자료백업_통합.xlsx"

wb = openpyxl.load_workbook(FILE)

for sheet_name in wb.sheetnames:
    ws = wb[sheet_name]
    for row in ws.iter_rows():
        for cell in row:
            # 폰트: 맑은 고딕, 나머지 속성(크기·볼드·색상 등) 유지
            existing = cell.font
            cell.font = Font(
                name="맑은 고딕",
                size=existing.size,
                bold=existing.bold,
                italic=existing.italic,
                underline=existing.underline,
                color=existing.color,
            )
            # 줄맞춤: 가로·세로 가운데, 나머지 속성 유지
            existing_align = cell.alignment
            cell.alignment = Alignment(
                horizontal="center",
                vertical="center",
                wrap_text=existing_align.wrap_text,
            )
    print(f"  적용 완료: {sheet_name}")

wb.save(FILE)
print(f"\n✅ 저장 완료: {FILE}")