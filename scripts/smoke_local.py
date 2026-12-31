"""수집 흐름을 실제로 한 번 돌린다: 페이지 받기 → 추출 → 엑셀 저장 → 완료 판정.

사이트 대신 이 PC 의 임시 서버를 쓰므로 외부 접속이 없다. 클라우드 세션에서도 돈다.

    python scripts/smoke_local.py
"""
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openpyxl import load_workbook

from export_excel import CrawlIncomplete, export_to_excel
from utils import plain_get

ITEMS = [{"제목": f"공고 {i}", "가격": 1000 * i} for i in range(1, 6)]
PAGES = {"/1": (ITEMS[:3], "/2"), "/2": (ITEMS[3:], None)}


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in PAGES:
            self.send_error(404)
            return
        items, following = PAGES[self.path]
        rows = "".join(f'<li class="item"><b>{r["제목"]}</b><i>{r["가격"]}</i></li>' for r in items)
        link = f'<a class="next" href="{following}">다음</a>' if following else ""
        body = f'<html><meta charset="utf-8"><body><ul>{rows}</ul>{link}</body></html>'.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def crawl(base: str) -> list[dict]:
    rows, path = [], "/1"
    while path:
        page = plain_get(base + path)
        assert page.status == 200, f"{path}: HTTP {page.status}"
        rows += [{"제목": li.css("b::text").get(), "가격": int(li.css("i::text").get())} for li in page.css("li.item")]
        path = page.css("a.next::attr(href)").get()
    return rows


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        rows = crawl(f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
    assert rows == ITEMS, f"수집 결과가 다르다: {rows}"

    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "crawl_result.xlsx")
        export_to_excel(rows, path, expected=len(ITEMS))
        book = load_workbook(path)
        saved = [list(r) for r in book.active.iter_rows(values_only=True)]
        book.close()
        assert saved == [["제목", "가격"], *([r["제목"], r["가격"]] for r in ITEMS)], f"엑셀 내용이 다르다: {saved}"

        # 덜 받은 결과를 완료로 넘기면 안 된다
        try:
            export_to_excel(rows[:2], path, expected=len(ITEMS))
        except CrawlIncomplete:
            pass
        else:
            raise AssertionError("5건 중 2건만 받았는데 완료로 판정했다")
    print(f"[스모크 통과] 2페이지 {len(rows)}건 수집·엑셀 저장·미완료 감지")


if __name__ == "__main__":
    main()
