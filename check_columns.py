import pandas as pd

FILE_PATH = r"C:\Users\User\Documents\전체진행스타일_2025_v.0.1_합본 (251228 업데이트)11.csv"

print("=" * 60)
print("  CSV 헤더 구조 확인")
print("=" * 60)

for row_idx in range(10):
    try:
        df = pd.read_csv(
            FILE_PATH, encoding='cp949', header=row_idx,
            nrows=0, low_memory=False, on_bad_lines='skip'
        )
        cols = [str(c).strip() for c in df.columns]
        print(f"\n[header={row_idx}] 컬럼 앞 15개:")
        for i, c in enumerate(cols[:15]):
            print(f"  [{i}] {c}")
        print(f"  ... 총 {len(cols)}개")
    except Exception as e:
        print(f"[header={row_idx}] 오류: {e}")