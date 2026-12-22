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

# ==================== [애널리틱스] 구글 애널리틱스 설정 ====================
# [애널리틱스] 전체 ON/OFF 스위치: False로 바꾸면 애널리틱스 코드와 보안 설정 추가분, 개인정보 안내가 모두 빠집니다.
ANALYTICS_ENABLED = True
# [애널리틱스] 측정 ID (G-로 시작). 다른 속성으로 바꾸려면 여기만 수정하세요.
ANALYTICS_ID = "G-DNT53PFZ54"

# [개인정보] 개인정보(방문 기록) 수집 안내 문구 ON/OFF. 애널리틱스가 켜져 있을 때만 나옵니다.
PRIVACY_NOTICE_ENABLED = True
# [개인정보] 페이지 맨 아래에 표시되는 안내 문구 (필요하면 문장을 직접 고치세요)
PRIVACY_NOTICE = ("이 사이트는 방문 통계 분석을 위해 구글 애널리틱스를 사용하며, 이 과정에서 쿠키가 사용되고 "
                  "접속 기기·브라우저·유입 경로 등 방문 정보가 익명으로 수집될 수 있습니다. "
                  "브라우저 설정에서 쿠키를 차단하면 수집을 거부할 수 있습니다.")
# ==========================================================================

# ==================== [큐레이션] 카카오 선물하기 큐레이션 광고 설정 ====================
# [큐레이션] 광고 전체 ON/OFF 스위치: False로 바꾸면 위/아래 광고와 안내 문구가 모두 빠집니다.
CURATION_ENABLED = False

# [큐레이션] 광고하는 제품을 바꾸려면 아래 link="" 안의 주소만 새 링크로 교체하세요.
#   link  : 카카오 큐레이터 링크 (필수. 비워두면 이 자리의 광고만 빠집니다)
#   image : 제품 이미지 주소 (비워두면 링크에서 자동으로 가져옵니다.
#           자동으로 안 나오면 여기에 이미지 주소를 직접 붙여 넣으세요)
#   title : 제품 이름 (비워두면 자동. 이미지 아래 글자와 이미지가 없을 때 버튼 글자로 쓰임.
#           자동 이름이 이상하면 여기에 원하는 제품 이름을 직접 적으세요)
CURATION_TOP = dict(                       # 맨 위 광고
    link="https://gift-link.kakao.com/c/kZjrLTqE",
    image="https://img1.kakaocdn.net/thumb/C375x375@2x.q82/?fname=https%3A%2F%2Fst.kakaocdn.net%2Fproduct%2Fgift%2Fproduct%2F20260511150946_0e2144deb14c4410b7bd8d363bdc0428.jpg",
    title="제주 고당도 노지 타이벡 감귤 1.5kg이상(11Brix/로얄과)원산지 : 국내산:제주특별자치도:서귀포시",
)
CURATION_BOTTOM = dict(                    # 맨 아래 광고
    link="https://gift-link.kakao.com/c/v1RmNmof",
    image="https://img1.kakaocdn.net/thumb/C375x375@2x.q82/?fname=https%3A%2F%2Fst.kakaocdn.net%2Fproduct%2Fgift%2Fproduct%2F20261216153805_d5472116e8b0459fa6d5378ddb735ae2.png",
    title="좋은재료에 맛을 더한 쫀득 누니마카롱(수제뚱카롱)8구세트(2종)",
)

# [큐레이션] 카카오 정책상 광고 밑에 반드시 넣어야 하는 안내 문구 (위/아래 광고 밑에 똑같이 들어갑니다)
CURATION_NOTICE = "이 포스팅은 선물하기 큐레이터 활동의 일환으로, 주문 발생 시 일정액의 수수료를 제공받습니다."
# ====================================================================================

