import base64, datetime, hashlib, html, json, random, re, sys, time, unicodedata
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

MAX_PER_SITE = 12
CACHE_FILE = "cache.json"   # 사이트별 마지막 성공 결과 (접속 실패 시 대신 사용)
MAX_CACHE_DAYS = 2          # 이 일수보다 오래된 저장분은 쓰지 않음
MAX_BYTES = 5 * 1024 * 1024  # 한 페이지당 최대 다운로드 크기
MAX_SECONDS = 60             # 한 페이지당 최대 다운로드 시간
FILTER_POLITICS = False      # True로 바꾸면 아래 POLITICS_WORDS가 들어간 글도 제외

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# 사이트 설정: 막히는 사이트는 이 목록에서 지우거나 다른 사이트로 교체하면 됩니다.
# domain: 이 도메인(과 하위 도메인) 주소만 링크로 허용합니다.
SITES = [
    dict(name="클리앙", color="#0891b2", color_name="청록", domain="clien.net",
         url="https://www.clien.net/service/board/park",
         row="div.list_item", title="a.list_subject", views="span.hit", comments="span.rSymph05",
         link_re=r"/service/board/park/\d+"),
    dict(name="루리웹", color="#f97316", color_name="주황", domain="ruliweb.com",
         url="https://bbs.ruliweb.com/best/humor",
         row="tr.table_body", title="a.deco", views="td.hit", comments=".num_reply",
         link_re=r"/best/board/\d+/read/\d+", strip_rank=True),
    dict(name="웃긴대학", color="#16a34a", color_name="초록", domain="humoruniv.com",
         url="https://web.humoruniv.com/board/humor/list.html?table=pds",
         row="dd", title="span.subj a", views="span.ok", comments=None,
         views_label="추천",
         link_re=r"read\.html\?table=pds.*from=best"),
    dict(name="엠팍", color="#dc2626", color_name="빨강", domain="donga.com",
         url="https://mlbpark.donga.com/mp/b.php?m=list&b=bullpen",
         row="tbody tr", title="a.txt", views="span.viewV", comments="span.replycnt",
         link_re=r"b\.php\?.*id=\d+|/mp/b\.php"),
    dict(name="디시인사이드", color="#2563eb", color_name="파랑", domain="dcinside.com",
         url="https://gall.dcinside.com/board/lists/?id=dcbest",
         row="tr.ub-content", title="td.gall_tit a", views="td.gall_count", comments="span.reply_num",
         link_re=r"/board/view/\?id=[^&]+&no=\d+"),
    dict(name="보배드림", color="#9333ea", color_name="보라", domain="bobaedream.co.kr",
         url="https://www.bobaedream.co.kr/list?code=best",
         row="tr", title="a.bsubject", views="td.count", comments="strong.totreply",
         link_re=r"/view\?code=best&No=\d+"),
    dict(name="인스티즈", color="#db2777", color_name="분홍", domain="instiz.net",
         url="https://www.instiz.net/pt",
         row="tr", title="td.listsubject a", views=None, comments=None,
         strip_stats=True,
         link_re=r"instiz\.net/pt/\d+|^/pt/\d+"),
]

# 빼고 싶은 단어를 여기에 추가하세요 (제목에 포함되면 제외)
BLOCK_WORDS = [
    # 기존
    "성매매", "야동", "에로", "관리규정", "공지", "관리안내", "대통령", "민주당", "국민의힘",
    "실시간베스트", "몰카", "일베", "불법촬영",
    # 욕설
    "씨발", "ㅅㅂ", "ㅆㅂ", "병신", "병1신", "븅신", "버러지", "등신", "지랄", "좆", "ㅈㄴ", "존나",
    "개새끼", "미친놈", "썅",
    # 혐오 / 선정적
    "혐)", "[혐]", "(혐)", "극혐", "혐짤",
    "엉덩이", "음란", "섹스", "야한", "노출", "성관계", "불륜", "선정적",
    # 부고
    "부고", "별세", "돌아가셨", "조문",
]
POLITICS_WORDS = [
    "시국선언", "탄핵", "내란", "검찰개혁", "국힘", "조국당", "여당", "야당", "대선", "총선",
    "조희대", "윤석열", "이재명", "한동훈", "정청래", "대법원장",
]


def host_ok(url, domain):
    """http(s)이고, 호스트가 domain 또는 그 하위 도메인일 때만 True"""
    try:
        u = urlparse(url)
        host = (u.hostname or "").lower()
    except ValueError:
        return False
    return u.scheme in ("http", "https") and (host == domain or host.endswith("." + domain))


