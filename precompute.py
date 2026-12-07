"""
precompute.py - ACE 하드웨어 사전계산 스크립트

[필터 조건]
  1. 일회성구매조건 = N
  2. 상품상태 NOT IN ['발주중단', '중단']

[실행 방법]
  cd C:\crawler
  python precompute.py
"""

import pandas as pd
import numpy as np
import json
import os
from datetime import datetime

# ============================================================
# [설정]
# ============================================================
FILE_PATH   = r"C:\Users\User\Documents\전체진행스타일_2025_v.0.1_합본 (251228 업데이트)11.csv"
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_data.json")

TARGET_MARGIN_RATE = 21.6
EXCLUDE_STATUS     = ['발주중단', '중단']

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

TAB3_DATA = {
    "total_target_26": 48500486785,
    "total_margin_rate_26": 17.0,
    "total_margin_amt_26": 8245082753,
    "target_margin_rate": 17.0,
    "monthly_plan": [
        {"month":1,"month_name":"1월(비수기)","season":"비수기","event":"설날 정리정돈 특가 / 겨울 마무리 재고정리","target_26":2063940829,"target_margin_rate":22.89,"target_margin_amt":472436056,"actual_25":1696436111,"growth_pct":21.7},
        {"month":2,"month_name":"2월(비수기)","season":"비수기","event":"봄맞이 인테리어 준비 기획전","target_26":2824088664,"target_margin_rate":19.28,"target_margin_amt":544484294,"actual_25":2495796126,"growth_pct":13.2},
        {"month":3,"month_name":"3월(성수기시작)","season":"성수기시작","event":"봄 DIY 시즌 오픈 행사 / 이사철 특수","target_26":3760760892,"target_margin_rate":16.5,"target_margin_amt":620525547,"actual_25":2300938297,"growth_pct":63.4},
        {"month":4,"month_name":"4월(성수기)","season":"성수기","event":"봄 성수기 인테리어 대전 / 신학기 특수","target_26":4170060397,"target_margin_rate":15.16,"target_margin_amt":632181156,"actual_25":1631825759,"growth_pct":155.5},
        {"month":5,"month_name":"5월(성수기)","season":"성수기","event":"가정의 달 기획전 / 어린이날 선물 코너","target_26":4209329111,"target_margin_rate":16.09,"target_margin_amt":677281054,"actual_25":2332317825,"growth_pct":80.5},
        {"month":6,"month_name":"6월(성수기)","season":"성수기","event":"여름 준비 냉방·전기용품 특가","target_26":4231853253,"target_margin_rate":16.17,"target_margin_amt":684290671,"actual_25":2072088857,"growth_pct":104.2},
        {"month":7,"month_name":"7월(준성수기)","season":"준성수기","event":"장마 대비 방수·보수 자재 행사","target_26":4427754334,"target_margin_rate":17.06,"target_margin_amt":755374889,"actual_25":1909321389,"growth_pct":131.9},
        {"month":8,"month_name":"8월(준성수기)","season":"준성수기","event":"여름 마감 재고정리 / 가을 준비 기획","target_26":4292491724,"target_margin_rate":16.68,"target_margin_amt":715987620,"actual_25":1818293376,"growth_pct":136.1},
        {"month":9,"month_name":"9월(성수기)","season":"성수기","event":"가을 인테리어 리모델링 행사","target_26":4445480253,"target_margin_rate":16.95,"target_margin_amt":753508903,"actual_25":2068385381,"growth_pct":114.9},
        {"month":10,"month_name":"10월(성수기)","season":"성수기","event":"추석 선물세트 / 가을 DIY 대전","target_26":4923713551,"target_margin_rate":17.37,"target_margin_amt":855249044,"actual_25":2223530447,"growth_pct":121.4},
        {"month":11,"month_name":"11월(준비수기)","season":"준비수기","event":"연말 인테리어 마감 특가","target_26":4698561781,"target_margin_rate":17.24,"target_margin_amt":810032051,"actual_25":2215490465,"growth_pct":112.1},
        {"month":12,"month_name":"12월(비수기)","season":"비수기","event":"겨울 난방·안전용품 특가 / 연말 재고정리","target_26":4452451996,"target_margin_rate":16.2,"target_margin_amt":721297223,"actual_25":1634257713,"growth_pct":172.4},
    ],
    "category_plan": [
        {"category":"공구","actual_25":4279484690,"target_26":7500000000,"gap":3220515310,"growth_pct":75.3,"margin_rate_26":26.42,"margin_rate_25":32.85,"monthly_target":{"1":449726679,"2":410492073,"3":554496346,"4":559625320,"5":613211152,"6":612164529,"7":696354924,"8":675290660,"9":686366418,"10":810328468,"11":734701258,"12":697242173},"monthly_actual_25":{"1":238022047,"2":279741181,"3":379386047,"4":358872564,"5":295410176,"6":493514166,"7":435065302,"8":363120591,"9":360868585,"10":323468324,"11":426217886,"12":325797821}},
        {"category":"하드웨어","actual_25":917325847,"target_26":1175000000,"gap":257674153,"growth_pct":28.1,"margin_rate_26":33.27,"margin_rate_25":38.69,"monthly_target":{"1":78959974,"2":71477793,"3":88307721,"4":88653511,"5":91019694,"6":95018517,"7":109924232,"8":105598710,"9":107480667,"10":119230293,"11":113189604,"12":106139286},"monthly_actual_25":{"1":70411626,"2":88122704,"3":95299211,"4":69209196,"5":65197597,"6":75140282,"7":73398363,"8":76094685,"9":74631214,"10":77310630,"11":80038646,"12":72471693}},
        {"category":"배관자재","actual_25":190376091,"target_26":485000000,"gap":294623909,"growth_pct":154.8,"margin_rate_26":20.36,"margin_rate_25":35.63,"monthly_target":{"1":20091087,"2":18517612,"3":34470258,"4":35080189,"5":44812587,"6":40000551,"7":44319856,"8":44199832,"9":44390997,"10":61126411,"11":49432776,"12":48557844},"monthly_actual_25":{"1":10413992,"2":9613237,"3":11887103,"4":8969304,"5":7961397,"6":12475833,"7":10342773,"8":13807486,"9":20483155,"10":12433746,"11":36168529,"12":35819536}},
        {"category":"페인트/케미컬","actual_25":2564703794,"target_26":3620000000,"gap":1055296206,"growth_pct":41.1,"margin_rate_26":28.6,"margin_rate_25":34.9,"monthly_target":{"1":241885516,"2":222629170,"3":270776808,"4":273558555,"5":282688293,"6":297065867,"7":337208081,"8":322788991,"9":331514949,"10":364109915,"11":349839919,"12":325933937},"monthly_actual_25":{"1":6263096,"2":172224398,"3":201202793,"4":244992933,"5":253900526,"6":288677932,"7":233825254,"8":208032697,"9":249527453,"10":248638551,"11":250734355,"12":206683806}},
        {"category":"인테리어성자재","actual_25":4811195078,"target_26":10000000000,"gap":5188804922,"growth_pct":107.8,"margin_rate_26":16.8,"margin_rate_25":25.45,"monthly_target":{"1":425343261,"2":583445433,"3":771409641,"4":856882254,"5":872363828,"6":879353300,"7":910367123,"8":880738461,"9":917284984,"10":1013589738,"11":971847966,"12":917374012},"monthly_actual_25":{"1":509889034,"2":618297199,"3":736806796,"4":208709925,"5":359840607,"6":361470042,"7":324439649,"8":385315400,"9":285800661,"10":310739339,"11":410080676,"12":299805750}},
        {"category":"전기/조명","actual_25":2359456366,"target_26":3150000000,"gap":790543634,"growth_pct":33.5,"margin_rate_26":23.26,"margin_rate_25":28.54,"monthly_target":{"1":188838280,"2":186883699,"3":228608155,"4":237426393,"5":263464472,"6":274086685,"7":287119020,"8":273170470,"9":289794950,"10":322237937,"11":311868331,"12":286501606},"monthly_actual_25":{"1":115888251,"2":165113758,"3":121240676,"4":122509077,"5":404836576,"6":295766290,"7":292933321,"8":139699829,"9":135096410,"10":246796211,"11":208726102,"12":110849865}},
        {"category":"생활용품/아웃도어/가전","actual_25":2773835694,"target_26":1630000000,"gap":-1143835694,"growth_pct":-41.2,"margin_rate_26":24.89,"margin_rate_25":23.49,"monthly_target":{"1":87661989,"2":82802650,"3":118194106,"4":120808052,"5":140102764,"6":136532903,"7":149591277,"8":145495362,"9":149448053,"10":182658045,"11":162414818,"12":154289982},"monthly_actual_25":{"1":100640905,"2":641495839,"3":73386864,"4":94831025,"5":503715003,"6":82400693,"7":79730258,"8":143147455,"9":130178240,"10":747987292,"11":84146654,"12":92175466}},
        {"category":"원예/애완","actual_25":142013586,"target_26":265000000,"gap":122986414,"growth_pct":86.6,"margin_rate_26":38.15,"margin_rate_25":42.14,"monthly_target":{"1":14858468,"2":13740124,"3":19386697,"4":19672060,"5":22322600,"6":21861286,"7":24464991,"8":23807915,"9":24268782,"10":29436294,"11":26215620,"12":24965161},"monthly_actual_25":{"1":6910338,"2":6905712,"3":13911211,"4":16386314,"5":12467665,"6":15977471,"7":14061947,"8":16390898,"9":12380315,"10":11355517,"11":8988512,"12":6277686}},
        {"category":"자동차용품","actual_25":47288041,"target_26":80000000,"gap":32711959,"growth_pct":69.2,"margin_rate_26":45.05,"margin_rate_25":37.59,"monthly_target":{"1":4684053,"2":4241484,"3":5907838,"4":5949441,"5":6591090,"6":6492655,"7":7432170,"8":7235829,"9":7317526,"10":8798410,"11":7852793,"12":7496711},"monthly_actual_25":{"1":2639265,"2":2716202,"3":1997742,"4":1441613,"5":1428162,"6":1412506,"7":1595384,"8":2444327,"9":7982371,"10":10092867,"11":7773645,"12":5763957}},
        {"category":"건축용 잡자재","actual_25":2380004698,"target_26":4000000000,"gap":1619995302,"growth_pct":68.1,"margin_rate_26":23.25,"margin_rate_25":23.19,"monthly_target":{"1":238209760,"2":233380803,"3":290792280,"4":300884143,"5":334446485,"6":345176897,"7":365397011,"8":348788983,"9":367730974,"10":413874501,"11":395792851,"12":365525314},"monthly_actual_25":{"1":179376460,"2":196613815,"3":205060991,"4":232674363,"5":146448995,"6":191561373,"7":184968502,"8":195470987,"9":237840779,"10":223864607,"11":231617904,"12":154505922}},
        {"category":"건축자재","actual_25":3702677862,"target_26":16595486785,"gap":12892808923,"growth_pct":348.2,"margin_rate_26":5.13,"margin_rate_25":12.73,"monthly_target":{"1":313681763,"2":996477824,"3":1378411043,"4":1671520477,"5":1538306146,"6":1524100063,"7":1495575650,"8":1465376511,"9":1519881952,"10":1598323539,"11":1575405846,"12":1518425970},"monthly_actual_25":{"1":282329463,"2":293096896,"3":455054708,"4":264166966,"5":263327593,"6":250495445,"7":246662873,"8":260226701,"9":538423183,"10":168391795,"11":442019583,"12":238482656}},
        {"category":"임직원 기획전","actual_25":0,"target_26":1500000000,"gap":1500000000,"growth_pct":0,"margin_rate_26":10.0,"margin_rate_25":0,"monthly_target":{"1":610559267,"2":319143100,"3":570297633,"4":150000000,"5":61055927,"6":31914310,"7":57029763,"8":0,"9":0,"10":0,"11":0,"12":1550000000},"monthly_actual_25":{}},
    ]
}

