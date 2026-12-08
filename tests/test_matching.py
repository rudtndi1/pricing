"""상품 매칭 회귀 테스트.

L900 드론 키트가 도어락의 정밀 매칭으로 통과했던 문제를 막는다.
"""
import pytest

import naver_shopping as ns

NAME = "로그홈 디지털도어락 주키 무타공 L900"


def offer(title, price, shipping=0, mall="몰"):
    return {"title": title, "price": price, "shipping": shipping,
            "is_ad": False, "mall": mall, "image": "", "link": ""}


def titles(result):
    return [o["title"] for o in result["matches"]]


# ── 수정 1: 모델코드가 있어도 상품 종류는 필수 ─────────────────
def test_category_word_is_extracted():
    assert ns.category_words("로그홈 디지털도어락 주키 무타공 L900") == ["디지털도어락"]
    assert ns.category_words("로그홈 디지털 도어락 주키 무타공 L900") == ["도어락"]


def test_drone_propeller_kit_is_not_a_match():
    drone = offer("PRO SE 드론 프로펠러 블레이드 교체 키트 L900 1개", 12_000)
    lock = offer("로그홈 디지털 도어락 주키 무타공 L900 번호키", 69_000)
    r = ns.rank_offers([drone, lock], NAME)

    assert "PRO SE" not in " ".join(titles(r))
    assert all("드론" not in t for t in titles(r))
    assert r["cheapest"]["price"] == 69_000
    assert r["category"] == "디지털도어락"


def test_spacing_variant_of_the_same_product_matches():
    spaced = offer("로그홈 디지털 도어락 주키 무타공 L900 번호키 현관", 69_000)
    r = ns.rank_offers([spaced], NAME)
    assert r["ok"] is True
    assert r["matches"][0]["strict"] is True


def test_model_match_without_category_word_is_not_strict():
    multi = offer("L900 멀티탭 4구 3m 개별스위치", 9_000)
    r = ns.rank_offers([multi], NAME)
    assert r["matches"] == []
    assert r["ok"] is False


def test_modifiers_are_scored_not_required():
    plain = offer("에버넷 디지털 도어락 L900", 71_000)
    r = ns.rank_offers([plain], NAME)
    assert r["ok"] is True
    assert r["matches"][0]["strict"] is True


def test_generic_model_is_flagged():
    assert ns.is_generic_model("L900") is True
    assert ns.is_generic_model("A100") is True
    assert ns.is_generic_model("L201P") is False
    assert ns.is_generic_model("CR-13") is False


# ── 수정 3: 검색어 변형 ─────────────────────────────────────
def test_query_variants_never_use_a_bare_model():
    variants = ns.query_variants(NAME)
    assert "L900" not in variants
    assert any("L900" in q and "도어락" in q.replace(" ", "") for q in variants)


def test_query_variants_keep_the_category_word():
    cats = ns.category_words(NAME)
    for query in ns.query_variants(NAME):
        flat = query.replace(" ", "")
        assert any(c in flat for c in cats), query


def test_query_variants_start_with_the_full_name():
    variants = ns.query_variants(NAME)
    assert variants[0] == "로그홈 디지털도어락 주키 무타공 L900"
    assert len(variants) == len(set(variants))


# ── 수정 4: 제외어 ─────────────────────────────────────────
def test_accessory_listings_are_dropped():
    for title in ("도어락 L900 보호필름 2장", "도어락 L900 거치대",
                  "도어락 L900 충전기 어댑터"):
        r = ns.rank_offers([offer(title, 5_000)], NAME)
        assert r["matches"] == [], title


def test_bad_word_is_kept_when_the_product_name_uses_it():
    name = "드론 프로펠러 교체 키트"
    r = ns.rank_offers([offer("드론 프로펠러 교체 키트 세트", 30_000)], name)
    assert r["ok"] is True
    assert r["match_count"] == 1


# ── 수정 5: 최저가 이상 경고 ────────────────────────────────
def test_cheap_outlier_is_flagged_but_kept():
    name = "로그홈 디지털도어락 주키 무타공 L201P"
    offers = [offer("에버넷 도어락 L201P", 20_000),
              offer("에버넷 도어락 L201P 무타공", 120_000),
              offer("로그홈 도어락 L201P 푸시풀", 130_000)]
    r = ns.rank_offers(offers, name)

    assert r["suspicious"] is True
    assert "40%" in r["suspect_reason"]
    assert r["match_count"] == 3          # 제외하지 않는다
    assert r["cheapest"]["price"] == 20_000