# ==================== [텐핑] 텐핑 소문박스 광고 설정 ====================
# [텐핑] 광고 전체 ON/OFF 스위치: False로 바꾸면 텐핑 광고와 보안 설정 추가분이 모두 빠집니다.
TENPING_ENABLED = True
# [텐핑] 소문박스 코드의 두 값 (소문박스를 새로 만들면 여기만 바꾸세요)
TENPING_TOP_TYPE = "67%2be3LHzHbblsB9oLrOpWQ%3d%3d"       # 상단: 리스트형
TENPING_BOTTOM_TYPE = "1LawCE8FqKOhetXZhMopsQ%3d%3d"      # 하단: 큰 광고형
TENPING_CLIENT = "zsTeAO0h1kHbFRjC4bp7XT7lcf%2bwfENBojDg6W2G9tn2wCripspSmLvIvitvH3qX"
# [텐핑] 광고 밑에 표시되는 수익 안내 문구
TENPING_NOTICE = "이 광고를 클릭하거나 참여·구매하면 사이트 운영자에게 일정액의 수익이 제공됩니다."
# ========================================================================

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


# ---------- [큐레이션] 광고 조립 도구 ----------
def curation_lookup(item, cached):
    # [큐레이션] 이미지/제목 결정 순서: 1) 위 설정에 직접 적은 값 2) 링크에서 자동 추출 3) 지난번에 성공한 값
    link = item.get("link", "").strip()
    image = item.get("image", "").strip()
    title = item.get("title", "").strip()
    if image and title:
        return image, title
    got_img, got_title = "", ""
    try:
        r = requests.get(link, headers=HEADERS, timeout=(10, 20), allow_redirects=True)
        # 카카오 도메인으로 도착했을 때만 읽는다 (엉뚱한 곳으로 가면 무시)
        if r.status_code == 200 and host_ok(r.url, "kakao.com"):
            soup = BeautifulSoup(r.content[:2 * 1024 * 1024], "html.parser")
            m = soup.find("meta", attrs={"property": "og:image"})
            if m and m.get("content"):
                got_img = urljoin(r.url, m["content"].strip())
            m = soup.find("meta", attrs={"property": "og:title"})
            if m and m.get("content"):
                got_title = m["content"].strip()
        else:
            print(f"  [큐레이션] 예상 밖 응답: {r.status_code} {r.url}", file=sys.stderr)
    except requests.RequestException as ex:
        print(f"  [큐레이션] 요청 오류: {ex}", file=sys.stderr)
    if not got_img and isinstance(cached, dict):
        got_img = str(cached.get("image", ""))
        got_title = got_title or str(cached.get("title", ""))
    image = image or got_img
    title = title or got_title
    if not image.startswith("https://"):
        image = ""   # 안전을 위해 https 이미지만 허용
    return image, title[:100]


def curation_ad(label, item, cache_in, cache_out):
    # [큐레이션] 광고 1개: 제품 이미지(클릭하면 큐레이터 링크로 이동) + 제품 이름 + 아래에 수수료 안내 문구
    link = item.get("link", "").strip()
    if not link:
        return ""
    if not host_ok(link, "kakao.com"):
        print(f"  [큐레이션] {label}: 카카오 링크가 아니라서 건너뜀: {link}", file=sys.stderr)
        return ""
    image, title = curation_lookup(item, cache_in.get(link))
    print(f"  [큐레이션] {label}: 이미지 {'있음' if image else '없음(버튼으로 대체)'}", file=sys.stderr)
    if image:
        cache_out[link] = {"image": image, "title": title}
        img = LT + "img" + attr_str(dict(src=image, alt=title or "추천 상품", loading="lazy",
                                         referrerpolicy="no-referrer")) + GT
        inner = img
    else:
        inner = el("span", html.escape(title or "추천 상품 보러가기"), class_="adbtn")
    # [큐레이션] 이미지가 있을 때 제품 이름을 이미지 아래에 글자로 표시 (이름을 숨기려면 아래 줄을 name_html = "" 로 바꾸세요)
    name_html = el("span", html.escape(title), class_="adname") if (image and title) else ""
    a = el("a", inner + name_html, href=link, target="_blank", rel="noopener noreferrer sponsored")
    note = el("p", html.escape(CURATION_NOTICE), class_="adnote")
    return el("div", a + note, class_="ad")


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