# ============================================================
# [1단계] CSV 로드 (header=5, skiprows=[6,7])
# ============================================================
print("=" * 60)
print("  ACE 하드웨어 사전계산 스크립트")
print("=" * 60)
print("\n파일 로드 중...")

df = pd.read_csv(
    FILE_PATH, encoding='cp949',
    header=5, skiprows=[6, 7],
    low_memory=False, on_bad_lines='skip', thousands=','
)

# 컬럼명 정리 (줄바꿈 제거)
df.columns = [str(c).strip().replace('\n', '').replace('\r', '') for c in df.columns]
df = df.replace([' - ', ' $-  ', '-', ' -  ', '- ', '$-'], '0')
print(f"  전체 로드: {len(df):,}행")
print(f"  컬럼 앞 10개: {list(df.columns[:10])}")

# ============================================================
# [2단계] 컬럼명 탐지 (줄바꿈 제거 후 탐색)
# ============================================================
onetime_col = next((c for c in df.columns if '일회성' in str(c)), None)
status_col  = next((c for c in df.columns if '상품상태' in str(c) or '상품 상태' in str(c)), None)

print(f"\n컬럼 탐지:")
print(f"  일회성구매 컬럼 -> '{onetime_col}'")
print(f"  상품상태 컬럼   -> '{status_col}'")

