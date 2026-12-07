# 작업 지시: 네이버 쇼핑 수집 결과에 상품 이미지 표시 + 링크 적중률 개선

## 0. 먼저 읽을 것 (배경)
이 폴더에는 다음 두 파일이 있고, 이 둘만 수정한다.
- `price_copilot.py` : Streamlit 앱 (붙여넣기 입력 → 가격 진단 → 묶음 전략 → 경쟁사 상세)
- `naver_shopping.py` : 네이버 쇼핑 수집 모듈 (`fetch_offers`, `parse_offers`, `_card_payload`, `rank_offers`, `analyze`)

**중요 제약 (이미 확인된 사실이므로 다시 조사하지 말고 그대로 전제로 삼을 것)**
1. 네이버 쇼핑 **검색 API는 2026-07-31 종료**됐다. `openapi.naver.com/v1/search/shop.json` 은 어떤 키로도 `404 / SE05` 를 반환한다. 공식 대체 API는 없다. 이 API를 쓰려는 시도는 즉시 중단할 것.
2. `search.shopping.naver.com`, `msearch.shopping.naver.com` 은 **requests와 headless 브라우저 모두 418로 차단**된다. 로그인·세션·프록시·봇 우회를 시도하지 말 것.
3. **유일하게 동작하는 무료 소스**는 다음 URL이다 (일반 requests + 브라우저 UA로 200):
   `https://m.search.naver.com/search.naver?where=m_shp&query=<urlencoded 검색어>`
   응답 HTML 안에 `배송비` 를 포함한 `li` 카드가 20여 개 들어 있고, 여기에 상품명·판매가·배송비·판매처·이미지·상품ID가 모두 있다.
4. 카드의 CSS 클래스명은 난독화되어 수시로 바뀐다(`li.ds9RptR1`, `div.E8UsNkHQ` 등). **클래스 선택자에 의존하는 파서를 새로 만들지 말고, 텍스트 순서 구조로 파싱**할 것.

## 1. 현재 증상 (사용자 보고)
- **결과가 실제 상품과 다르다**: 다른 용량/다른 구성 상품이 최저가로 잡힌다.
- **링크를 눌러도 상품 페이지가 안 열린다**: 현재 `https://search.shopping.naver.com/catalog/{nv_mid}` 를 조립해 넣고 있는데 적중률이 낮다.
- **이미지가 전혀 안 나온다**: 이미지 URL을 추출하지 않고 있다. 사용자는 이미지를 보고 "이게 진짜 그 상품인지" 눈으로 확인하고 싶어 한다.

## 2. 요구사항

### (1) 이미지 추출·표시
- 카드에서 대표 이미지 URL을 추출해 결과 dict에 `image` 키로 담는다. 아래를 모두 확인할 것:
  - `<img src>`, `<img data-src>`, `srcset`
  - `style="background-image:url(...)"`
  - `shopping-phinf.pstatic.net` / `pstatic` 계열 URL
- `//` 로 시작하는 프로토콜 상대 URL은 `https:` 를 붙인다. HTML 엔티티(`&amp;`)는 디코딩한다.
- Streamlit 표에서 `st.column_config.ImageColumn` 으로 표시한다. **경쟁사 상세 탭에도** 넣는다.
- 이미지가 없으면 빈칸으로 두고, 절대 추측/조립한 URL을 넣지 않는다.
- 이미지 로딩 실패가 앱 예외로 이어지지 않게 한다(값은 문자열 URL만; 요청은 Streamlit이 처리).

### (2) 링크 적중률
- 카드 안의 `<a href>` 를 **전부** 수집한 뒤 아래 우선순위로 링크를 고른다:
  1. 판매처/스마트스토어/브랜드스토어 실제 상품 URL
  2. `cr3.shopping.naver.com/v2/bridge/searchGate?nv_mid=...` (브라우저에서 리다이렉트로 동작)
  3. `https://search.shopping.naver.com/catalog/{nv_mid}` 조립
  4. `https://search.shopping.naver.com/search/all?query=<상품명>` (최후 수단)
