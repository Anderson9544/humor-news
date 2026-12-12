import base64, datetime, hashlib, html, json, random, re, sys, time, unicodedata
from operator import lt, gt
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

MAX_PER_SITE = 12
CACHE_FILE = "cache.json"    # 사이트별 마지막 성공 결과 (접속 실패 시 대신 사용)
MAX_CACHE_DAYS = 2           # 이 일수보다 오래된 저장분은 쓰지 않음
MAX_BYTES = 5 * 1024 * 1024  # 한 페이지당 최대 다운로드 크기
MAX_SECONDS = 60             # 한 페이지당 최대 다운로드 시간
FILTER_POLITICS = False      # True로 바꾸면 아래 POLITICS_WORDS가 들어간 글도 제외

# [카카오애드핏] 광고 전체 ON/OFF 스위치: False로 바꾸면 광고(위/아래)와 광고용 CSP 허용이 모두 빠집니다.
ADS_ENABLED = True
# [카카오애드핏] 광고 단위 ID (광고 단위를 바꾸고 싶으면 여기만 수정)
AD_UNIT_TOP = "DAN-Jw5Al7KdVFwlkRzo"      # 맨 위 광고
AD_UNIT_BOTTOM = "DAN-Cep8bdQavFCQyIEO"   # 맨 아래 광고

LT = chr(60)   # 여는 꺾쇠
GT = chr(62)   # 닫는 꺾쇠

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

# 영문 av 단어만 걸러내는 패턴 (꺾쇠 문자를 직접 쓰지 않고 조립)
AV_RE = re.compile("(?" + LT + "![a-z])av(?![a-z])")


def host_ok(url, domain):
    # http(s)이고, 호스트가 domain 또는 그 하위 도메인일 때만 True
    try:
        u = urlparse(url)
        host = (u.hostname or "").lower()
    except ValueError:
        return False
    return u.scheme in ("http", "https") and (host == domain or host.endswith("." + domain))


def blocked(title):
    t = unicodedata.normalize("NFKC", title).lower()
    if AV_RE.search(t):
        return True
    words = BLOCK_WORDS + (POLITICS_WORDS if FILTER_POLITICS else [])
    return any(unicodedata.normalize("NFKC", w).lower() in t for w in words)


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
    # 저장된 값도 믿지 않고 다시 검증한다.
    if not isinstance(entry, dict):
        return []
    try:
        age = (now.date() - datetime.date.fromisoformat(entry["date"])).days
        items = entry["items"]
    except (KeyError, ValueError, TypeError):
        return []
    if gt(age, MAX_CACHE_DAYS) or not isinstance(items, list):
        return []
    out = []
    for x in items[:MAX_PER_SITE]:
        try:
            title = str(x["title"])[:150]
            link = str(x["link"])
        except (KeyError, TypeError):
            continue
        if lt(len(title), 2) or blocked(title) or not host_ok(link, site["domain"]):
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
                    if gt(len(buf), MAX_BYTES) or gt(time.monotonic() - t0, MAX_SECONDS):
                        ok = False
                        break
                print(f"  GET {url} -> {r.status_code}, {len(buf)} bytes", file=sys.stderr)
                if ok and r.status_code == 200 and gt(len(buf), 2000):
                    return BeautifulSoup(bytes(buf), "html.parser")
        except requests.RequestException as ex:
            print(f"  요청 오류: {ex}", file=sys.stderr)
        time.sleep(3 * (i + 1))
    return None


def text_of(node, sel):
    if not sel:
        return None
    el_ = node.select_one(sel)
    return el_.get_text(" ", strip=True) if el_ else None