if not onetime_col or not status_col:
    print("\n전체 컬럼 목록:")
    for i, c in enumerate(df.columns):
        print(f"  [{i}] '{c}'")
    raise SystemExit("컬럼명을 확인하세요.")

print(f"\n  '{status_col}' 값 분포:")
for val, cnt in df[status_col].value_counts().items():
    mark = " <- 제외" if val in EXCLUDE_STATUS else ""
    print(f"    '{val}': {cnt:,}건{mark}")

print(f"\n  '{onetime_col}' 값 분포:")
for val, cnt in df[onetime_col].value_counts().items():
    print(f"    '{val}': {cnt:,}건")

# ============================================================
# [3단계] 필터 적용
# ============================================================
print("\n필터 적용 중...")
mask_onetime = df[onetime_col].astype(str).str.strip().str.upper() == 'N'
mask_status  = ~df[status_col].astype(str).str.strip().isin(EXCLUDE_STATUS)
df_f = df[mask_onetime & mask_status].copy()

print(f"  필터 전: {len(df):,}행")
print(f"  필터 후: {len(df_f):,}행  (제외: {len(df)-len(df_f):,}행)")

# ============================================================
# [4단계] 수치 컬럼 전처리
# ============================================================
sale_cols = [c for c in df_f.columns if '실매출_' in c]
qty_cols  = [c for c in df_f.columns if '판매수량_' in c]

