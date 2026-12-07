import requests
import pandas as pd
import json
import re
from bs4 import BeautifulSoup

CATEGORY_ID = 19130000
ORDER = "review"

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
}

url = f"https://ohou.se/store/category?category_id={CATEGORY_ID}&order={ORDER}"
print(f"📥 페이지 요청 중: {url}")
r = requests.get(url, headers=headers, timeout=20)
print(f"   응답 코드: {r.status_code}, 크기: {len(r.text):,} bytes")

# 디버그용: 응답을 파일로 저장 (문제 생기면 확인 가능)
with open("debug_response.html", "w", encoding="utf-8") as f:
    f.write(r.text)
print("   → debug_response.html 로 응답 저장 완료")

soup = BeautifulSoup(r.text, "html.parser")

# 1) Next.js의 __NEXT_DATA__ 찾기
next_data_tag = soup.find("script", id="__NEXT_DATA__")
if next_data_tag:
    print("✅ __NEXT_DATA__ 발견")
    data = json.loads(next_data_tag.string)
    # JSON을 통째로 저장해서 구조 확인
    with open("debug_nextdata.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("   → debug_nextdata.json 로 저장 (구조 확인용)")
else:
    print("❌ __NEXT_DATA__ 없음. debug_response.html 을 확인하세요.")
    # 다른 스크립트 태그에 JSON이 있는지 탐색
    scripts = soup.find_all("script")
    print(f"   전체 script 태그 수: {len(scripts)}")
    for i, s in enumerate(scripts[:5]):
        snippet = (s.string or "")[:200]
        if snippet.strip():
            print(f"   [{i}] {snippet}")
    exit()

# 2) JSON 안에서 상품 리스트가 들어있을 만한 경로 자동 탐색
def find_products(obj, path=""):
    """재귀적으로 상품 배열로 보이는 리스트를 찾는다"""
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, list) and len(v) > 3:
                # 첫 요소가 dict이고 상품 같은 키가 있으면
                if isinstance(v[0], dict):
                    keys = set(v[0].keys())
                    score = len(keys & {"id", "name", "price", "review_count",
                                        "review_rating", "image_url",
                                        "thumbnail_url", "brand_name"})
                    if score >= 2:
                        found.append((path + "." + k, v, score))
            found.extend(find_products(v, path + "." + k))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            found.extend(find_products(item, path + f"[{i}]"))
    return found

candidates = find_products(data)
candidates.sort(key=lambda x: (-x[2], -len(x[1])))

if not candidates:
    print("❌ 상품 리스트를 못 찾았습니다. debug_nextdata.json 을 저한테 보내주세요.")
    exit()

best_path, products, score = candidates[0]
print(f"✅ 상품 리스트 발견: 경로={best_path}, 개수={len(products)}, 점수={score}")
print(f"   첫 상품의 키들: {list(products[0].keys())[:15]}")

# 3) 표로 정리
rows = []
for p in products:
    rows.append({
        "브랜드": p.get("brand_name") or (p.get("brand") or {}).get("name", ""),
        "상품명": p.get("name") or p.get("title", ""),
        "판매가": p.get("price") or p.get("sale_price", ""),
        "할인율": p.get("discount_rate", ""),
        "평점": p.get("review_rating") or p.get("rating", ""),
        "리뷰수": p.get("review_count") or p.get("reviews_count", ""),
        "이미지URL": p.get("image_url") or p.get("thumbnail_url", "") or p.get("image", ""),
        "상품ID": p.get("id", ""),
        "상품링크": f"https://ohou.se/productions/{p.get('id','')}/selling" if p.get("id") else "",
    })

df = pd.DataFrame(rows)
df["리뷰수_정렬"] = pd.to_numeric(df["리뷰수"], errors="coerce").fillna(0)
df = df.sort_values("리뷰수_정렬", ascending=False).drop(columns=["리뷰수_정렬"])
df.to_excel("ohou_multitap.xlsx", index=False)
print(f"\n🎉 완료! 총 {len(df)}개 → ohou_multitap.xlsx 저장")
print("\n[상위 5개 미리보기]")
print(df.head(5).to_string())