- 조립/추출한 링크는 **반드시 검증**한다: `requests.get(..., allow_redirects=True)` 로 200이고 최종 URL이 네이버 상품/판매처 도메인인지 확인. 실패하면 다음 후보를 쓴다.
- 모든 후보가 실패하면 `링크 확인 불가`로 표시하고 **가짜 링크를 넣지 않는다**.
- 앱의 링크 컬럼은 `st.column_config.LinkColumn(display_text="보기")` 로 유지한다.

### (3) 매칭 정확도
- 상품명에서 뽑은 **규격·수량 숫자 토큰**(`40KG`, `9.5T`, `100장`, `M20` 등)이 제목에 **모두 포함**된 카드만 `정밀` 그룹으로 인정한다.
- 추가로 문자열 유사도(`difflib.SequenceMatcher` 또는 `rapidfuzz`)를 점수에 반영한다. 임계 미달이면 `완화` 단계로 내리고 화면에 경고를 표시한다.
- 중고/리퍼/렌탈/부품만/케이스만/샘플 카드는 제외한다.
- **광고 카드 비중이 높다.** 최저가를 뽑을 때 판매처가 `쿠팡`·`11번가` 같은 외부 몰인지, 네이버 판매처인지 구분해 표시할 것.
- `시장 최저가`는 반드시 `가격 + 배송비(착불 포함)` 기준으로 계산하고, `무료/3,500원/착불 12,000원` 표기를 모두 처리한다.
- 정밀 매칭이 3건 미만이면 결과를 신뢰도 `낮음`으로 표시하고 사용자에게 상품명 보강을 안내한다.

### (4) 눈으로 검증할 수 있는 UI
- 경쟁사 상세 탭에서 각 상품을 **[이미지 | 상품명 | 판매처 | 가격 | 배송비 | 합계(배송포함) | 링크]** 표로 보여준다.
- 각 행의 이미지를 보고 "최저가로 잡힌 상품이 진짜 동일 상품인지" 즉시 판단할 수 있어야 한다.
- 표는 합계 오름차순 정렬, 상위 15건까지.

## 3. 하지 말 것
- 유료 스크래핑 API 도입, 로그인 세션 재사용, 네이버 차단 우회 시도 금지.
- 기존 파일 삭제, API 키 하드코딩, `statistics`/`pandas` 외 새 무거운 의존성 추가 금지(`rapidfuzz`는 선택).
- 마진 진단·묶음 전략 로직(`diagnose`, `bundle_plan`)은 건드리지 말 것. 이번 작업 범위는 **수집/파싱/표시**다.
- 검증 없이 "완료"라고 보고하지 말 것.

## 4. 필수 검증 절차 (결과에 수치로 보고)
1. `py -3 -m py_compile naver_shopping.py price_copilot.py`
2. 실제 검색 1건을 파싱해 JSON으로 출력: `title / price / shipping / mall / image / link`
3. **이미지 3개**를 `requests.get` 으로 받아 `상태코드 200 + content-type: image/*` 인지 확인
4. **링크 3개**를 `requests.get(allow_redirects=True)` 로 받아 `200` 이고 최종 URL이 상품 페이지인지 확인
5. `streamlit.testing.v1.AppTest` 로 앱 실행 → 예외 0건, 이미지 컬럼 존재, 경쟁사 표에 이미지 URL이 채워졌는지 확인
6. 위 결과를 표로 요약 보고 (성공/실패 건수, 실패 사유 포함)

## 5. 완료 기준
- 경쟁사 상세 표에 **상품 이미지가 보이고**, 이미지를 눌러 상품 페이지가 열린다.
- 링크 클릭 시 실제 판매 페이지가 뜨며, 열리지 않는 링크는 "확인 불가"로 표기된다.
- 40kg 조회에 20kg 상품이 섞이지 않는다(규격 숫자 불일치 카드 제외).
- 앱이 예외 없이 실행되고 기존 가격 진단·묶음 전략 결과가 그대로 유지된다.