print(f"\n  실매출 컬럼 ({len(sale_cols)}개): {sale_cols}")

for col in sale_cols + qty_cols + ['매총율', '누적실매출_점B2B']:
    if col in df_f.columns:
        df_f[col] = pd.to_numeric(
            df_f[col].astype(str).str.replace(',','').str.replace('%','').str.strip(),
            errors='coerce'
        ).fillna(0)

# 월 컬럼 맵
month_col_map = {}
for col in sorted(sale_cols):
    suffix = col.replace('실매출_', '').strip()
    try:
        month = int(suffix) % 100
        if 1 <= month <= 12:
            month_col_map[month] = col
    except:
        continue

print(f"  월별 컬럼 맵: {month_col_map}")

if not month_col_map:
    print("\n실매출 월별 컬럼을 찾지 못했습니다.")
    raise SystemExit("컬럼명을 확인하세요.")

# ============================================================
# [5단계] TAB2 계산
# ============================================================
print("\nTAB2 계산 중...")

df_normal = df_f.copy()
if '누적실매출_점B2B' in df_normal.columns:
    df_normal = df_normal[df_normal['누적실매출_점B2B'].fillna(0) == 0]
print(f"  B2B 제외 후: {len(df_normal):,}행")

margin_col = '매총율' if '매총율' in df_normal.columns else None
cat_col    = '대분류' if '대분류' in df_normal.columns else None

# 연간 월별 요약
annual_summary_y = []
for m in range(1, 13):
    col = month_col_map.get(m)
    if not col:
        continue
    sub = df_normal.copy()
    sub['_sale'] = pd.to_numeric(sub[col].astype(str).str.replace(',',''), errors='coerce').fillna(0)
    total  = sub['_sale'].sum()
    avg_mg = sub.loc[sub['_sale'] > 0, margin_col].mean() if margin_col else 0
    avg_mg = float(avg_mg) if pd.notna(avg_mg) else 0
    annual_summary_y.append({
        "month": m, "month_name": MONTH_NAMES[m],
        "season": MONTH_SEASON[m], "event": MONTH_EVENT[m],
        "actual_25": round(total, 0), "avg_margin_25": round(avg_mg, 2),
    })