def clean_title(site, title):
    title = re.sub(r"[\x00-\x1f\x7f]", " ", title)
    title = re.sub(r"\s*\(\d+\)$", "", title)
    if site.get("strip_rank"):
        title = re.sub(r"^\d{1,2}\s+", "", title)
    if site.get("strip_stats"):
        # "제목 2 0:41 l 조회 70" 에서 제목만 남김 (댓글수, 시간, 조회수를 모두 제거)
        title = re.sub(r"\s+(?:\d{1,4}\s+)?\d{1,2}:\d{2}\b.*$", "", title)
        title = re.sub(r"\s*조회\s*[\d,]+.*$", "", title)
        # "제목 383" 에서 끝에 붙은 댓글수 제거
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
        if lt(len(title), 2) or blocked(title):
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
                base = re.sub(r"\s*조회\s*[\d,]+.*$", "", raw)
                base = re.sub(r"\s+\d{1,2}:\d{2}\b.*$", "", base)
                m = re.search(r"\s(\d{1,4})$", base)
                comments = int(m.group(1)) if m else None
        items.append(dict(title=title, link=link, pos=len(items), views=views,
                          comments=comments))
    if items:
        return items, "선택자"
    # 대체 방식: 링크 패턴에 맞는 a 태그를 직접 찾기 (조회수/댓글수 없이 순서대로)
    for a in soup.find_all("a", href=True):
        title = clean_title(site, a.get_text(" ", strip=True))
        if lt(len(title), 5) or blocked(title) or not re.search(site["link_re"], a["href"]):
            continue
        link = urljoin(site["url"], a["href"])
        if not host_ok(link, site["domain"]) or link in seen:
            continue
        seen.add(link)
        items.append(dict(title=title, link=link, pos=len(items), views=None, comments=None))
    return items, "대체"


def score(items):
    # 사이트 안에서의 순위(백분위)로 점수화 -> 사이트별 조회수 규모 차이를 보정
    n = len(items)
    weights = {"views": 0.6, "comments": 0.4}
    for it in items:
        total, wsum = 0.0, 0.0
        for key, w in weights.items():
            vals = [x[key] for x in items if x[key] is not None]
            if it[key] is None or lt(len(vals), 2):
                continue
            pct = sum(1 for v in vals if lt(v, it[key])) / (len(vals) - 1)
            total += w * pct
            wsum += w
        it["score"] = total / wsum if wsum else 1 - it["pos"] / max(n, 1)


# ---------- HTML 조립 도구 (꺾쇠 문자를 직접 쓰지 않음) ----------
def attr_str(attrs):
    out = ""
    for k, v in attrs.items():
        name = k.rstrip("_").replace("_", "-")
        out += " " + name + '="' + html.escape(str(v), quote=True) + '"'
    return out


def el(name, inner="", **attrs):
    return LT + name + attr_str(attrs) + GT + inner + LT + "/" + name + GT


def meta(**attrs):
    return LT + "meta" + attr_str(attrs) + GT


# ---------- [카카오애드핏] 광고 조립 도구 ----------
def kakao_ad(unit):
    # 카카오애드핏 광고 1개 (ins 태그 + 스크립트 태그), 320x100 크기
    ins = el("ins", "", class_="kakao_ad_area", style="display:none;",
             data_ad_unit=unit, data_ad_width="320", data_ad_height="100")
    scr = el("script", "", type="text/javascript",
             src="//t1.kakaocdn.net/kas/static/ba.min.js", async_="async")
    # [카카오애드핏] div.ad 로 감싸서 가운데 정렬 (스타일은 아래 CSS_BASE의 .ad 줄)
    return el("div", ins + scr, class_="ad")


# ---------- 수집 ----------
kst = datetime.timezone(datetime.timedelta(hours=9))
now = datetime.datetime.now(kst)
today = now.strftime("%Y-%m-%d")

cache = load_cache()
new_cache = {}
queues = []
for idx, site in enumerate(SITES):
    name = site["name"]
    print(f"[{name}]", file=sys.stderr)
    top = None
    reason = ""
    soup = fetch(site["url"], site["domain"])
    if soup is None:
        reason = "가져오기 실패(차단 가능성)"
    else:
        items, mode = parse(site, soup)
        if not items:
            reason = "글을 하나도 찾지 못함"
        else:
            score(items)
            items.sort(key=lambda x: (-x["score"], x["pos"]))
            top = items[:MAX_PER_SITE]
            with_views = sum(1 for x in top if x["views"] is not None)
            with_cm = sum(1 for x in top if x["comments"] is not None)
            print(f"  -> {len(top)}개 선정 ({mode} 방식, 조회수 {with_views}개, 댓글수 {with_cm}개 인식)", file=sys.stderr)
            print(f"     예: {top[0]['title'][:40]} | 조회 {top[0]['views']} | 댓글 {top[0]['comments']}", file=sys.stderr)
            new_cache[name] = {
                "date": today,
                "items": [{k: x[k] for k in ("title", "link", "pos", "views", "comments")} for x in top],
            }
    if top is None:
        top = cached_items(cache.get(name), now, site)
        if top:
            new_cache[name] = cache[name]
            print(f"  -> {reason}. 이전 수집분 {len(top)}개 사용 ({cache[name]['date']})", file=sys.stderr)
        else:
            print(f"  -> {reason}. 건너뜀", file=sys.stderr)
            continue
    for x in top:
        x["site"] = site
        x["idx"] = idx
    queues.append(top)
    time.sleep(2)