# [애널리틱스] 구글 애널리틱스 초기화 스크립트 (아래 CSP에 이 글자 그대로의 해시가 등록되므로 내용을 고치지 마세요)
GA_JS = ("window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
         "gtag('js',new Date());gtag('config','" + ANALYTICS_ID + "');")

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
.privacy{color:var(--sub);font-size:.75rem;margin:8px 0 0;text-align:center;line-height:1.5}
.ad{text-align:center;margin:14px 0}
.ad a{display:inline-block}
.ad a:hover{text-decoration:none}
.ad img{display:block;max-width:100%;max-height:320px;height:auto;margin:0 auto;border-radius:8px;border:1px solid var(--line)}
.adbtn{display:inline-block;padding:12px 20px;background:var(--card);border:1px solid var(--line);border-radius:8px}
.adnote{color:var(--sub);font-size:.75rem;margin:6px 0 0}
.adname{display:block;margin-top:8px;font-size:.9rem;font-weight:600;color:var(--fg)}
"""
# 위 .ad / .adbtn / .adnote / .adname 줄들이 [큐레이션] 광고 스타일입니다. (가운데 정렬, 이미지 최대 크기, 제품 이름, 안내 문구 글자 크기)
# 위 .privacy 줄이 [개인정보] 안내 문구 스타일입니다. (글자 크기, 가운데 정렬)
CSS = CSS_BASE + "".join(
    f".c{i}{{border-left-color:{s['color']}}}.b{i},.i{i}{{background:{s['color']}}}\n"
    for i, s in enumerate(SITES)
)


def sha256_b64(text):
    return base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()


# [애널리틱스] 켜져 있으면 script-src에 초기화 스크립트 해시와 구글 태그 주소를 함께 허용
script_src = "'sha256-" + sha256_b64(THEME_JS) + "'"
if ANALYTICS_ENABLED:
    script_src += " 'sha256-" + sha256_b64(GA_JS) + "' https://www.googletagmanager.com"

CSP = ("default-src 'none'; script-src " + script_src + "; "
       "style-src 'sha256-" + sha256_b64(CSS) + "'; base-uri 'none'; form-action 'none'")

# [큐레이션] 제품 이미지를 보여주기 위해 이미지 허용을 추가합니다. (큐레이션 또는 애널리틱스가 켜져 있을 때)
# [애널리틱스] 애널리틱스도 이미지(픽셀) 요청을 쓰기 때문에 같은 허용을 공유합니다.
if CURATION_ENABLED or ANALYTICS_ENABLED:
    CSP += "; img-src https:"

# [애널리틱스] 방문 데이터를 구글로 보내기 위한 연결 허용 (ANALYTICS_ENABLED가 True일 때만)
if ANALYTICS_ENABLED:
    CSP += ("; connect-src https://*.google-analytics.com https://*.analytics.google.com "
            "https://*.googletagmanager.com")

# [텐핑] 광고가 동작하도록 보안 설정(CSP)에 텐핑 주소를 합칩니다. (같은 항목을 두 번 쓰면 뒤의 것이 무시되므로 합쳐야 함)
if TENPING_ENABLED:
    rules = dict(part.strip().split(" ", 1) for part in CSP.split(";"))
    for key in ("script-src", "connect-src", "frame-src", "img-src", "font-src"):
        rules[key] = (rules.get(key, "") + " https://*.tenping.kr").strip()
    # 광고가 자체 스타일을 넣으므로 인라인 스타일 허용 (해시가 함께 있으면 이 허용이 무시되어 해시는 뺍니다)
    rules["style-src"] = "'unsafe-inline'"
    CSP = "; ".join(key + " " + value for key, value in rules.items())

# [큐레이션] 광고 HTML 만들기 (OFF거나 link가 비어 있으면 빈 문자열이라 아무것도 안 들어감)
print("[큐레이션]", file=sys.stderr)
cur_in = cache.get("_curation", {})
cur_in = cur_in if isinstance(cur_in, dict) else {}
cur_out = {}
AD_TOP = curation_ad("상단", CURATION_TOP, cur_in, cur_out) if CURATION_ENABLED else ""
AD_BOTTOM = curation_ad("하단", CURATION_BOTTOM, cur_in, cur_out) if CURATION_ENABLED else ""
new_cache["_curation"] = cur_out   # 다음 실행에서 이미지를 못 가져올 때 대신 쓰려고 저장

# [텐핑] 상단·하단 광고와 광고 스크립트 만들기 (OFF면 빈 문자열)
def tenping_ad(display_type):
    box = el("tenping", "", class_="adsbytenping",
             style="width:100%;max-width:768px;margin:0px auto;display:block;",
             tenping_ad_display_type=display_type,
             tenping_ad_client=TENPING_CLIENT)
    return el("div", box + el("p", html.escape(TENPING_NOTICE), class_="adnote"), class_="ad")


TENPING_TOP, TENPING_BOTTOM, TENPING_SCRIPT = "", "", ""
if TENPING_ENABLED:
    TENPING_TOP = tenping_ad(TENPING_TOP_TYPE)
    TENPING_BOTTOM = tenping_ad(TENPING_BOTTOM_TYPE)
    # 스크립트는 페이지에 한 번만 넣으면 됩니다
    TENPING_SCRIPT = el("script", "", async_="async",
                        src="https://ads.tenping.kr/scripts/adsbytenping.min.js")

# [애널리틱스] head에 넣을 태그 만들기 (OFF면 빈 문자열이라 아무것도 안 들어감)
GA_TAGS = ""
if ANALYTICS_ENABLED:
    GA_TAGS = (el("script", "", async_="async",
                  src="https://www.googletagmanager.com/gtag/js?id=" + ANALYTICS_ID)
               + el("script", GA_JS))

# [개인정보] 개인정보(방문 기록) 수집 안내 HTML (애널리틱스와 안내 스위치가 모두 켜져 있을 때만 생성)
PRIVACY_HTML = ""
if ANALYTICS_ENABLED and PRIVACY_NOTICE_ENABLED:
    PRIVACY_HTML = el("p", html.escape(PRIVACY_NOTICE), class_="privacy")

now_str = now.strftime("%Y-%m-%d %H:%M")
head = (
    meta(charset="utf-8")
    + meta(**{"http-equiv": "Content-Security-Policy", "content": CSP})
    # [텐핑] 광고 실적 확인을 위해 사이트 주소(도메인)만 전달
    + meta(name="referrer", content="origin" if TENPING_ENABLED else "no-referrer")
    + meta(name="viewport", content="width=device-width, initial-scale=1")
    + meta(property="og:title", content="오늘의 유머 모음 (" + today + ")")
    + meta(property="og:description", content="루리웹·클리앙·웃긴대학·엠팍·디시·보배드림 등 인기 유머글 모음")
    + meta(property="og:image", content="https://anderson9544.github.io/humor-news/Humor.png")   # [미리보기] 링크 공유 시 대표 이미지
    + el("title", "오늘의 유머 모음")
    + GA_TAGS                                 # [애널리틱스] 구글 애널리틱스 태그 (측정 ID는 맨 위 ANALYTICS_ID)
    + el("script", THEME_JS)
    + el("style", CSS)
)
body = (
    el("div",
       el("h1", "😂 오늘의 유머 모음 (" + today + ")")
       + el("button", "", id="themeBtn", type="button"),
       class_="top")
    + TENPING_TOP                             # [텐핑] 상단 광고 (리스트형)
    + AD_TOP                                  # [큐레이션] 상단 광고 (제목/다크모드 버튼 아래, 범례 위)
    + el("div", legend, class_="legend")
    + el("ul", "".join(lis))
    + TENPING_BOTTOM                          # [텐핑] 하단 광고 (큰 광고형)
    + AD_BOTTOM                               # [큐레이션] 하단 광고 (글 목록 아래, 안내 문구 위)
    + el("p", "매일 오전 11시·밤 11시경 갱신 · 제목을 누르면 원본 사이트가 새 탭으로 열립니다 · 마지막 갱신 " + now_str,
         class_="foot")
    + PRIVACY_HTML                            # [개인정보] 방문 기록 수집 안내 (맨 아래, 갱신 문구 밑)
    + TENPING_SCRIPT                          # [텐핑] 광고 스크립트
)
page = LT + "!doctype html" + GT + "\n" + el("html", el("head", head) + el("body", body), lang="ko")

open("index.html", "w", encoding="utf-8").write(page)
with open(CACHE_FILE, "w", encoding="utf-8") as f:
    json.dump(new_cache, f, ensure_ascii=False, indent=1)
print(f"완료: 총 {len(mixed)}개 글 발행", file=sys.stderr)