def test_flag_compares_against_our_own_price():
    name = "로그홈 디지털도어락 주키 무타공 L201P"
    offers = [offer("에버넷 도어락 L201P", 70_000),
              offer("에버넷 도어락 L201P 무타공", 72_000),
              offer("로그홈 도어락 L201P 푸시풀", 74_000)]

    assert ns.rank_offers(offers, name, my_price=200_000)["suspicious"] is True
    assert ns.rank_offers(offers, name, my_price=150_000)["suspicious"] is False


def test_confidence_drops_one_step_when_flagged():
    name = "로그홈 디지털도어락 주키 무타공 L201P"
    clean = [offer("에버넷 도어락 L201P", p) for p in (100_000, 101_000, 102_000)]
    dirty = [offer("에버넷 도어락 L201P", 20_000)] + \
            [offer("에버넷 도어락 L201P", p) for p in (120_000, 130_000)]

    ok = ns.rank_offers(clean, name)
    bad = ns.rank_offers(dirty, name)
    assert ok["suspicious"] is False and bad["suspicious"] is True
    assert ok["confidence"] == "보통"          # 정밀 3건
    assert bad["confidence"] == "낮음"         # 한 단계 낮춤


def test_many_precise_matches_reach_high_confidence():
    name = "로그홈 디지털도어락 푸시풀 L201P"
    offers = [offer("에버넷 도어락 L201P", p) for p in
              (100_000, 101_000, 102_000, 103_000, 104_000, 105_000)]
    r = ns.rank_offers(offers, name)
    assert r["stage"] == "정밀"
    assert r["confidence"] == "높음"


# ── analyze 배선 ───────────────────────────────────────────
def test_analyze_passes_our_price_through(monkeypatch):
    offers = [offer("에버넷 도어락 L201P", 100_000),
              offer("에버넷 도어락 L201P 무타공", 110_000)]
    monkeypatch.setattr(ns, "fetch_offers", lambda query, session=None: offers)

    r = ns.analyze("로그홈 디지털도어락 주키 무타공 L201P", my_price=300_000)
    assert r["suspicious"] is True
    assert "자사 판매가" in r["suspect_reason"]


def _offers(*titles):
    return [{"title": t, "price": 10000, "shipping": 0, "mall": "몰",
             "is_ad": False, "product_id": t[:8]} for t in titles]


def test_brand_from_titles_that_all_share_it():
    matched = _offers("에버넷 L900 미니주키 도어락", "에버넷 L900 도어락 번호키",
                      "에버넷 L900 레버형 도어락", "에버넷 L900 현관 도어락",
                      "에버넷 L900 카드키 도어락")
    assert ns.market_brand(matched, ["도어락"]) == "에버넷"


def test_brand_needs_most_titles_not_just_a_few():
    # 5/12 만 '철판'으로 시작 — 우연일 수 있으므로 브랜드로 쓰지 않는다
    matched = _offers(*(["철판 파이프 CR-13 조선 용접봉"] * 5
                        + ["조선 선재 용접봉 CR-13"] * 4
                        + ["CR-13 조선 선재 아크 용접봉"] * 3))
    assert ns.market_brand(matched, ["용접봉"]) == ""


def test_brand_skips_model_codes_and_category_words():
    matched = _offers("CR-13 조선 선재 용접봉", "EN950 에버넷 도어락",
                      "도어락 에버넷 L900", "L900 에버넷 도어락")
    assert ns.market_brand(matched, ["도어락"]) == ""


class _Resp:
    def __init__(self, code):
        self.status_code = code
        self.text = ""
        self.encoding = None


class _FakeSession:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        return _Resp(self.codes.pop(0))


def test_get_page_retries_when_naver_throttles(monkeypatch):
    monkeypatch.setattr(ns.time, "sleep", lambda *_: None)
    session = _FakeSession([429, 200])
    assert ns._get_page(session, "http://x", {}).status_code == 200
    assert session.calls == 2


def test_get_page_gives_up_with_reason(monkeypatch):
    monkeypatch.setattr(ns.time, "sleep", lambda *_: None)
    session = _FakeSession([429, 429, 429])
    with pytest.raises(RuntimeError, match="HTTP 429"):
        ns._get_page(session, "http://x", {})
    assert session.calls == 3


def test_channel_prefix_is_not_a_category():
    # 'b2b 일반사'는 내부 구분 표기 — 종류 명사로 쓰면 어떤 제목도 통과하지 못한다
    assert ns.category_words("b2b 일반사_CV 25SQ*4C") == ["CV"]
    assert ns._has_category("TFR- CV 25SQ 4C 전선", ns.category_words("b2b 일반사_CV 25SQ*4C"))
    assert not ns._has_category("LED 직관 형광등", ns.category_words("b2b 일반사_CV 25SQ*4C"))