# 사이트끼리 섞기: 각 순위마다 사이트 순서를 날짜 기준으로 섞어서 번갈아 배치
rng = random.Random(today)
mixed = []
for i in range(MAX_PER_SITE):
    row = [q[i] for q in queues if lt(i, len(q))]
    rng.shuffle(row)
    mixed.extend(row)

if not mixed:
    print("수집된 글이 0건이라 발행을 중단합니다.", file=sys.stderr)
    sys.exit(1)

# ---------- 범례 / 글 목록 ----------
legend = "".join(
    el("span",
       el("i", "", class_=f"i{q[0]['idx']}")
       + html.escape(q[0]["site"]["color_name"] + " = " + q[0]["site"]["name"]),
       class_="chip")
    for q in queues
)

lis = []
for x in mixed:
    s = x["site"]
    stats = []
    if x["views"] is not None:
        stats.append(f'{s.get("views_label", "조회")} {x["views"]:,}')
    if x["comments"] is not None:
        stats.append(f'댓글 {x["comments"]:,}')
    stat_html = el("span", html.escape(" · ".join(stats)), class_="stat") if stats else ""
    badge = el("span", html.escape(s["name"]), class_=f"badge b{x['idx']}")
    link_html = el("a", html.escape(x["title"]), href=x["link"],
                   target="_blank", rel="noopener noreferrer")
    lis.append(el("li", badge + link_html + stat_html, class_=f"c{x['idx']}"))

# ---------- 스크립트 / 스타일 (CSP 해시로 허용) ----------
THEME_JS = """(function(){var r=document.documentElement,t=null;try{t=localStorage.getItem("theme")}catch(e){}
if(t!=="dark"&&t!=="light"){t=window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}
r.setAttribute("data-theme",t);
document.addEventListener("DOMContentLoaded",function(){
var b=document.getElementById("themeBtn");if(!b)return;
function l(){b.textContent=r.getAttribute("data-theme")==="dark"?"\\u2600\\ufe0f 화이트모드":"\\ud83c\\udf19 다크모드"}
b.addEventListener("click",function(){var n=r.getAttribute("data-theme")==="dark"?"light":"dark";r.setAttribute("data-theme",n);try{localStorage.setItem("theme",n)}catch(e){}l()});
l()})})();"""

CSS_BASE = """
:root{--bg:#ffffff;--fg:#1f2328;--card:#f6f8fa;--line:#d0d7de;--sub:#656d76}
[data-theme="dark"]{--bg:#0d1117;--fg:#e6edf3;--card:#161b22;--line:#30363d;--sub:#8b949e}
*{box-sizing:border-box}
body{max-width:760px;margin:auto;padding:16px;font-family:sans-serif;background:var(--bg);color:var(--fg)}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:1.4rem;margin:8px 0}
#themeBtn{font-size:1rem;font-weight:700;padding:10px 18px;border-radius:999px;border:2px solid var(--fg);
background:var(--card);color:var(--fg);cursor:pointer}
.legend{display:flex;flex-wrap:wrap;gap:8px 14px;margin:12px 0;padding:12px;background:var(--card);border:1px solid var(--line);border-radius:10px;font-size:.9rem}
.chip{display:inline-flex;align-items:center;gap:6px}
.chip i{display:inline-block;width:14px;height:14px;border-radius:4px}
ul{list-style:none;padding:0;margin:0}
li{background:var(--card);border:1px solid var(--line);border-left:6px solid;border-radius:8px;padding:10px 12px;margin:8px 0;line-height:1.5}
.badge{display:inline-block;color:#fff;font-size:.72rem;font-weight:700;padding:2px 8px;border-radius:999px;margin-right:8px;vertical-align:middle}
a{color:var(--fg);text-decoration:none;font-weight:600}
a:hover{text-decoration:underline}
a:visited{color:var(--sub)}
.stat{display:block;color:var(--sub);font-size:.8rem;margin-top:2px}
.foot{color:var(--sub);font-size:.8rem;margin-top:20px;text-align:center}
.ad{display:flex;justify-content:center;text-align:center;margin:12px 0}
"""
# 위 맨 아래 .ad 줄이 [카카오애드핏] 광고 가운데 정렬 스타일입니다. (margin:12px 0 은 광고 위아래 여백)
CSS = CSS_BASE + "".join(
    f".c{i}{{border-left-color:{s['color']}}}.b{i},.i{i}{{background:{s['color']}}}\n"
    for i, s in enumerate(SITES)
)