# 월별 TOP20 아이템
month_items = {}
for m in range(1, 13):
    col = month_col_map.get(m)
    if not col:
        continue
    sub = df_normal.copy()
    sub['_sale'] = pd.to_numeric(sub[col].astype(str).str.replace(',',''), errors='coerce').fillna(0)
    qty_col = col.replace('실매출_', '판매수량_')
    sub['_qty'] = pd.to_numeric(sub[qty_col].astype(str).str.replace(',',''), errors='coerce').fillna(0) if qty_col in sub.columns else 0
    sub = sub[sub['_sale'] > 0].sort_values('_sale', ascending=False).head(20)
    items = []
    for _, row in sub.iterrows():
        mg = float(row[margin_col]) if margin_col and pd.notna(row.get(margin_col)) else 0
        items.append({
            "name":     str(row.get('상품명', '')).strip(),
            "category": str(row.get(cat_col, '')).strip() if cat_col else '',
            "mid_cat":  str(row.get('중분류', '')).strip() if '중분류' in df_normal.columns else '',
            "sale":     round(float(row['_sale']), 0),
            "qty":      round(float(row['_qty']), 0),
            "margin":   round(mg, 1),
        })
    month_items[str(m)] = items
    print(f"  {m:2d}월: {len(items)}개 아이템")

# 월별 카테고리별 매출
month_cat = {}
for m in range(1, 13):
    col = month_col_map.get(m)
    if not col or not cat_col:
        continue
    sub = df_normal.copy()
    sub['_sale'] = pd.to_numeric(sub[col].astype(str).str.replace(',',''), errors='coerce').fillna(0)
    grp = sub.groupby(cat_col)['_sale'].sum().reset_index()
    if margin_col:
        mg_grp = sub[sub['_sale']>0].groupby(cat_col)[margin_col].mean().reset_index()
        mg_grp.columns = [cat_col, '_mg']
        grp = grp.merge(mg_grp, on=cat_col, how='left')
    grp = grp[grp['_sale'] > 0].sort_values('_sale', ascending=False)
    cats = []
    for _, row in grp.iterrows():
        mg = float(row['_mg']) if '_mg' in grp.columns and pd.notna(row.get('_mg')) else 0
        cats.append({
            "category": str(row[cat_col]),
            "sale":     round(float(row['_sale']), 0),
            "margin":   round(mg, 1),
        })
    month_cat[str(m)] = cats

# 마진율 위험 아이템
margin_risk = {}
for m in range(1, 13):
    col = month_col_map.get(m)
    if not col or not margin_col:
        continue
    sub = df_normal.copy()
    sub['_sale'] = pd.to_numeric(sub[col].astype(str).str.replace(',',''), errors='coerce').fillna(0)
    qty_col = col.replace('실매출_', '판매수량_')
    sub['_qty'] = pd.to_numeric(sub[qty_col].astype(str).str.replace(',',''), errors='coerce').fillna(0) if qty_col in sub.columns else 0
    sub = sub[(sub['_sale'] > 0) & (sub[margin_col] < TARGET_MARGIN_RATE)]
    sub = sub.sort_values('_sale', ascending=False).head(10)
    risks = []
    for _, row in sub.iterrows():
        mg = float(row[margin_col]) if pd.notna(row.get(margin_col)) else 0
        risks.append({
            "name":     str(row.get('상품명', '')).strip(),
            "category": str(row.get(cat_col, '')).strip() if cat_col else '',
            "mid_cat":  str(row.get('중분류', '')).strip() if '중분류' in df_normal.columns else '',
            "sale":     round(float(row['_sale']), 0),
            "qty":      round(float(row['_qty']), 0),
            "margin":   round(mg, 1),
        })
    margin_risk[str(m)] = risks

total_actual = int(sum(r["actual_25"] for r in annual_summary_y))
print(f"\n  TAB2 완료 | 연간 총 실매출(필터 후): {total_actual/1e8:.2f}억")

# ============================================================
# [6단계] JSON 저장
# ============================================================
result = {
    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    "filter_note":  "일회성구매조건=N + 상품상태(발주중단/중단) 제외 + B2B 제외",
    "tab2": {
        "total_actual_25_y": total_actual,
        "annual_summary_y":  annual_summary_y,
        "month_items":       month_items,
        "month_cat":         month_cat,
        "margin_risk_items": margin_risk,
    },
    "tab3": TAB3_DATA,
}

# JSON 직렬화용 타입 변환
def to_serializable(obj):
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    raise TypeError(f"Type {type(obj)} not serializable")

with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
    json.dump(result, f, ensure_ascii=False, indent=2, default=to_serializable)

print(f"\n{'='*60}")
print(f"  완료! 저장: {OUTPUT_PATH}")
print(f"  필터: 일회성구매조건=N + 발주중단/중단 제외 + B2B 제외")
print(f"  연간 총 실매출: {total_actual/1e8:.2f}억")
print(f"{'='*60}")
print("\n이제 ace_2026_app.py 를 실행하면 바로 반영됩니다!")