def blocked(title):
    t = unicodedata.normalize("NFKC", title).lower()
    if re.search(r"(?<![a-z])av(?![a-z])", t):
        return True
    words = BLOCK_WORDS + (POLITICS_WORDS if FILTER_POLITICS else [])
    return any(w.lower() in t for w in words)


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def int_or_none(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def cached_items(entry, now, site):
    """저장된 값도 믿지 않고 다시 검증한다."""
    if not isinstance(entry, dict):
        return []
    try:
        age = (now.date() - datetime.date.fromisoformat(entry["date"])).days
        items = entry["items"]
    except (KeyError, ValueError, TypeError):
        return []
    if age > MAX_CACHE_DAYS or not isinstance(items, list):
        return []
    out = []
    for x in items[:MAX_PER_SITE]:
        try:
            title = str(x["title"])[:150]
            link = str(x["link"])
        except (KeyError, TypeError):
            continue
        if len(title) < 2 or blocked(title) or not host_ok(link, site["domain"]):
            continue
        out.append(dict(title=title, link=link, pos=len(out),
                        views=int_or_none(x.get("views")),
                        comments=int_or_none(x.get("comments"))))
    return out


def num(text):
    m = re.search(r"\d[\d,]*", text or "")
    return int(m.group().replace(",", "")) if m else None


def fetch(url, domain, retries=3):
    for i in range(retries):
        try:
            t0 = time.monotonic()
            with requests.get(url, headers=HEADERS, timeout=(10, 25), stream=True) as r:
                if not host_ok(r.url, domain):
                    print(f"  예상 밖 주소로 이동하여 중단: {r.url}", file=sys.stderr)
                    return None
                buf, ok = bytearray(), True
                for chunk in r.iter_content(65536):
                    buf.extend(chunk)
                    if len(buf) > MAX_BYTES or time.monotonic() - t0 > MAX_SECONDS:
                        ok = False
                        break
                print(f"  GET {url} -> {r.status_code}, {len(buf)} bytes", file=sys.stderr)
                if ok and r.status_code == 200 and len(buf) > 2000:
                    return BeautifulSoup(bytes(buf), "html.parser")
        except requests.RequestException as ex:
            print(f"  요청 오류: {ex}", file=sys.stderr)
        time.sleep(3 * (i + 1))
    return None


def text_of(node, sel):
    if not sel:
        return None
    el = node.select_one(sel)
    return el.get_text(" ", strip=True) if el else None


def clean_title(site, title):
    title = re.sub(r"[\x00-\x1f\x7f]", " ", title)
    title = re.sub(r"\s*\(\d+\)$", "", title)
    if site.get("strip_rank"):
        title = re.sub(r"^\d{1,2}\s+", "", title)
    if site.get("strip_stats"):
        # "제목 2 0:41 l 조회 70" -> "제목" (댓글수, 시간, 조회수를 모두 제거)
        title = re.sub(r"\s+(?:\d{1,4}\s+)?\d{1,2}:\d{2}\b.*$", "", title)
        title = re.sub(r"\s*조회\s*[\d,]+.*$", "", title)
        # "제목 383" -> "제목" (끝에 붙은 댓글수 제거)
        title = re.sub(r"\s+\d{1,4}$", "", title)
    return title.strip()[:150]


def parse(site, soup):
    items, seen = [], set()
    for pos, row in enumerate(soup.select(site["row"])):
        a = row.select_one(site["title"])
        if not a or not a.get("href"):
            continue
        href = a["href"]
        if not re.search(site["link_re"], href):
            continue
        raw = a.get_text(" ", strip=True)
        title = clean_title(site, raw)
        if len(title) < 2 or blocked(title):
            continue
        link = urljoin(site["url"], href)
        if not host_ok(link, site["domain"]) or link in seen:
            continue
        seen.add(link)
        views = num(text_of(row, site["views"]))
        if views is None and site.get("strip_stats"):
            m = re.search(r"조회\s*([\d,]+)", raw)
            views = num(m.group(1)) if m else None
        comments = num(text_of(row, site["comments"]))
        if comments is None and site.get("strip_stats"):
            m = re.search(r"\s(\d{1,4})\s+\d{1,2}:\d{2}\b", raw)
            if m:
                comments = int(m.group(1))
            else:
                m = re.search(r"\s(\d{1,4})$", raw)
                comments = int(m.group(1)) if m else None
        items.append(dict(title=title, link=link, pos=len(items), views=views,
                          comments=comments))
    if items:
        return items, "선택자"
    # 대체 방식: 링크 패턴에 맞는 a 태그를 직접 찾기 (조회수/댓글수 없이 순서대로)
    for a in soup.find_all("a", href=True):
        title = clean_title(site, a.get_text(" ", strip=True))
        if len(title)