def sha256_b64(text):
    return base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()


CSP = ("default-src 'none'; script-src 'sha256-" + sha256_b64(THEME_JS) + "'; "
       "style-src 'sha256-" + sha256_b64(CSS) + "'; base-uri 'none'; form-action 'none'")

# [카카오애드핏] 광고용 CSP 허용 (ADS_ENABLED가 True일 때만 적용)
# 카카오 광고 스크립트/광고 이미지/광고 프레임이 막히지 않도록 허용합니다.
# 광고가 안 뜨면 브라우저 F12 > 콘솔의 'Content Security Policy' 오류 메시지의 주소를 여기에 추가하세요.
if ADS_ENABLED:
    CSP = CSP.replace("script-src ", "script-src https://t1.kakaocdn.net https://t1.daumcdn.net ")
    CSP += "; img-src https: data:; frame-src https:; connect-src https:"

# [카카오애드핏] 광고 HTML 만들기 (ADS_ENABLED가 False면 빈 문자열이라 아무것도 안 들어감)
AD_TOP = kakao_ad(AD_UNIT_TOP) if ADS_ENABLED else ""         # 맨 위 광고
AD_BOTTOM = kakao_ad(AD_UNIT_BOTTOM) if ADS_ENABLED else ""   # 맨 아래 광고

now_str = now.strftime("%Y-%m-%d %H:%M")
head = (
    meta(charset="utf-8")
    + meta(**{"http-equiv": "Content-Security-Policy", "content": CSP})
    + meta(name="referrer", content="no-referrer")
    + meta(name="viewport", content="width=device-width, initial-scale=1")
    + meta(property="og:title", content="오늘의 유머 모음 (" + today + ")")
    + meta(property="og:description", content="루리웹·클리앙·웃긴대학·엠팍·디시·보배드림 등 인기 유머글 모음")
    + el("title", "오늘의 유머 모음")
    + el("script", THEME_JS)
    + el("style", CSS)
)
body = (
    el("div",
       el("h1", "😂 오늘의 유머 모음 (" + today + ")")
       + el("button", "", id="themeBtn", type="button"),
       class_="top")
    + AD_TOP                                  # [카카오애드핏] 맨 위 광고 (제목/다크모드 버튼 아래, 범례 위)
    + el("div", legend, class_="legend")
    + el("ul", "".join(lis))
    + AD_BOTTOM                               # [카카오애드핏] 맨 아래 광고 (글 목록 아래, 안내 문구 위)
    + el("p", "매일 오전 11시·밤 11시경 갱신 · 제목을 누르면 원본 사이트가 새 탭으로 열립니다 · 마지막 갱신 " + now_str,
         class_="foot")
)
page = LT + "!doctype html" + GT + "\n" + el("html", el("head", head) + el("body", body), lang="ko")

open("index.html", "w", encoding="utf-8").write(page)
with open(CACHE_FILE, "w", encoding="utf-8") as f:
    json.dump(new_cache, f, ensure_ascii=False, indent=1)
print(f"완료: 총 {len(mixed)}개 글 발행", file=sys.stderr)
