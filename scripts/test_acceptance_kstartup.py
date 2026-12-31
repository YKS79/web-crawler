"""인수 테스트: K-Startup 모집중 사업공고 고정 스크립트 (crawlers/www_k-startup_go_kr.py).

사람이 검토해 확정한 완료 기준이다. 구현하는 쪽이 이 파일을 고쳐서 통과시키면 안 된다.
네트워크를 쓰지 않는다. HTML 은 2026-12-31 에 본 실제 페이지 구조를 본떠 만든 가짜 값이다.

약속하는 형태:
    collect(fetch, keywords=(), details=False) -> list[dict]
        fetch(url) 은 그 주소의 HTML 문자열을 돌려준다.
    SCHEMA — export_to_excel 에 넘길 검사 규칙
"""
import importlib.util
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "crawlers" / "www_k-startup_go_kr.py"
sys.path.insert(0, str(ROOT / "scripts"))
from export_excel import CrawlIncomplete, export_to_excel

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="K-Startup 스크립트를 아직 만들지 않았다")

PER_PAGE = 15
EMPTY = '<li class="notice"><p>등록된 데이터가 없습니다.</p></li>'


def _load():
    spec = importlib.util.spec_from_file_location("kstartup", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _item(sn: int, title: str = "") -> str:
    return f"""<li class="notice"><div class="inner"><div class="right">
      <div class="top"><span class="flag agency"> 공공</span><span class="flag type07">
        글로벌</span><span class="flag day">D-26</span></div>
      <div class="middle"><a href="javascript:go_view({sn});"><div class="tit_wrap">
        <p class="tit">{title or f"창업 지원 공고 {sn}"}</p><span class="new">새로운게시글</span></div></a></div>
      <div class="bottom">
        <span class="list"><i class="xi-info-o"></i>액셀러레이팅 사업</span>
        <span class="list"><i class="xi-info-o"></i>창업진흥원</span>
        <span class="list"><i class="xi-info-o"></i>등록일자 2026-12-29</span>
        <span class="list"><i class="xi-info-o"></i>시작일자 2026-12-30</span>
        <span class="list"><i class="xi-info-o"></i>마감일자 2027-01-26</span>
        <span class="list"><i class="xi-info-o"></i>조회 5,789</span></div></div>
      <div class="left"><button onclick="javascript:go_view_blank({sn});"></button></div></div></li>"""


DETAIL = """<ul><li class="dot_list"><p class="tit">지원분야</p><p class="txt">글로벌</p></li>
  <li class="dot_list"><p class="tit">지역</p><p class="txt">전국</p></li>
  <li class="dot_list"><p class="tit">접수기간</p><p class="txt">2026-12-30 ~ 2027-01-26\xa016:00</p></li></ul>"""


class Site:
    """가짜 K-Startup. 페이지 번호는 실제처럼 앞의 다섯 개만 보여 준다."""

    def __init__(self, items: list[str]):
        self.pages = [items[i:i + PER_PAGE] for i in range(0, len(items), PER_PAGE)] or [[EMPTY]]
        self.list_calls, self.detail_calls = [], []

    def fetch(self, url: str) -> str:
        query = parse_qs(urlparse(url).query)
        if "pbancSn" in query:
            self.detail_calls.append(query["pbancSn"][0])
            return f"<html><body>{DETAIL}</body></html>"
        number = int(query.get("page", ["1"])[0])
        self.list_calls.append(number)
        assert len(self.list_calls) <= len(self.pages) + 2, "마지막 페이지를 지나서도 계속 요청한다"
        items = self.pages[number - 1] if number <= len(self.pages) else [EMPTY]
        pager = "".join(f'<a href="#none" onclick="fn_egov_link_page({n}); return false;">{n}</a>'
                        for n in range(1, min(len(self.pages), 5) + 1))
        return f'<html><body><div id="bizPbancList"><ul>{"".join(items)}</ul></div>{pager}</body></html>'


def _site(count: int) -> Site:
    return Site([_item(180000 - i) for i in range(count)])


def test_row_has_clean_values():
    row = _load().collect(_site(1).fetch)[0]
    assert row["공고번호"] == "180000"
    assert row["제목"] == "창업 지원 공고 180000"      # '새로운게시글' 이 섞이지 않는다
    assert row["지원분야"] == "글로벌"                # 앞에 있는 기관구분 '공공' 이 아니다
    assert row["시작일자"] == "2026-12-30"            # 등록일자가 아니다
    assert row["마감일자"] == "2027-01-26"
    query = parse_qs(urlparse(row["상세URL"]).query)
    assert row["상세URL"].startswith("https://www.k-startup.go.kr/")
    assert (query["schM"], query["pbancSn"]) == (["view"], ["180000"])


@pytest.mark.parametrize("count", [1, 15, 16, 45, 100])
def test_collects_every_page(count):
    """100건은 7페이지다. 화면에 보이는 5페이지에서 멈추면 25건이 빠진다."""
    rows = _load().collect(_site(count).fetch)
    assert [r["공고번호"] for r in rows] == [str(180000 - i) for i in range(count)]


def test_duplicate_between_pages_is_merged():
    """수집 중에 새 공고가 올라오면 앞 페이지의 마지막 공고가 다음 페이지에 다시 나온다."""
    items = [_item(180000 - i) for i in range(20)]
    items.insert(15, items[14])
    rows = _load().collect(Site(items).fetch)
    assert len(rows) == len({r["공고번호"] for r in rows}) == 20


def test_no_open_notices_is_an_empty_result():
    assert _load().collect(_site(0).fetch) == []


def test_unexpected_page_is_not_reported_as_empty():
    """차단 페이지나 개편된 페이지를 '공고 0건' 으로 넘기면 안 된다."""
    with pytest.raises(CrawlIncomplete):
        _load().collect(lambda url: "<html><body>접근이 제한되었습니다</body></html>")


def test_keywords_match_any_ignoring_space_and_case():
    site = Site([_item(3, "AI 바우처 지원"), _item(2, "수출 지원 사업"), _item(1, "입주기업 모집")])
    rows = _load().collect(site.fetch, keywords=["ai바우처", "수출"])
    assert [r["공고번호"] for r in rows] == ["3", "2"]


def test_details_are_off_by_default():
    site = _site(3)
    _load().collect(site.fetch)
    assert site.detail_calls == []


def test_details_are_fetched_only_for_matching_rows():
    site = Site([_item(3, "수출 지원 사업"), _item(2, "입주기업 모집")])
    rows = _load().collect(site.fetch, keywords=["수출"], details=True)
    assert site.detail_calls == ["3"]
    assert rows[0]["지역"] == "전국"
    assert rows[0]["접수기간"] == "2026-12-30 ~ 2027-01-26 16:00"


def test_result_passes_the_excel_check(tmp_path):
    module = _load()
    rows = module.collect(_site(20).fetch)
    assert export_to_excel(rows, str(tmp_path / "out.xlsx"), expected=20, schema=module.SCHEMA)


def test_recrawl_skill_lists_the_script():
    text = (ROOT / ".claude/skills/recrawl/SKILL.md").read_text(encoding="utf-8")
    assert "crawlers/www_k-startup_go_kr.py" in text
