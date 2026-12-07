"""
센터원 운영현황 백업자료에서 '2-2자료백업' 시트를 수집하여
하나의 엑셀 파일에 년월별 시트로 합치는 스크립트

실행 방법:
  1. Python이 설치되어 있어야 합니다.
  2. 터미널(명령 프롬프트)에서 아래 명령으로 필요 라이브러리 설치:
       pip install openpyxl
  3. 이 스크립트를 실행:
       python merge_2_2_sheets.py
  4. 완료 후 같은 폴더에 '2-2자료백업_통합.xlsx' 파일이 생성됩니다.
"""

import os
import glob
import re
import openpyxl
from copy import copy

# ── 설정 ──────────────────────────────────────────────────
BASE_DIR    = r"C:\Users\User\Documents\센터원"
SHEET_NAME  = "2-2자료백업"
OUTPUT_FILE = r"C:\Users\User\Documents\센터원\2-2자료백업_통합.xlsx"
# ──────────────────────────────────────────────────────────


def copy_sheet(src_sheet, dst_wb, new_title):
    """src_sheet의 내용·서식을 dst_wb의 새 시트로 복사."""
    dst_sheet = dst_wb.create_sheet(title=new_title)

    # 열 너비 복사
    for col_letter, col_dim in src_sheet.column_dimensions.items():
        dst_sheet.column_dimensions[col_letter].width = col_dim.width

    # 행 높이 복사
    for row_num, row_dim in src_sheet.row_dimensions.items():
        dst_sheet.row_dimensions[row_num].height = row_dim.height

    # 병합 셀 복사
    for merge in src_sheet.merged_cells.ranges:
        dst_sheet.merge_cells(str(merge))

    # 셀 값·서식 복사
    for row in src_sheet.iter_rows():
        for cell in row:
            dst_cell = dst_sheet.cell(row=cell.row, column=cell.column, value=cell.value)
            if cell.has_style:
                dst_cell.font      = copy(cell.font)
                dst_cell.border    = copy(cell.border)
                dst_cell.fill      = copy(cell.fill)
                dst_cell.number_format = cell.number_format
                dst_cell.protection   = copy(cell.protection)
                dst_cell.alignment    = copy(cell.alignment)

    return dst_sheet


def extract_year_month(filepath):
    """파일명에서 년월 추출 → 'YYYYMM' 형식 반환. 실패 시 None."""
    filename = os.path.basename(filepath)
    # 패턴: 23년01월, 2023년01월, 23년1월 등 모두 허용
    m = re.search(r'(\d{2,4})년(\d{1,2})월', filename)
    if m:
        year_part = m.group(1)
        month_part = m.group(2).zfill(2)
        if len(year_part) == 2:
            year_part = "20" + year_part
        return f"{year_part}{month_part}"   # 예: "202301"
    return None


def main():
    # 대상 파일 수집: 2023년~2026년 폴더 → 23년01월 등 월 폴더 → *_운영현황 백업자료.xlsx
    pattern = os.path.join(BASE_DIR, "20[0-9][0-9]년", "*", "*_운영현황 백업자료.xlsx")
    files = sorted(glob.glob(pattern))

    if not files:
        print(f"[오류] 파일을 찾을 수 없습니다. 경로를 확인하세요:\n  {pattern}")
        return

    print(f"총 {len(files)}개 파일 발견\n")

    out_wb = openpyxl.Workbook()
    out_wb.remove(out_wb.active)   # 기본 Sheet 제거

    success, skipped = 0, 0

    for fpath in files:
        ym = extract_year_month(fpath)
        if not ym:
            print(f"  [건너뜀] 년월 추출 실패: {fpath}")
            skipped += 1
            continue

        # 시트 이름 중복 방지
        sheet_title = ym
        suffix = 1
        while sheet_title in out_wb.sheetnames:
            sheet_title = f"{ym}_{suffix}"
            suffix += 1

        try:
            src_wb = openpyxl.load_workbook(fpath, data_only=True)
        except Exception as e:
            print(f"  [오류] 파일 열기 실패 ({os.path.basename(fpath)}): {e}")
            skipped += 1
            continue

        if SHEET_NAME not in src_wb.sheetnames:
            print(f"  [없음] '{SHEET_NAME}' 시트 없음: {os.path.basename(fpath)}")
            src_wb.close()
            skipped += 1
            continue

        src_sheet = src_wb[SHEET_NAME]
        copy_sheet(src_sheet, out_wb, sheet_title)
        src_wb.close()
        print(f"  [완료] {sheet_title}  ← {os.path.basename(fpath)}")
        success += 1

    if success == 0:
        print("\n복사된 시트가 없습니다. 종료합니다.")
        return

    out_wb.save(OUTPUT_FILE)
    print(f"\n✅ 저장 완료: {OUTPUT_FILE}")
    print(f"   성공 {success}개 / 건너뜀 {skipped}개")


if __name__ == "__main__":
    main()