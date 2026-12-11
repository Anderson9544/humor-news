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
