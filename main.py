import datetime, html, json, random, re, sys, time
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

MAX_PER_SITE = 12
CACHE_FILE = "cache.json"   # 사이트별 마지막 성공 결과 (접속 실패 시 대신 사용)
MAX_CACHE_DAYS = 2          # 이 일수보다 오래된 저장분은 쓰지 않음

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# 사이트 설정: 막히는 사이트는 이 목록에서 지우거나 다른 사이트로 교체하면 됩니다.
SITES = [
    dict(name="클리앙", color="#0891b2", color_name="청록",
         url="https://www.clien.net/service/board/park",
         row="div.list_item", title="a.list_subject", views="span.hit", comments="span.rSymph05",
         link_re=r"/service/board/park/\d+"),
    dict(name="루리웹", color="#f97316", color_name="주황",
         url="https://bbs.ruliweb.com/best/humor",
         row="tr.table_body", title="a.deco", views="td.hit", comments=".num_reply",
         link_re=r"/best/board/\d+/read/\d+", strip_rank=True),
    dict(name="웃긴대학", color="#16a34a", color_name="초록",
         url="https://web.humoruniv.com/board/humor/list.html?table=pds",
         row="dd", title="span.subj a", views="span.ok", comments=None,
         views_label="추천",
         link_re=r"read\.html\?table=pds.*from=best"),
    dict(name="엠팍", color="#dc2626", color_name="빨강",
         url="https://mlbpark.donga.com/mp/b.php?m=list&b=bullpen",
         row="tbody tr", title="a.txt", views="span.viewV", comments="span.replycnt",
         link_re=r"b\.php\?.*id=\d+|/mp/b\.php"),
    dict(name="디시인사이드", color="#2563eb", color_name="파랑",
         url="https://gall.dcinside.com/board/lists/?id=dcbest",
         row="tr.ub-content", title="td.gall_tit a", views="td.gall_count", comments="span.reply_num",
         link_re=r"/board/view/\?id=[^&]+&no=\d+"),
    dict(name="보배드림", color="#9333ea", color_name="보라",
         url="https://www.bobaedream.co.kr/list?code=best",
         row="tr", title="a.bsubject", views="td.count", comments="strong.totreply",
         link_re=r"/view\?code=best&No=\d+"),
    dict(name="인스티즈", color="#db2777", color_name="분홍",
         url="https://www.instiz.net/pt",
         row="tr", title="td.listsubject a", views=None, comments=None,
         strip_stats=True,
         link_re=r"instiz\.net/pt/\d+|^/pt/\d+"),
]


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def cached_items(entry, now):
    if not entry:
        return []
    try:
        age = (now.date() - datetime.date.fromisoformat(entry["date"])).days
        items = entry["items"]
    except (KeyError, ValueError, TypeError):
        return []
    if age > MAX_CACHE_DAYS:
        return []
    return [dict(x) for x in items[:MAX_PER_SITE]]


def num(text):
    m = re.search(r"\d[\d,]*", text or "")
    return int(m.group().replace(",", "")) if m else None


def fetch(url, retries=3):
    for i in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=(10, 25))
            print(f"  GET {url} -> {r.status_code}, {len(r.content)} bytes", file=sys.stderr)
            if r.status_code == 200 and len(r.content) > 2000:
                return BeautifulSoup(r.content, "html.parser")
        except requests.RequestException as ex:
            print(f"  요청 오류: {ex}", file=sys.stderr)
        time.sleep(3 * (i + 1))
    return None


def text_of(node, sel):
    if not sel:
        return None
    el = node.select_one(sel)
    return el.get_text(" ", strip=True) if el else None


BLOCK_WORDS = ["성매매", "야동", "에로", "관리규정", "공지", "관리안내", "대통령", "민주당", "국민의힘", "실시간베스트", "몰카", "일베", "불법촬영"]   # 빼고 싶은 단어를 여기에 추가하세요


def clean_title(site, title):
    title = re.sub(r"\s*\(\d+\)$", "", title)
    if site.get("strip_rank"):
        title = re.sub(r"^\d{1,2}\s+", "", title)
    if site.get("strip_stats"):
        # "제목 2 0:41 l 조회 70" -> "제목" (댓글수, 시간, 조회수를 모두 제거)
        title = re.sub(r"\s+(?:\d{1,4}\s+)?\d{1,2}:\d{2}\b.*$", "", title)
        title = re.sub(r"\s*조회\s*[\d,]+.*$", "", title)
    return title.strip()


def blocked(title):
    t = title.lower()
    if re.search(r"(?<![a-z])av(?![a-z])", t):
        return True
    return any(w.lower() in t for w in BLOCK_WORDS)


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
        if link in seen:
            continue
        seen.add(link)
        views = num(text_of(row, site["views"]))
        if views is None and site.get("strip_stats"):
            m = re.search(r"조회\s*([\d,]+)", raw)
            views = num(m.group(1)) if m else None
        comments = num(text_of(row, site["comments"]))
        if comments is None and site.get("strip_stats"):
            m = re.search(r"\s(\d{1,4})\s+\d{1,2}:\d{2}\b", raw)
            comments = int(m.group(1)) if m else None
        items.append(dict(title=title, link=link, pos=len(items), views=views,
                          comments=comments))
    if items:
        return items, "선택자"
    # 대체 방식: 링크 패턴에 맞는 a 태그를 직접 찾기 (조회수/댓글수 없이 순서대로)
    for a in soup.find_all("a", href=True):
        title = clean_title(site, a.get_text(" ", strip=True))
        if len(title) < 5 or blocked(title) or not re.search(site["link_re"], a["href"]):
            continue
        link = urljoin(site["url"], a["href"])
        if link in seen:
            continue
        seen.add(link)
        items.append(dict(title=title, link=link, pos=len(items), views=None, comments=None))
    return items, "대체"


def score(items):
    # 사이트 안에서의 순위(백분위)로 점수화 → 사이트별 조회수 규모 차이를 보정
    n = len(items)
    weights = {"views": 0.6, "comments": 0.4}
    for it in items:
        total, wsum = 0.0, 0.0
        for key, w in weights.items():
            vals = [x[key] for x in items if x[key] is not None]
            if it[key] is None or len(vals) < 2:
                continue
            pct = sum(1 for v in vals if v < it[key]) / (len(vals) - 1)
            total += w * pct
            wsum += w
        it["score"] = total / wsum if wsum else 1 - it["pos"] / max(n, 1)


kst = datetime.timezone(datetime.timedelta(hours=9))
now = datetime.datetime.now(kst)
today = now.strftime("%Y-%m-%d")

cache = load_cache()
new_cache = {}
queues = []
for site in SITES:
    name = site["name"]
    print(f"[{name}]", file=sys.stderr)
    top = None
    soup = fetch(site["url"])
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
        top = cached_items(cache.get(name), now)
        if top:
            new_cache[name] = cache[name]
            print(f"  -> {reason}. 이전 수집분 {len(top)}개 사용 ({cache[name]['date']})", file=sys.stderr)
        else:
            print(f"  -> {reason}. 건너뜀", file=sys.stderr)
            continue
    for x in top:
        x["site"] = site
    queues.append(top)
    time.sleep(2)

# 사이트끼리 섞기: 각 순위마다 사이트 순서를 날짜 기준으로 섞어서 번갈아 배치
rng = random.Random(today)
mixed = []
for i in range(MAX_PER_SITE):
    row = [q[i] for q in queues if i < len(q)]
    rng.shuffle(row)
    mixed.extend(row)

if not mixed:
    print("수집된 글이 0건이라 발행을 중단합니다.", file=sys.stderr)
    sys.exit(1)

legend = "".join(
    f'<span class="chip"><i style="background:{s["color"]}"></i>{html.escape(s["color_name"])} = {html.escape(s["name"])}</span>'
    for s in [q[0]["site"] for q in queues]
)

lis = []
for x in mixed:
    s = x["site"]
    stats = []
    if x["views"] is not None:
        stats.append(f'{s.get("views_label", "조회")} {x["views"]:,}')
    if x["comments"] is not None:
        stats.append(f'댓글 {x["comments"]:,}')
    stat_html = f'<span class="stat">{" · ".join(stats)}</span>' if stats else ""
    lis.append(
        f'<li style="border-left-color:{s["color"]}">'
        f'<span class="badge" style="background:{s["color"]}">{html.escape(s["name"])}</span>'
        f'<a href="{html.escape(x["link"])}" target="_blank" rel="noopener noreferrer">{html.escape(x["title"])}</a>'
        f'{stat_html}</li>'
    )

TEMPLATE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta property="og:title" content="오늘의 유머 모음 (__TODAY__)">
<meta property="og:description" content="루리웹·클리앙·웃긴대학·엠팍·디시·보배드림 등 인기 유머글 모음">
<title>오늘의 유머 모음</title>
<script>
(function(){var t=null;try{t=localStorage.getItem("theme")}catch(e){}
if(!t){t=window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}
document.documentElement.setAttribute("data-theme",t)})();
</script>
<style>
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
</style></head>
<body>
<div class="top">
<h1>😂 오늘의 유머 모음 (__TODAY__)</h1>
<button id="themeBtn" type="button"></button>
</div>
<div class="legend">__LEGEND__</div>
<ul>__ITEMS__</ul>
<p class="foot">매일 오전 11시·밤 11시경 갱신 · 제목을 누르면 원본 사이트가 새 탭으로 열립니다 · 마지막 갱신 __NOW__</p>
<script>
var btn=document.getElementById("themeBtn");
function label(){btn.textContent=document.documentElement.getAttribute("data-theme")==="dark"?"☀️ 화이트모드":"🌙 다크모드"}
btn.addEventListener("click",function(){
var n=document.documentElement.getAttribute("data-theme")==="dark"?"light":"dark";
document.documentElement.setAttribute("data-theme",n);
try{localStorage.setItem("theme",n)}catch(e){}
label()});
label();
</script>
</body></html>"""

page = (TEMPLATE.replace("__TODAY__", today)
        .replace("__NOW__", now.strftime("%Y-%m-%d %H:%M"))
        .replace("__LEGEND__", legend)
        .replace("__ITEMS__", "".join(lis)))
open("index.html", "w", encoding="utf-8").write(page)
with open(CACHE_FILE, "w", encoding="utf-8") as f:
    json.dump(new_cache, f, ensure_ascii=False, indent=1)
print(f"완료: 총 {len(mixed)}개 글 발행", file=sys.stderr)
