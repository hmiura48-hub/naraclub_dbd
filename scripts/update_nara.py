import json
import os
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

# 汎用ベースURL（シーズン番号・年度をハードコードしない）
STANDINGS_URL = "https://www.jleague.jp/j3/standings/"
JLEAGUE_NARA_DAY_URL = "https://www.jleague.jp/club/nara/day/"
JLEAGUE_NARA_PLAYER_URL = "https://www.jleague.jp/club/nara/player/"
JLEAGUE_MATCH_INDEX_URL = "https://www.jleague.jp/j3/match/"
JLEAGUE_SECTION_BASE_URL = "https://www.jleague.jp/match/section/j3/"
JLEAGUE_SEARCH_BASE_URL = "https://www.jleague.jp/j3/match/search-list/"

NARA_SCHEDULE_INDEX_URL = "https://naraclub.jp/schedule-results/"
NARA_TEAM_INDEX_URL = "https://naraclub.jp/team/"
NARA_NEWS_CANDIDATE_URLS = [
    "https://naraclub.jp/news/",
    "https://naraclub.jp/category/news/",
    "https://naraclub.jp/archives/category/news/",
]
NARA_YT_VIDEOS_URL = "https://www.youtube.com/@naraclubtv/videos"

FOOTBALL_LAB_URLS = [
    "https://www.football-lab.jp/nara/",
    "https://www.football-lab.jp/nara/stats/",
]
SPONAVI_JLEAGUE_URLS = [
    "https://sports.yahoo.co.jp/soccer/j3/schedule/",
    "https://sports.yahoo.co.jp/soccer/j3/",
]

# 外部AI予想JSON/APIのURL（GitHub ActionsのSecrets / 環境変数で任意指定可能）
AI_PREDICTIONS_JSON_URL = os.environ.get("AI_PREDICTIONS_JSON_URL", "").strip()

# 既存フロントエンド（index.html）互換の出力パス
JSON_PATH = Path("data/nara_2026_27_live.json")

# シーズン別 全節マスター日程
# ※ 2027/28シーズンに変わる際は "2027/28": [ ... ] を追加・更新してください
SCHEDULE_MASTERS_BY_SEASON: dict[str, list[dict]] = {
    "2026/27": [
        {"sec": "第1節", "date": "8月9日(日) 19:00", "home": "愛媛FC", "away": "奈良クラブ", "venue": "ニンスタ"},
        {"sec": "第2節", "date": "8月16日(日) 18:00", "home": "奈良クラブ", "away": "鹿児島ユナイテッドFC", "venue": "ロートF"},
        {"sec": "第3節", "date": "8月22日(土) 18:00", "home": "奈良クラブ", "away": "レノファ山口FC", "venue": "ロートF"},
        {"sec": "第4節", "date": "8月29日(土) 18:00", "home": "福島ユナイテッドFC", "away": "奈良クラブ", "venue": "とうスタ"},
        {"sec": "第5節", "date": "9月6日(日) 18:00", "home": "ロアッソ熊本", "away": "奈良クラブ", "venue": "えがおS"},
        {"sec": "第6節", "date": "9月12日(土) 18:00", "home": "奈良クラブ", "away": "FC岐阜", "venue": "ロートF"},
        {"sec": "第7節", "date": "9月19日(土) 19:00", "home": "ガイナーレ鳥取", "away": "奈良クラブ", "venue": "Axis"},
        {"sec": "第8節", "date": "9月26日(土) 15:00", "home": "奈良クラブ", "away": "レイラック滋賀FC", "venue": "ロートF"},
        {"sec": "第9節", "date": "10月3日(土) 14:00", "home": "AC長野パルセイロ", "away": "奈良クラブ", "venue": "長野U"},
        {"sec": "第10節", "date": "10月10日(土) 14:00", "home": "奈良クラブ", "away": "ギラヴァンツ北九州", "venue": "ロートF"},
        {"sec": "第11節", "date": "10月17日(土) 18:00", "home": "ツエーゲン金沢", "away": "奈良クラブ", "venue": "ゴースタ"},
        {"sec": "第12節", "date": "10月21日(水) 19:00", "home": "FC大阪", "away": "奈良クラブ", "venue": "花園"},
        {"sec": "第13節", "date": "10月24日(土) 14:00", "home": "奈良クラブ", "away": "FC琉球", "venue": "ロートF"},
        {"sec": "第14節", "date": "10月31日(土) 14:00", "home": "カマタマーレ讃岐", "away": "奈良クラブ", "venue": "レクザム"},
        {"sec": "第15節", "date": "11月3日(火) 14:00", "home": "奈良クラブ", "away": "ザスパ群馬", "venue": "ロートF"},
        {"sec": "第16節", "date": "11月7日(土) 14:00", "home": "奈良クラブ", "away": "高知ユナイテッドSC", "venue": "ロートF"},
        {"sec": "第17節", "date": "11月15日(日) 14:00", "home": "栃木SC", "away": "奈良クラブ", "venue": "カンセキ"},
        {"sec": "第18節", "date": "11月21日(土) 14:00", "home": "奈良クラブ", "away": "SC相模原", "venue": "ロートF"},
        {"sec": "第19節", "date": "11月25日(水) 19:00", "home": "奈良クラブ", "away": "松本山雅FC", "venue": "ロートF"},
        {"sec": "第20節", "date": "11月28日(土) 14:00", "home": "高知ユナイテッドSC", "away": "奈良クラブ", "venue": "GIKENスタジアム"},
        {"sec": "第21節", "date": "12月6日(日) 14:00", "home": "奈良クラブ", "away": "FC大阪", "venue": "ロートF"},
        {"sec": "第22節", "date": "12月12日(土) 15:00", "home": "FC琉球", "away": "奈良クラブ", "venue": "沖縄県陸"},
        {"sec": "第23節", "date": "2月20日(土) 18:00", "home": "奈良クラブ", "away": "カマタマーレ讃岐", "venue": "ロートF"},
        {"sec": "第24節", "date": "2月27日(土) 18:00", "home": "ザスパ群馬", "away": "奈良クラブ", "venue": "正田醤油"},
        {"sec": "第25節", "date": "3月6日(土) 18:00", "home": "奈良クラブ", "away": "福島ユナイテッドFC", "venue": "ロートF"},
        {"sec": "第26節", "date": "3月13日(土) 18:00", "home": "松本山雅FC", "away": "奈良クラブ", "venue": "サンアル"},
        {"sec": "第27節", "date": "3月17日(水) 18:00", "home": "奈良クラブ", "away": "ロアッソ熊本", "venue": "ロートF"},
        {"sec": "第28節", "date": "3月20日(土) 18:00", "home": "奈良クラブ", "away": "愛媛FC", "venue": "ロートF"},
        {"sec": "第29節", "date": "3月27日(土) 18:00", "home": "鹿児島ユナイテッドFC", "away": "奈良クラブ", "venue": "白波スタ"},
        {"sec": "第30節", "date": "4月3日(土) 18:00", "home": "奈良クラブ", "away": "ガイナーレ鳥取", "venue": "ロートF"},
        {"sec": "第31節", "date": "4月10日(土) 18:00", "home": "FC岐阜", "away": "奈良クラブ", "venue": "長良川"},
        {"sec": "第32節", "date": "4月17日(土) 18:00", "home": "ツエーゲン金沢", "away": "奈良クラブ", "venue": "ゴースタ"},
        {"sec": "第33節", "date": "4月24日(土) 18:00", "home": "レイラック滋賀FC", "away": "奈良クラブ", "venue": "平和堂HATO"},
        {"sec": "第34節", "date": "4月29日(木・祝) 18:00", "home": "レノファ山口FC", "away": "奈良クラブ", "venue": "みらスタ"},
        {"sec": "第35節", "date": "5月3日(月・祝) 18:00", "home": "奈良クラブ", "away": "AC長野パルセイロ", "venue": "ロートF"},
        {"sec": "第36節", "date": "5月9日(日) 18:00", "home": "ギラヴァンツ北九州", "away": "奈良クラブ", "venue": "ミクスタ"},
        {"sec": "第37節", "date": "5月15日(土) 18:00", "home": "SC相模原", "away": "奈良クラブ", "venue": "ギオンス"},
        {"sec": "第38節", "date": "5月23日(日) 18:00", "home": "奈良クラブ", "away": "栃木SC", "venue": "ロートF"},
    ],
}

# 次節の他会場フォールバック（スクレイピングで同一節の10試合が揃わない場合の補助）
DEFAULT_NEXT_ROUND_FIXTURES: list[dict] = [
    {"id": "f1", "home": "FC琉球", "away": "奈良クラブ", "isNara": True},
    {"id": "f2", "home": "レイラック滋賀FC", "away": "AC長野パルセイロ", "isNara": False},
    {"id": "f3", "home": "ギラヴァンツ北九州", "away": "福島ユナイテッドFC", "isNara": False},
    {"id": "f4", "home": "ザスパ群馬", "away": "ガイナーレ鳥取", "isNara": False},
    {"id": "f5", "home": "FC大阪", "away": "SC相模原", "isNara": False},
    {"id": "f6", "home": "ロアッソ熊本", "away": "ツエーゲン金沢", "isNara": False},
    {"id": "f7", "home": "栃木SC", "away": "FC岐阜", "isNara": False},
    {"id": "f8", "home": "高知ユナイテッドSC", "away": "レノファ山口FC", "isNara": False},
    {"id": "f9", "home": "鹿児島ユナイテッドFC", "away": "松本山雅FC", "isNara": False},
    {"id": "f10", "home": "カマタマーレ讃岐", "away": "愛媛FC", "isNara": False},
]

PREFECTURES = (
    "北海道|青森県|岩手県|宮城県|秋田県|山形県|福島県|茨城県|栃木県|群馬県|"
    "埼玉県|千葉県|東京都|神奈川県|新潟県|富山県|石川県|福井県|山梨県|長野県|"
    "岐阜県|静岡県|愛知県|三重県|滋賀県|京都府|大阪府|兵庫県|奈良県|和歌山県|"
    "鳥取県|島根県|岡山県|広島県|山口県|徳島県|香川県|愛媛県|高知県|福岡県|"
    "佐賀県|長崎県|熊本県|大分県|宮崎県|鹿児島県|沖縄県"
)

J3_CLUB_KEYWORDS = [
    "奈良クラブ",
    "奈良",
    "八戸",
    "岩手",
    "福島",
    "栃木SC",
    "栃木シティ",
    "栃木",
    "群馬",
    "大宮",
    "相模原",
    "Y.S.C.C.横浜",
    "YS横浜",
    "松本",
    "長野",
    "金沢",
    "沼津",
    "岐阜",
    "滋賀",
    "FC大阪",
    "鳥取",
    "讃岐",
    "愛媛",
    "今治",
    "高知",
    "北九州",
    "熊本",
    "宮崎",
    "鹿児島",
    "琉球",
    "山口",
]

INVALID_CLUB_TOKENS = (
    "入場",
    "可能数",
    "チケット",
    "詳細",
    "未定",
    "ロート",
    "スタジアム",
    "会場",
    "席種",
    "自由席",
    "指定席",
    "ビジター",
    "ゴール裏",
    "バック",
    "メイン",
    "完売",
    "発売",
    "放送",
    "配信",
    "DAZN",
    "開催",
    "中止",
    "延期",
    "試合",
    "結果",
    "予定",
    "順位",
)


def resolve_season_info(now_jst: datetime) -> dict:
    start_year = now_jst.year if now_jst.month >= 7 else now_jst.year - 1
    end_year = start_year + 1
    end_year_short = end_year % 100
    label = f"{start_year}/{end_year_short:02d}"
    slug = f"{start_year}-{end_year_short:02d}"
    return {
        "start_year": start_year,
        "end_year": end_year,
        "label": label,
        "slug": slug,
    }


def fetch_html(url: str) -> str:
    req = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
        },
    )
    with urlopen(req, timeout=20) as res:
        raw = res.read()
        for enc in ("utf-8", "cp932", "euc-jp"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")


def fetch_json_remote(url: str) -> dict | list | None:
    req = Request(
        url,
        headers={
            "User-Agent": "NaraClubDashboardBot/1.0",
            "Accept": "application/json",
        },
    )
    with urlopen(req, timeout=15) as res:
        raw = res.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def is_valid_page_html(html: str) -> bool:
    if not html or len(html) < 500:
        return False
    if "指定されたページは存在しません" in html or "404 Not Found" in html:
        return False
    return True


def to_int(text: str, default: int = 0) -> int:
    cleaned = re.sub(r"[^0-9-]", "", text or "")
    try:
        return int(cleaned)
    except ValueError:
        return default


def normalize_name(name: str) -> str:
    s = unicodedata.normalize("NFKC", name or "")
    s = (
        s.replace("﨑", "崎")
        .replace("髙", "高")
        .replace("濱", "浜")
        .replace("邊", "辺")
        .replace("邉", "辺")
    )
    s = re.sub(r"[・･\s　\-‐‑–—―/／()（）\[\]「」『』.,．,、。:：;；!！?？*＊#＃]+", "", s)
    return s.strip().lower()


def get_name_aliases(full_name: str) -> list[str]:
    norm_full = normalize_name(full_name)
    aliases = [norm_full] if norm_full else []
    raw_norm = unicodedata.normalize("NFKC", full_name or "").strip()
    tokens = [t for t in re.split(r"[・･\s　]+", raw_norm) if t]
    if len(tokens) >= 2:
        first_norm = normalize_name(tokens[0])
        if len(first_norm) >= 3 and first_norm not in aliases:
            aliases.append(first_norm)
    return aliases


def detect_pos(text: str) -> str | None:
    u = unicodedata.normalize("NFKC", text or "").upper().strip()
    if u in {"GK", "DF", "MF", "FW"}:
        return u
    for code in ("GK", "DF", "MF", "FW"):
        if re.search(rf"(?<![A-Z]){code}(?![A-Z])", u):
            return code
    return None


def clean_club_name(raw_club: str) -> str:
    text = unicodedata.normalize("NFKC", re.sub(r"\s+", " ", raw_club or "")).strip()
    if not text:
        return ""
    parts = text.split(" ")
    if len(parts) >= 2:
        first = parts[0]
        rest = " ".join(parts[1:])
        if rest.lower() == first.lower() or rest.lower() in first.lower():
            return first
    return text


def format_ko_hm(raw_ko: str) -> str:
    m = re.search(r"\b(\d{1,2}):(\d{2})(?::\d{2})?\b", unicodedata.normalize("NFKC", raw_ko or ""))
    if not m:
        return ""
    hh = int(m.group(1))
    mm = int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return f"{hh}:{mm:02d}"
    return ""


def clean_date_text(raw_date: str, raw_ko: str) -> str:
    d = unicodedata.normalize("NFKC", raw_date or "")
    d = re.sub(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", "", d)
    d = re.sub(r"\b\d{1,2}:\d{2}:\d{2}\b", lambda m: format_ko_hm(m.group(0)), d)
    d = re.sub(r"\s+", " ", d).strip()
    ko = format_ko_hm(raw_ko)
    if ko and ko not in d:
        return f"{d} {ko}".strip()
    return d


def extract_ymd(date_str: str, season_start_year: int | None = None) -> tuple[int, int, int] | None:
    s = unicodedata.normalize("NFKC", date_str or "")

    m_full = re.search(r"(20\d{2})[/.-](\d{1,2})[/.-](\d{1,2})", s)
    if m_full:
        return int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))

    m_short_y = re.search(r"(?<!\d)(\d{2})/(\d{1,2})/(\d{1,2})(?!\d)", s)
    if m_short_y:
        yy, mo, dy = int(m_short_y.group(1)), int(m_short_y.group(2)), int(m_short_y.group(3))
        if 20 <= yy <= 99 and 1 <= mo <= 12 and 1 <= dy <= 31:
            return 2000 + yy, mo, dy

    m_kanji_y = re.search(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", s)
    if m_kanji_y:
        return int(m_kanji_y.group(1)), int(m_kanji_y.group(2)), int(m_kanji_y.group(3))

    mo = dy = None
    m_kanji = re.search(r"(\d{1,2})月(\d{1,2})日", s)
    if m_kanji:
        mo, dy = int(m_kanji.group(1)), int(m_kanji.group(2))
    else:
        m_md = re.search(r"(?<!\d/)(\d{1,2})/(\d{1,2})(?!/)", s)
        if m_md:
            mo, dy = int(m_md.group(1)), int(m_md.group(2))

    if mo is not None and dy is not None and 1 <= mo <= 12 and 1 <= dy <= 31:
        if season_start_year is not None:
            yr = season_start_year if mo >= 7 else season_start_year + 1
        else:
            yr = 0
        return yr, mo, dy

    return None


def is_date_in_season(ymd: tuple[int, int, int] | None, season_start_year: int) -> bool:
    if not ymd:
        return False
    yr, mo, _ = ymd
    if yr == 0:
        return True
    return (yr == season_start_year and mo >= 7) or (yr == season_start_year + 1 and mo <= 6)


def date_sort_tuple(date_str: str, season_start_year: int) -> tuple[int, int, int, int]:
    ymd = extract_ymd(date_str, season_start_year)
    if not ymd:
        return (9999, 99, 99, 9999)
    yr, mo, dy = ymd
    ko = format_ko_hm(date_str)
    if ko:
        hh, mm = map(int, ko.split(":"))
        return (yr, mo, dy, hh * 60 + mm)
    return (yr, mo, dy, 9999)


def is_valid_j3_club(name: str) -> bool:
    c = clean_club_name(name)
    if not c or len(c) > 22:
        return False
    if any(tok in c for tok in INVALID_CLUB_TOKENS):
        return False
    return any(kw in c for kw in J3_CLUB_KEYWORDS)


def discover_season_page_url(index_url: str, season_slug: str, fallback_suffix: str) -> str:
    fallback_url = urljoin(index_url, quote(f"{season_slug}{fallback_suffix}"))
    try:
        html = fetch_html(index_url)
        if not is_valid_page_html(html):
            return fallback_url
        soup = BeautifulSoup(html, "html.parser")

        candidates: list[tuple[int, str]] = []
        for a in soup.select("a[href]"):
            href = a.get("href") or ""
            abs_url = urljoin(index_url, href)
            if not abs_url.startswith(index_url.rstrip("/")):
                continue
            decoded_text = unicodedata.normalize(
                "NFKC", f"{abs_url} {a.get_text(' ', strip=True)}"
            )
            if season_slug in decoded_text or season_slug.replace("-", "/") in decoded_text:
                return abs_url

            m_yr = re.search(r"(20\d{2})[-/](\d{2})", decoded_text)
            if m_yr:
                candidates.append((int(m_yr.group(1)), abs_url))

        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            return candidates[0][1]
    except Exception:
        pass

    return fallback_url


def fetch_j3_standings() -> list[dict]:
    html = fetch_html(STANDINGS_URL)
    soup = BeautifulSoup(html, "html.parser")
    standings = []

    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
        if len(cells) < 10:
            continue
        rank = to_int(cells[0], default=-1)
        club = clean_club_name(cells[1])
        if rank < 1 or rank > 25 or not club:
            continue

        pts = to_int(cells[2])
        played = to_int(cells[3])
        w = to_int(cells[4])
        d = to_int(cells[5])
        l = to_int(cells[6])
        gf = to_int(cells[7])
        ga = to_int(cells[8])
        gd = to_int(cells[9], default=gf - ga)

        standings.append(
            {
                "rank": rank,
                "club": club,
                "pts": pts,
                "played": played,
                "w": w,
                "d": d,
                "l": l,
                "gf": gf,
                "ga": ga,
                "gd": gd,
            }
        )

    unique_by_rank = {}
    for row in standings:
        if row["rank"] not in unique_by_rank:
            unique_by_rank[row["rank"]] = row
    return [unique_by_rank[r] for r in sorted(unique_by_rank)]


def parse_match_card(match_text: str) -> tuple[str, str]:
    cleaned = unicodedata.normalize("NFKC", re.sub(r"\s+", " ", match_text or "")).strip()
    parts = re.split(r"\s+(?:vs\.?|VS\.?|ー|-)\s+", cleaned, maxsplit=1)
    if len(parts) == 2:
        return clean_club_name(parts[0]), clean_club_name(parts[1])
    return clean_club_name(cleaned), "奈良クラブ"


def parse_score(score_text: str) -> tuple[int, int] | None:
    norm = unicodedata.normalize("NFKC", score_text or "")
    m = re.search(r"(?<!\d)(\d{1,2})\s*[-–−ー]\s*(\d{1,2})(?!\d)", norm)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def parse_matches_from_html_soup(
    soup: BeautifulSoup, season_start_year: int
) -> tuple[list[dict], list[dict]]:
    res_list: list[dict] = []
    up_list: list[dict] = []

    for row_el in soup.select("tr, li, article, div"):
        if row_el.name == "div" and len(row_el.find_all(["tr", "li", "article"])) > 0:
            continue

        txt = unicodedata.normalize("NFKC", re.sub(r"\s+", " ", row_el.get_text(" ", strip=True))).strip()
        if not txt or len(txt) > 400 or "奈良" not in txt:
            continue
        if any(cup in txt for cup in ["ルヴァン", "天皇杯", "予選", "プレーオフ"]):
            continue
        if any(tok in txt for tok in ["入場可能数", "チケット", "発売中", "先行抽選"]):
            continue

        ymd = extract_ymd(txt, season_start_year)
        if not ymd or not is_date_in_season(ymd, season_start_year):
            continue

        m_sec = re.search(r"第(\d{1,2})節", txt)
        sec_str = f"第{m_sec.group(1)}節" if m_sec else ""

        txt_clean = re.sub(r"(?:20)?\d{2}[/.-]\d{1,2}[/.-]\d{1,2}", " ", txt)
        txt_clean = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", txt_clean)
        txt_clean = re.sub(r"第\d{1,2}節", " ", txt_clean)

        m_wd = re.search(r"\(([月火水木金土日](?:・祝)?)\)", txt)
        wd_str = f"({m_wd.group(1)})" if m_wd else ""
        ko_hm = format_ko_hm(txt)
        ko_str = f" {ko_hm}" if ko_hm else ""
        date_formatted = f"{ymd[1]}月{ymd[2]}日{wd_str}{ko_str}"

        m_venue = re.search(
            r"(ロートフィールド奈良|ロートF|沖縄県総合運動公園陸上競技場|沖縄県陸|タピック県総ひやごん|レクザム|正田醤油|とうスタ|サンアル|えがおS|白波スタ|Axis|ヒマスタ|ゴースタ|みらスタ|ミクスタ|ギオンス|カンセキ|ニンスタ|鞄工房|維新|味スタ|ニッパツ|等々力|パナスタ|ヨドコウ|サンガS|ノエスタ|エディオン|長野U|花園|GIKENスタジアム|長良川|平和堂HATO|未定)",
            txt,
        )
        venue_str = m_venue.group(1) if m_venue else ""

        m_score = re.search(
            r"([^\s/・|｜()（）]{2,20})\s+(\d{1,2})\s*[-–−ー]\s*(\d{1,2})\s+([^\s/・|｜()（）]{2,20})",
            txt_clean,
        )
        if m_score:
            h_c = clean_club_name(m_score.group(1))
            hs_s, as_s = m_score.group(2), m_score.group(3)
            a_c = clean_club_name(m_score.group(4))
            if (
                is_valid_j3_club(h_c)
                and is_valid_j3_club(a_c)
                and h_c != a_c
                and ("奈良" in h_c or "奈良" in a_c)
            ):
                res_list.append(
                    {
                        "sec": sec_str,
                        "date": date_formatted,
                        "home": h_c,
                        "away": a_c,
                        "hs": int(hs_s),
                        "as": int(as_s),
                        "venue": venue_str,
                    }
                )
                continue

        m_vs = re.search(
            r"([^\s/・|｜()（）]{2,20})\s*(?:vs\.?|VS\.?|対|ー|－)\s*([^\s/・|｜()（）]{2,20})",
            txt_clean,
        )
        if m_vs:
            h_c, a_c = clean_club_name(m_vs.group(1)), clean_club_name(m_vs.group(2))
            if (
                is_valid_j3_club(h_c)
                and is_valid_j3_club(a_c)
                and h_c != a_c
                and ("奈良" in h_c or "奈良" in a_c)
            ):
                up_list.append(
                    {
                        "sec": sec_str,
                        "date": date_formatted,
                        "home": h_c,
                        "away": a_c,
                        "venue": venue_str,
                    }
                )

    return res_list, up_list


def fetch_jleague_day_matches(season_start_year: int) -> tuple[list[dict], list[dict]]:
    jl_results: list[dict] = []
    jl_upcoming: list[dict] = []

    target_urls = [
        JLEAGUE_NARA_DAY_URL,
        f"{JLEAGUE_SEARCH_BASE_URL}?startdate={season_start_year}-07-01&enddate={season_start_year + 1}-06-30&period=custom&club=nara",
    ]
    seen_u: set[str] = set()

    for u in target_urls:
        if u in seen_u:
            continue
        seen_u.add(u)
        try:
            html = fetch_html(u)
            if not is_valid_page_html(html):
                continue
            soup = BeautifulSoup(html, "html.parser")
            r0, u0 = parse_matches_from_html_soup(soup, season_start_year)
            jl_results.extend(r0)
            jl_upcoming.extend(u0)
        except Exception:
            continue

    return jl_results, jl_upcoming


def fetch_sponavi_all_nara_matches(season_start_year: int) -> tuple[list[dict], list[dict]]:
    sp_results: list[dict] = []
    sp_upcoming: list[dict] = []
    for url in SPONAVI_JLEAGUE_URLS:
        try:
            html = fetch_html(url)
            if not is_valid_page_html(html):
                continue
            soup = BeautifulSoup(html, "html.parser")
            r_i, u_i = parse_matches_from_html_soup(soup, season_start_year)
            sp_results.extend(r_i)
            sp_upcoming.extend(u_i)
            if sp_results or sp_upcoming:
                break
        except Exception:
            continue
    return sp_results, sp_upcoming


def _extract_fixture_pairs_from_soup(
    soup: BeautifulSoup,
    target_sec_num: int | None,
    strict_section: bool,
) -> list[tuple[str, str]]:
    """HTML内からJ3の対戦カード（ホーム, アウェイ）を抽出"""
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def push(h_raw: str, a_raw: str) -> None:
        h_c = clean_club_name(h_raw)
        a_c = clean_club_name(a_raw)
        if not (is_valid_j3_club(h_c) and is_valid_j3_club(a_c)) or h_c == a_c:
            return
        if (h_c, a_c) not in seen:
            seen.add((h_c, a_c))
            pairs.append((h_c, a_c))

    for tr in soup.select("table tr"):
        row_txt = unicodedata.normalize(
            "NFKC", re.sub(r"\s+", " ", tr.get_text(" ", strip=True))
        ).strip()
        if not row_txt or any(cup in row_txt for cup in ["ルヴァン", "天皇杯", "プレーオフ", "予選"]):
            continue
        if target_sec_num is not None:
            m_sec = re.search(r"第(\d{1,2})節", row_txt)
            if m_sec and int(m_sec.group(1)) != target_sec_num:
                continue
            if strict_section and not m_sec:
                page_h = unicodedata.normalize(
                    "NFKC", " ".join(h.get_text(" ", strip=True) for h in soup.select("h1, h2, .sectionTitle"))
                )
                if f"第{target_sec_num}節" not in page_h:
                    continue

        clubs_in_row: list[str] = []
        for td in tr.find_all(["td", "th"]):
            cell_txt = clean_club_name(td.get_text(" ", strip=True))
            if is_valid_j3_club(cell_txt) and cell_txt not in clubs_in_row:
                clubs_in_row.append(cell_txt)
        if len(clubs_in_row) == 2:
            push(clubs_in_row[0], clubs_in_row[1])
            if len(pairs) >= 10:
                return pairs

    for row_el in soup.select("tr, li, article, div"):
        if row_el.name == "div" and len(row_el.find_all(["tr", "li", "article"])) > 0:
            continue
        txt = unicodedata.normalize(
            "NFKC", re.sub(r"\s+", " ", row_el.get_text(" ", strip=True))
        ).strip()
        if not txt or len(txt) > 360:
            continue
        if any(cup in txt for cup in ["ルヴァン", "天皇杯", "プレーオフ", "予選"]):
            continue

        if target_sec_num is not None:
            row_sec_m = re.search(r"第(\d{1,2})節", txt)
            if row_sec_m and int(row_sec_m.group(1)) != target_sec_num:
                continue

        txt_clean = re.sub(r"(?:20)?\d{2}[/.-]\d{1,2}[/.-]\d{1,2}", " ", txt)
        txt_clean = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", txt_clean)
        txt_clean = re.sub(r"第\d{1,2}節", " ", txt_clean)

        m_vs = re.search(
            r"([^\s/・|｜()（）]{2,20})\s*(?:vs\.?|VS\.?|対|ー|－|\d{1,2}\s*[-–−ー]\s*\d{1,2})\s*([^\s/・|｜()（）]{2,20})",
            txt_clean,
        )
        if m_vs:
            push(m_vs.group(1), m_vs.group(2))
            if len(pairs) >= 10:
                break

    return pairs


def fetch_round_fixtures_all_j3(
    next_match: dict | None,
    season_start_year: int,
    standings: list[dict] | None = None,
) -> tuple[str, list[dict]]:
    """次節（nextMatchの節番号）の全J3対戦カードを取得し、節が変わっても自動追従する"""
    target_sec = (next_match or {}).get("sec") or ""
    m_sec_num = re.search(r"(\d{1,2})", target_sec)
    target_sec_num = int(m_sec_num.group(1)) if m_sec_num else None

    if not target_sec and standings:
        played_vals = [int(r.get("played", 0)) for r in standings if isinstance(r, dict)]
        if played_vals:
            max_played = max(played_vals)
            if max_played > 0:
                target_sec_num = max_played + 1
                target_sec = f"第{target_sec_num}節"

    collected_pairs: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()

    def merge_pairs(new_pairs: list[tuple[str, str]]) -> None:
        for h_c, a_c in new_pairs:
            if (h_c, a_c) not in seen_pairs:
                seen_pairs.add((h_c, a_c))
                collected_pairs.append((h_c, a_c))

    candidate_urls: list[tuple[str, bool]] = []
    if target_sec_num is not None:
        candidate_urls.append((f"{JLEAGUE_SECTION_BASE_URL}{target_sec_num}/", False))
    candidate_urls.append((JLEAGUE_MATCH_INDEX_URL, True))
    candidate_urls.append(
        (
            f"{JLEAGUE_SEARCH_BASE_URL}?startdate={season_start_year}-07-01&enddate={season_start_year + 1}-06-30&period=custom",
            True,
        )
    )
    for sp_url in SPONAVI_JLEAGUE_URLS:
        candidate_urls.append((sp_url, True))

    for url, strict_sec in candidate_urls:
        if len(collected_pairs) >= 10:
            break
        try:
            html = fetch_html(url)
            if not is_valid_page_html(html):
                continue
            soup = BeautifulSoup(html, "html.parser")
            extracted = _extract_fixture_pairs_from_soup(soup, target_sec_num, strict_sec)
            merge_pairs(extracted)
        except Exception:
            continue

    fixtures: list[dict] = []
    has_nara = False

    for idx, (h_c, a_c) in enumerate(collected_pairs[:10], start=1):
        is_nara = ("奈良" in h_c) or ("奈良" in a_c)
        if is_nara:
            has_nara = True
        fixtures.append(
            {
                "id": f"f{idx}",
                "home": h_c,
                "away": a_c,
                "isNara": is_nara,
            }
        )

    if next_match and next_match.get("home") and next_match.get("away"):
        n_home = clean_club_name(next_match["home"])
        n_away = clean_club_name(next_match["away"])
        if ("奈良" in n_home or "奈良" in n_away) and not has_nara:
            fixtures.insert(
                0,
                {
                    "id": "f_nara",
                    "home": n_home,
                    "away": n_away,
                    "isNara": True,
                },
            )
            fixtures = fixtures[:10]

    if len(fixtures) < 2:
        fallback = [dict(item) for item in DEFAULT_NEXT_ROUND_FIXTURES]
        if next_match and next_match.get("home") and next_match.get("away"):
            n_home = clean_club_name(next_match["home"])
            n_away = clean_club_name(next_match["away"])
            if "奈良" in n_home or "奈良" in n_away:
                others = [item for item in fallback if not item.get("isNara")]
                fixtures = [
                    {"id": "f_nara", "home": n_home, "away": n_away, "isNara": True},
                    *others[:9],
                ]
        else:
            fixtures = fallback

    return target_sec, fixtures


def _find_club_standing(standings: list[dict] | None, club_name: str) -> dict | None:
    if not standings or not club_name:
        return None
    target = clean_club_name(club_name)
    for row in standings:
        c = clean_club_name(row.get("club") or "")
        if c and (c in target or target in c):
            return row
    return None


def _compute_team_rating(
    club_row: dict | None,
    is_home: bool = False,
    nara_goal_boost: float = 0.0,
) -> float:
    if not club_row:
        return 0.0
    played = max(1, int(club_row.get("played") or 1))
    pts_pm = float(club_row.get("pts") or 0) / played
    gd_pm = float(club_row.get("gd") or 0) / played
    gf_pm = float(club_row.get("gf") or 0) / played
    home_adj = 0.16 if is_home else -0.06
    return pts_pm * 10.0 + gd_pm * 4.2 + gf_pm * 1.6 + home_adj + nara_goal_boost


def _build_model_ai_predictions(
    fixtures: list[dict],
    standings: list[dict] | None,
    players: list[dict] | None,
    round_sec: str,
    now_str: str,
) -> tuple[dict[str, dict], dict]:
    """外部URL未指定・失敗時のサーバー側AI予想モデル（順位表・選手得点力を反映）"""
    top_goals = 0
    if players:
        top_goals = max(int(p.get("goals") or 0) for p in players if isinstance(p, dict))
    nara_attack_bonus = min(0.35, top_goals * 0.03)

    preds: dict[str, dict] = {}
    for f in fixtures:
        fid = f.get("id") or f"{f.get('home')}_{f.get('away')}"
        home = f.get("home") or ""
        away = f.get("away") or ""
        is_nara_home = "奈良" in home
        is_nara_away = "奈良" in away

        h_row = _find_club_standing(standings, home)
        a_row = _find_club_standing(standings, away)

        h_rating = _compute_team_rating(
            h_row,
            is_home=True,
            nara_goal_boost=nara_attack_bonus if is_nara_home else 0.0,
        )
        a_rating = _compute_team_rating(
            a_row,
            is_home=False,
            nara_goal_boost=nara_attack_bonus if is_nara_away else 0.0,
        )

        diff = h_rating - a_rating
        if diff >= 2.2:
            choice, hs, as_, reason = "home", 2, 0, f"{home}の攻撃力・勝点指標が優位"
        elif diff >= 0.75:
            choice, hs, as_, reason = "home", 1, 0, f"{home}がホーム優位で競り勝ち予想"
        elif diff <= -2.2:
            choice, hs, as_, reason = "away", 0, 2, f"{away}の勝点・得失点指標が優位"
        elif diff <= -0.75:
            choice, hs, as_, reason = "away", 0, 1, f"{away}がアウェイで優勢予想"
        else:
            choice, hs, as_, reason = "draw", 1, 1, "両チームの指標が拮抗しドロー予想"

        preds[fid] = {
            "home": home,
            "away": away,
            "choice": choice,
            "hs": hs,
            "as": as_,
            "reason": reason,
        }

    meta = {
        "sourceType": "server_model",
        "sourceLabel": "J3スタッツAIモデル",
        "roundSec": round_sec,
        "updatedAt": now_str,
    }
    return preds, meta


def fetch_external_ai_predictions(
    fixtures: list[dict],
    standings: list[dict] | None,
    players: list[dict] | None,
    round_sec: str,
    now_str: str,
) -> tuple[dict[str, dict], dict]:
    """外部AI予想JSON/APIがあれば取得し、無ければサーバー側AIモデルで生成"""
    if AI_PREDICTIONS_JSON_URL:
        try:
            payload = fetch_json_remote(AI_PREDICTIONS_JSON_URL)
            raw_items: list[dict] = []
            if isinstance(payload, dict):
                if isinstance(payload.get("predictions"), list):
                    raw_items = payload["predictions"]
                elif isinstance(payload.get("matches"), list):
                    raw_items = payload["matches"]
            elif isinstance(payload, list):
                raw_items = payload

            by_club_pair: dict[tuple[str, str], dict] = {}
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                h_c = clean_club_name(item.get("home") or "")
                a_c = clean_club_name(item.get("away") or "")
                hs_raw = item.get("hs")
                as_raw = item.get("as")
                choice = (item.get("choice") or "").strip().lower()

                if isinstance(hs_raw, int) and isinstance(as_raw, int):
                    hs, as_ = hs_raw, as_raw
                    if not choice:
                        choice = "home" if hs > as_ else ("away" if as_ > hs else "draw")
                else:
                    if choice == "home":
                        hs, as_ = 2, 0
                    elif choice == "away":
                        hs, as_ = 0, 2
                    else:
                        choice, hs, as_ = "draw", 1, 1

                if h_c and a_c:
                    by_club_pair[(h_c, a_c)] = {
                        "home": h_c,
                        "away": a_c,
                        "choice": choice,
                        "hs": hs,
                        "as": as_,
                        "reason": str(item.get("reason") or "外部AI予想データ反映"),
                    }

            if by_club_pair:
                model_preds, _ = _build_model_ai_predictions(
                    fixtures, standings, players, round_sec, now_str
                )
                merged: dict[str, dict] = {}
                for f in fixtures:
                    fid = f.get("id") or f"{f.get('home')}_{f.get('away')}"
                    h_c = clean_club_name(f.get("home") or "")
                    a_c = clean_club_name(f.get("away") or "")
                    matched = by_club_pair.get((h_c, a_c))
                    if not matched:
                        for (kh, ka), val in by_club_pair.items():
                            if (kh in h_c or h_c in kh) and (ka in a_c or a_c in ka):
                                matched = val
                                break
                    merged[fid] = matched or model_preds.get(fid, {})

                return merged, {
                    "sourceType": "external_url",
                    "sourceLabel": "外部AI予想フィード",
                    "roundSec": round_sec,
                    "updatedAt": now_str,
                }
        except Exception:
            pass

    return _build_model_ai_predictions(fixtures, standings, players, round_sec, now_str)


def _apply_master_schedule(
    master_list: list[dict],
    scraped_results: list[dict],
    scraped_upcoming: list[dict],
    season_start_year: int,
) -> tuple[list[dict], list[dict]]:
    """全節マスターをベースにし、取得できた結果（スコア）と最新の日時・会場を反映"""
    score_by_sec: dict[str, tuple[int, int]] = {}
    score_by_ymd: dict[tuple[int, int, int], tuple[int, int]] = {}
    meta_by_sec: dict[str, dict] = {}
    meta_by_ymd: dict[tuple[int, int, int], dict] = {}

    for item in scraped_results + scraped_upcoming:
        sec = (item.get("sec") or "").strip()
        ymd = extract_ymd(item.get("date") or "", season_start_year)
        if sec and sec not in meta_by_sec:
            meta_by_sec[sec] = item
        if ymd and ymd not in meta_by_ymd:
            meta_by_ymd[ymd] = item

    for r in scraped_results:
        if r.get("hs") is None or r.get("as") is None:
            continue
        pair = (int(r["hs"]), int(r["as"]))
        sec = (r.get("sec") or "").strip()
        ymd = extract_ymd(r.get("date") or "", season_start_year)
        if sec:
            score_by_sec[sec] = pair
        if ymd:
            score_by_ymd[ymd] = pair

    results: list[dict] = []
    upcoming: list[dict] = []

    for base in master_list:
        merged = dict(base)
        sec = (merged.get("sec") or "").strip()
        base_ymd = extract_ymd(merged.get("date") or "", season_start_year)

        scraped_meta = meta_by_sec.get(sec) or (meta_by_ymd.get(base_ymd) if base_ymd else None)
        if scraped_meta:
            if scraped_meta.get("date"):
                merged["date"] = scraped_meta["date"]
            if scraped_meta.get("venue"):
                merged["venue"] = scraped_meta["venue"]

        score_pair = score_by_sec.get(sec) or (score_by_ymd.get(base_ymd) if base_ymd else None)
        if score_pair is not None:
            merged["hs"], merged["as"] = score_pair
            results.append(merged)
        else:
            upcoming.append(merged)

    return results, upcoming


def fetch_j3_matches(
    schedule_url: str,
    season_start_year: int,
    season_label: str = "",
) -> tuple[list[dict], list[dict]]:
    club_results: list[dict] = []
    club_upcoming: list[dict] = []
    j3_row_counter = 0

    try:
        html = fetch_html(schedule_url)
        if is_valid_page_html(html):
            soup = BeautifulSoup(html, "html.parser")

            for table in soup.select("table"):
                prev_heading = table.find_previous(["h2", "h3", "h4"])
                heading_text = unicodedata.normalize(
                    "NFKC", prev_heading.get_text(" ", strip=True) if prev_heading else ""
                )
                if any(cup in heading_text for cup in ["ルヴァン", "天皇杯", "予選"]):
                    continue

                for tr in table.find_all("tr"):
                    tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                    if len(tds) < 4:
                        continue

                    row_joined = unicodedata.normalize("NFKC", " ".join(tds))
                    if any(cup in row_joined for cup in ["ルヴァン", "天皇杯", "予選"]):
                        continue

                    comp_norm = unicodedata.normalize("NFKC", tds[4] if len(tds) > 4 else "")
                    if comp_norm and "J3" not in comp_norm:
                        continue

                    home, away = parse_match_card(tds[1])
                    if not (is_valid_j3_club(home) and is_valid_j3_club(away) and home != away):
                        continue
                    if "奈良" not in home and "奈良" not in away:
                        continue

                    ymd = extract_ymd(tds[0], season_start_year)
                    if ymd and not is_date_in_season(ymd, season_start_year):
                        continue

                    j3_row_counter += 1
                    m_sec = re.search(r"第(\d{1,2})節", row_joined)
                    sec_label = f"第{m_sec.group(1)}節" if m_sec else f"第{j3_row_counter}節"
                    date_full = clean_date_text(tds[0], tds[2] if len(tds) > 2 else "")
                    venue_str = tds[6] if len(tds) > 6 else (tds[5] if len(tds) > 5 else "")
                    score_pair = parse_score(tds[3])

                    if score_pair is not None:
                        hs, as_ = score_pair
                        club_results.append(
                            {
                                "sec": sec_label,
                                "date": date_full,
                                "home": home,
                                "away": away,
                                "hs": hs,
                                "as": as_,
                                "venue": venue_str,
                            }
                        )
                    else:
                        club_upcoming.append(
                            {
                                "sec": sec_label,
                                "date": date_full,
                                "home": home,
                                "away": away,
                                "venue": venue_str,
                            }
                        )

            extra_res, extra_up = parse_matches_from_html_soup(soup, season_start_year)
            club_results.extend(extra_res)
            club_upcoming.extend(extra_up)
    except Exception:
        pass

    jl_results, jl_upcoming = fetch_jleague_day_matches(season_start_year)
    sp_results, sp_upcoming = fetch_sponavi_all_nara_matches(season_start_year)

    all_scraped_results = club_results + jl_results + sp_results
    all_scraped_upcoming = club_upcoming + jl_upcoming + sp_upcoming

    master_list = SCHEDULE_MASTERS_BY_SEASON.get(season_label)
    if master_list:
        return _apply_master_schedule(
            master_list, all_scraped_results, all_scraped_upcoming, season_start_year
        )

    sec_by_ymd: dict[tuple[int, int, int], str] = {}
    for item in all_scraped_results + all_scraped_upcoming:
        ymd = extract_ymd(item.get("date") or "", season_start_year)
        if ymd and item.get("sec") and ymd not in sec_by_ymd:
            sec_by_ymd[ymd] = item["sec"]

    merged_results: list[dict] = []
    seen_res_keys: set[tuple] = set()
    for item in all_scraped_results:
        ymd = extract_ymd(item.get("date") or "", season_start_year)
        if ymd and not is_date_in_season(ymd, season_start_year):
            continue
        dedup_key = ymd if ymd else (item.get("sec"), item.get("home"), item.get("away"))
        if dedup_key in seen_res_keys:
            continue
        seen_res_keys.add(dedup_key)
        if ymd and ymd in sec_by_ymd:
            item["sec"] = sec_by_ymd[ymd]
        merged_results.append(item)
    merged_results.sort(key=lambda it: date_sort_tuple(it.get("date") or "", season_start_year))

    merged_upcoming: list[dict] = []
    seen_up_keys: set[tuple] = set()
    for item in all_scraped_upcoming:
        ymd = extract_ymd(item.get("date") or "", season_start_year)
        if ymd and not is_date_in_season(ymd, season_start_year):
            continue
        dedup_key = ymd if ymd else (item.get("sec"), item.get("home"), item.get("away"))
        if dedup_key in seen_res_keys or dedup_key in seen_up_keys:
            continue
        seen_up_keys.add(dedup_key)
        if ymd and ymd in sec_by_ymd:
            item["sec"] = sec_by_ymd[ymd]
        merged_upcoming.append(item)
    merged_upcoming.sort(key=lambda it: date_sort_tuple(it.get("date") or "", season_start_year))

    all_chronological = merged_results + merged_upcoming
    for idx, item in enumerate(all_chronological, start=1):
        if not item.get("sec"):
            item["sec"] = f"第{idx}節"

    return merged_results, merged_upcoming


def is_rental_player(a_tag, card_txt: str) -> bool:
    if "期限付き移籍" in card_txt:
        return True
    for el in a_tag.find_all_previous(["h2", "h3", "h4"]):
        h_txt = unicodedata.normalize("NFKC", el.get_text(" ", strip=True))
        if any(k in h_txt for k in ["期限付き移籍", "レンタル"]):
            return True
        if any(k in h_txt for k in ["GK", "DF", "MF", "FW", "トップチーム", "選手一覧"]):
            break
    parent_sec = a_tag.find_parent(["section", "div"])
    if parent_sec:
        sec_id_cls = f"{parent_sec.get('id', '')} {' '.join(parent_sec.get('class') or [])}".lower()
        if "rental" in sec_id_cls or "loan" in sec_id_cls:
            return True
    return False


def extract_origin_from_detail(detail_url: str) -> str:
    try:
        html = fetch_html(detail_url)
        if not is_valid_page_html(html):
            return ""
        soup = BeautifulSoup(html, "html.parser")
        full_txt = unicodedata.normalize("NFKC", soup.get_text("\n", strip=True))
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in full_txt.splitlines() if ln.strip()]

        for i, ln in enumerate(lines):
            if "出身" in ln:
                after = re.sub(r".*出身地?\s*[:：]?\s*", "", ln).strip()
                if not after and i + 1 < len(lines):
                    after = lines[i + 1].strip()
                m_pref = re.search(rf"({PREFECTURES})", after)
                if m_pref:
                    return m_pref.group(1)
                if after and len(after) <= 16 and not any(
                    w in after for w in ["生年月日", "身長", "体重", "経歴"]
                ):
                    return after
    except Exception:
        pass
    return ""


def fetch_nara_top_team_players(team_url: str, existing_players: list[dict] | None = None) -> list[dict]:
    existing_origin_by_name: dict[str, str] = {}
    if existing_players:
        for ep in existing_players:
            if isinstance(ep, dict) and ep.get("name") and ep.get("origin"):
                existing_origin_by_name[normalize_name(ep["name"])] = ep["origin"]

    html = fetch_html(team_url)
    soup = BeautifulSoup(html, "html.parser")

    players: list[dict] = []
    seen_urls: set[str] = set()
    seen_nums: set[int] = set()

    for a in soup.select("a[href*='/archives/player/']"):
        href = a.get("href") or ""
        abs_url = urljoin(team_url, href).split("#")[0].rstrip("/") + "/"
        if abs_url in seen_urls:
            continue

        card = a
        for parent in a.parents:
            if parent.name in ("li", "article", "div"):
                child_links = parent.select("a[href*='/archives/player/']")
                txt_len = len(unicodedata.normalize("NFKC", parent.get_text(" ", strip=True)))
                if len(child_links) == 1 and txt_len <= 140:
                    card = parent
                    break
                if len(child_links) > 1:
                    break

        card_txt = unicodedata.normalize("NFKC", card.get_text(" ", strip=True))
        if any(
            role in card_txt
            for role in ["監督", "コーチ", "トレーナー", "スタッフ", "マネージャー", "フィジオ"]
        ):
            continue

        if is_rental_player(a, card_txt):
            continue

        pos = detect_pos(card_txt)
        if not pos:
            prev_h = a.find_previous(["h2", "h3", "h4"])
            if prev_h:
                pos = detect_pos(prev_h.get_text(" ", strip=True))
        pos = pos or "MF"

        num_m = re.search(r"\b(\d{1,2})\b", card_txt)
        if not num_m:
            continue
        num = int(num_m.group(1))
        if not (1 <= num <= 99) or num in seen_nums:
            continue

        work = re.sub(rf"\b{num}\b", " ", card_txt)
        work = re.sub(r"\b(?:GK|DF|MF|FW)\b", " ", work, flags=re.IGNORECASE)
        work = re.sub(rf"\b(?:{PREFECTURES})\b", " ", work)
        work = re.sub(r"[A-Za-z.'\-]+", " ", work)
        work = re.sub(r"\s+", " ", work).strip()

        name_m = re.search(
            r"[一-龠々ヶー﨑髙濱邊邉ぁ-んァ-ヶ・]{2,14}(?:\s+[一-龠々ヶー﨑髙濱邊邉ぁ-んァ-ヶ・]{1,12})?",
            work,
        )
        if not name_m:
            continue
        name = re.sub(r"\s+", " ", name_m.group(0)).strip()
        if len(name) < 2 or name in {"奈良クラブ", "選手一覧", "プロフィール"}:
            continue

        seen_urls.add(abs_url)
        seen_nums.add(num)

        origin = existing_origin_by_name.get(normalize_name(name)) or extract_origin_from_detail(abs_url)

        players.append(
            {
                "num": num,
                "pos": pos,
                "name": name,
                "origin": origin,
                "apps": 0,
                "starts": 0,
                "subs": 0,
                "goals": 0,
            }
        )

    return sorted(players, key=lambda x: x["num"])


def match_player_in_line(line_text: str, players: list[dict]) -> dict | None:
    ln_norm = normalize_name(line_text)
    if not ln_norm:
        return None

    for p in players:
        key = normalize_name(p["name"])
        if key and key in ln_norm:
            return p

    for p in players:
        for alias in get_name_aliases(p["name"])[1:]:
            if len(alias) >= 4 and alias in ln_norm:
                return p

    return None


def _parse_stat_table_for_players(
    soup: BeautifulSoup, players: list[dict], is_football_lab: bool = False
) -> dict[str, tuple[int, int, int, int]]:
    stats_by_key: dict[str, tuple[int, int, int, int]] = {}

    for table in soup.select("table"):
        header_rows = table.select("thead tr") or table.select("tr")[:2]
        headers: list[str] = []
        for hr in header_rows:
            ths = [
                unicodedata.normalize("NFKC", c.get_text(" ", strip=True)).strip()
                for c in hr.find_all(["th", "td"])
            ]
            if any(("出場" in h or "先発" in h or "得点" in h or "選手" in h) for h in ths):
                headers = ths
                break

        idx_apps = idx_starts = idx_subs = idx_goals = None
        for i, h in enumerate(headers):
            if ("出場" in h or "試合" in h) and "時間" not in h and "途中" not in h and idx_apps is None:
                idx_apps = i
            elif ("先発" in h or "スタメン" in h) and idx_starts is None:
                idx_starts = i
            elif ("途中" in h or "交代" in h) and idx_subs is None:
                idx_subs = i
            elif ("得点" in h or "ゴール" in h) and "時間" not in h and idx_goals is None:
                idx_goals = i

        for tr in table.select("tbody tr") or table.select("tr"):
            cells = [
                unicodedata.normalize("NFKC", td.get_text(" ", strip=True)).strip()
                for td in tr.find_all(["td", "th"])
            ]
            if len(cells) < 3:
                continue

            matched_p = match_player_in_line(" ".join(cells), players)
            if not matched_p:
                continue

            key = normalize_name(matched_p["name"])
            apps = starts = subs = goals = 0

            if idx_apps is not None and idx_apps < len(cells):
                apps = to_int(cells[idx_apps], 0)
                if idx_starts is not None and idx_starts < len(cells):
                    starts = to_int(cells[idx_starts], 0)
                elif idx_subs is not None and idx_subs < len(cells):
                    subs = to_int(cells[idx_subs], 0)
                    starts = max(0, apps - subs)
                else:
                    starts = apps

                if idx_subs is not None and idx_subs < len(cells):
                    subs = to_int(cells[idx_subs], max(0, apps - starts))
                else:
                    subs = max(0, apps - starts)

                if idx_goals is not None and idx_goals < len(cells):
                    g_cand = to_int(cells[idx_goals], 0)
                    if 0 <= g_cand <= 35:
                        goals = g_cand
            else:
                nums: list[int] = []
                passed_name = False
                for c in cells:
                    if match_player_in_line(c, [matched_p]):
                        passed_name = True
                        continue
                    if passed_name and re.fullmatch(r"\d{1,4}", c):
                        val = int(c)
                        if val <= 3000:
                            nums.append(val)
                if len(nums) >= 2:
                    apps = nums[0]
                    starts = min(apps, nums[1]) if nums[1] <= 60 else apps
                    subs = max(0, apps - starts)
                    small_goals = [n for n in nums[2:] if 0 <= n <= 30]
                    if small_goals:
                        goals = small_goals[0] if is_football_lab else small_goals[-1]
                elif len(nums) == 1:
                    apps = nums[0]
                    starts = apps
                    subs = 0

            if starts > apps:
                starts = apps
            subs = max(0, apps - starts)
            stats_by_key[key] = (apps, starts, subs, goals)

    return stats_by_key


def fetch_jleague_player_table_stats(
    players: list[dict],
) -> dict[str, tuple[int, int, int, int]]:
    try:
        html = fetch_html(JLEAGUE_NARA_PLAYER_URL)
        if not is_valid_page_html(html):
            return {}
        soup = BeautifulSoup(html, "html.parser")
        return _parse_stat_table_for_players(soup, players, is_football_lab=False)
    except Exception:
        return {}


def fetch_football_lab_breakdown(
    players: list[dict],
) -> dict[str, tuple[int, int, int, int]]:
    for url in FOOTBALL_LAB_URLS:
        try:
            html = fetch_html(url)
            if not is_valid_page_html(html):
                continue
            soup = BeautifulSoup(html, "html.parser")
            parsed = _parse_stat_table_for_players(soup, players, is_football_lab=True)
            if len(parsed) >= 5:
                return parsed
        except Exception:
            continue
    return {}


def fetch_jleague_player_history_breakdown(
    players: list[dict], season_start_year: int
) -> dict[str, dict[str, int]]:
    history_stats: dict[str, dict[str, int]] = {}
    try:
        list_html = fetch_html(JLEAGUE_NARA_PLAYER_URL)
        if not is_valid_page_html(list_html):
            return history_stats
        list_soup = BeautifulSoup(list_html, "html.parser")

        player_url_by_key: dict[str, str] = {}
        for a in list_soup.select("a[href*='/player/']"):
            href = (a.get("href") or "").split("#")[0].split("?")[0]
            if not re.search(r"/player/\d+/?$", href):
                continue
            abs_u = urljoin(JLEAGUE_NARA_PLAYER_URL, href)
            row = a.find_parent(["tr", "li", "div"])
            row_txt = unicodedata.normalize(
                "NFKC", row.get_text(" ", strip=True) if row else a.get_text(" ", strip=True)
            )
            matched_p = match_player_in_line(row_txt + " " + a.get_text(" ", strip=True), players)
            if matched_p:
                k = normalize_name(matched_p["name"])
                if k not in player_url_by_key:
                    player_url_by_key[k] = abs_u

        for p in players:
            key = normalize_name(p["name"])
            p_url = player_url_by_key.get(key)
            if not p_url:
                continue
            try:
                p_html = fetch_html(p_url)
                if not is_valid_page_html(p_html):
                    continue
                p_soup = BeautifulSoup(p_html, "html.parser")

                starts = subs = goals = apps_seen = 0
                for tr in p_soup.select("table tr"):
                    cells = [
                        unicodedata.normalize("NFKC", c.get_text(" ", strip=True)).strip()
                        for c in tr.find_all(["td", "th"])
                    ]
                    if len(cells) < 7:
                        continue
                    row_str = " ".join(cells)
                    if "J3" not in unicodedata.normalize("NFKC", row_str):
                        continue

                    ymd = extract_ymd(cells[0], season_start_year)
                    if not ymd or not is_date_in_season(ymd, season_start_year):
                        continue

                    app_type = ""
                    for c in cells[1:8]:
                        if c in {"先発", "サブ", "途中"}:
                            app_type = c
                            break

                    if app_type:
                        apps_seen += 1
                        if app_type == "先発":
                            starts += 1
                        else:
                            subs += 1

                    for idx_c, c in enumerate(cells):
                        if c in {"先発", "サブ", "途中"} and idx_c + 1 < len(cells):
                            g_v = to_int(cells[idx_c + 1], 0)
                            if 0 <= g_v <= 20:
                                goals += g_v
                            break

                if apps_seen > 0:
                    history_stats[key] = {
                        "apps": apps_seen,
                        "starts": starts,
                        "subs": subs,
                        "goals": goals,
                    }
            except Exception:
                continue
    except Exception:
        pass
    return history_stats


def sanitize_goal_value(val: int) -> int:
    return val if 0 <= val <= 35 else 0


def merge_jleague_stats(
    players: list[dict],
    existing_players: list[dict] | None = None,
    completed_count: int = 0,
    season_changed: bool = False,
    season_start_year: int = 2026,
) -> list[dict]:
    existing_by_key: dict[str, dict] = {}
    if existing_players and not season_changed:
        for ep in existing_players:
            if isinstance(ep, dict) and ep.get("name"):
                existing_by_key[normalize_name(ep["name"])] = ep

    jl_table = fetch_jleague_player_table_stats(players)
    flab_table = fetch_football_lab_breakdown(players)
    hist_stats = fetch_jleague_player_history_breakdown(players, season_start_year)

    for p in players:
        key = normalize_name(p["name"])
        prev_ep = existing_by_key.get(key)
        jl_stat = jl_table.get(key)
        flab_stat = flab_table.get(key)
        h_stat = hist_stats.get(key)

        prev_goals = sanitize_goal_value(
            to_int(str(prev_ep.get("goals", 0)), 0) if prev_ep else 0
        )
        jl_goals = sanitize_goal_value(jl_stat[3]) if jl_stat else 0
        flab_goals = sanitize_goal_value(flab_stat[3]) if flab_stat else 0
        h_goals = sanitize_goal_value(h_stat["goals"]) if h_stat else 0

        if h_stat and h_stat["apps"] > 0:
            base_apps = jl_stat[0] if (jl_stat and jl_stat[0] >= h_stat["apps"]) else h_stat["apps"]
            subs = min(base_apps, h_stat["subs"])
            starts = min(base_apps, h_stat["starts"])
            if starts + subs != base_apps:
                if jl_stat and jl_stat[0] > h_stat["apps"]:
                    starts = max(0, base_apps - subs)
                else:
                    base_apps = starts + subs
            p["apps"] = base_apps
            p["starts"] = starts
            p["subs"] = subs
            p["goals"] = max(h_goals, jl_goals, flab_goals)
            continue

        if jl_stat:
            apps, starts, subs, _ = jl_stat
            if flab_stat and flab_stat[2] > 0:
                subs = min(apps, flab_stat[2])
                starts = max(0, apps - subs)
            p["apps"] = apps
            p["starts"] = min(apps, starts)
            p["subs"] = max(0, apps - p["starts"])
            p["goals"] = max(jl_goals, flab_goals)
            continue

        if flab_stat and flab_stat[0] > 0:
            apps, starts, subs, _ = flab_stat
            p["apps"] = apps
            p["starts"] = min(apps, starts)
            p["subs"] = max(0, apps - p["starts"])
            p["goals"] = max(flab_goals, jl_goals)
            continue

        if prev_ep:
            apps = to_int(str(prev_ep.get("apps", 0)), 0)
            starts = min(apps, to_int(str(prev_ep.get("starts", 0)), 0))
            subs = max(0, apps - starts)
            p["apps"] = apps
            p["starts"] = starts
            p["subs"] = subs
            p["goals"] = prev_goals

    return players


def fetch_latest_mom(players: list[dict], prev_match: dict | None) -> dict | None:
    for url in NARA_NEWS_CANDIDATE_URLS:
        try:
            html = fetch_html(url)
            if not is_valid_page_html(html):
                continue
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.select("a"):
                title = unicodedata.normalize("NFKC", a.get_text(" ", strip=True))
                if "MAN OF THE MATCH" not in title.upper() and "MOM" not in title.upper():
                    continue

                matched_player = match_player_in_line(title, players)
                sec_text = prev_match["sec"] if prev_match else "前節"
                match_label = (
                    f"{prev_match['home']} {prev_match['hs']}-{prev_match['as']} {prev_match['away']}"
                    if prev_match
                    else ""
                )

                if matched_player:
                    return {
                        "sec": sec_text,
                        "matchLabel": match_label,
                        "num": str(matched_player["num"]),
                        "name": matched_player["name"],
                        "pos": matched_player["pos"],
                        "reason": title,
                    }
        except Exception:
            continue
    return None


def fetch_team_news_topics(now_jst: datetime, limit: int = 1) -> list[dict]:
    """本日（JST同日）付の公式ニュースから主要1件のみ取得（過日は除外）"""
    items: list[dict] = []
    seen_titles: set[str] = set()
    today_ymd = (now_jst.year, now_jst.month, now_jst.day)

    for url in NARA_NEWS_CANDIDATE_URLS:
        try:
            html = fetch_html(url)
            if not is_valid_page_html(html):
                continue
            soup = BeautifulSoup(html, "html.parser")

            for a in soup.select("a[href*='/archives/'], a[href*='/news/']"):
                href = a.get("href") or ""
                if "/category/" in href or "/player/" in href:
                    continue
                abs_url = urljoin(url, href)

                parent_el = a.find_parent(["li", "article", "tr", "div"])
                scope_txt = unicodedata.normalize(
                    "NFKC",
                    parent_el.get_text(" ", strip=True)
                    if parent_el and len(parent_el.get_text(" ", strip=True)) <= 220
                    else a.get_text(" ", strip=True),
                ).strip()
                raw = unicodedata.normalize("NFKC", a.get_text(" ", strip=True)).strip()
                if not raw or len(raw) < 8:
                    continue

                m_date = re.search(r"(20\d{2})[./-](\d{1,2})[./-](\d{1,2})", scope_txt)
                if not m_date:
                    continue
                item_ymd = (int(m_date.group(1)), int(m_date.group(2)), int(m_date.group(3)))
                if item_ymd != today_ymd:
                    continue

                date_str = f"{item_ymd[0]}.{item_ymd[1]:02d}.{item_ymd[2]:02d}"
                title = re.sub(r"20\d{2}[./-]\d{1,2}[./-]\d{1,2}", "", raw)
                title = re.sub(
                    r"^(?:INFO|NEWS|TICKET|GOODS|EVENT|TEAM|RELEASE|MATCH|試合情報|リリース|グッズ|普及・育成|ホームタウン|その他|お知らせ)\s*",
                    "",
                    title,
                    flags=re.IGNORECASE,
                )
                title = re.sub(r"\s+", " ", title).strip()

                if len(title) < 6 or title in seen_titles:
                    continue
                seen_titles.add(title)
                items.append(
                    {
                        "badge": date_str,
                        "text": title,
                        "url": abs_url,
                    }
                )
                if len(items) >= limit:
                    return items
        except Exception:
            continue
    return items


def find_valid_sponavi_game(now_jst: datetime) -> tuple[str | None, str | None]:
    today_yyyymmdd = now_jst.strftime("%Y%m%d")
    today_slash = f"{now_jst.month}/{now_jst.day}"
    today_kanji = f"{now_jst.month}月{now_jst.day}日"

    for list_url in SPONAVI_JLEAGUE_URLS:
        try:
            html = fetch_html(list_url)
            if not is_valid_page_html(html):
                continue
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.select("a[href*='/game/']"):
                href = a.get("href") or ""
                m_gid = re.search(r"/game/(\d{8,12})", href)
                if not m_gid:
                    continue
                gid = m_gid.group(1)
                row = a.find_parent(["tr", "li", "div"])
                row_txt = unicodedata.normalize(
                    "NFKC", row.get_text(" ", strip=True) if row else a.get_text(" ", strip=True)
                )
                if "奈良" in row_txt and (
                    gid.startswith(today_yyyymmdd)
                    or today_slash in row_txt
                    or today_kanji in row_txt
                ):
                    cand_url = urljoin(list_url, href).split("?")[0]
                    cand_html = fetch_html(cand_url)
                    if is_valid_page_html(cand_html):
                        return cand_url, cand_html
        except Exception:
            continue
    return None, None


def find_valid_jleague_match(now_jst: datetime) -> tuple[str | None, str | None]:
    today_slash = f"{now_jst.month}/{now_jst.day}"
    today_kanji = f"{now_jst.month}月{now_jst.day}日"
    try:
        html = fetch_html(JLEAGUE_NARA_DAY_URL)
        if not is_valid_page_html(html):
            return None, None
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.select("a[href*='/match/']"):
            href = a.get("href") or ""
            row = a.find_parent(["tr", "li", "div", "section"])
            row_txt = unicodedata.normalize(
                "NFKC", row.get_text(" ", strip=True) if row else a.get_text(" ", strip=True)
            )
            if today_slash in row_txt or today_kanji in row_txt:
                cand_url = urljoin(JLEAGUE_NARA_DAY_URL, href).split("#")[0]
                cand_html = fetch_html(cand_url)
                if is_valid_page_html(cand_html):
                    return cand_url, cand_html
    except Exception:
        pass
    return None, None


def extract_live_score_from_soup(
    soup: BeautifulSoup, lines: list[str], home_name: str, away_name: str
) -> tuple[int | None, int | None]:
    score_elems = soup.select(
        "[class*='score'], [class*='Score'], [class*='point'], [class*='Point']"
    )
    nums_from_cls: list[int] = []
    for el in score_elems:
        t = unicodedata.normalize("NFKC", el.get_text(" ", strip=True)).strip()
        m_pair = re.fullmatch(r"(\d{1,2})\s*[-–−ー:：]\s*(\d{1,2})", t)
        if m_pair:
            return int(m_pair.group(1)), int(m_pair.group(2))
        if re.fullmatch(r"\d{1,2}", t):
            nums_from_cls.append(int(t))
    if len(nums_from_cls) == 2:
        return nums_from_cls[0], nums_from_cls[1]

    home_kw = re.sub(r"(FC|SC|AC|クラブ)$", "", home_name).strip()[:4]
    away_kw = re.sub(r"(FC|SC|AC|クラブ)$", "", away_name).strip()[:4]
    for ln in lines[:120]:
        m_inline = re.search(
            r"([^\s()（）]{2,16})\s+(\d{1,2})\s*[-–−ー]\s*(\d{1,2})\s+([^\s()（）]{2,16})",
            ln,
        )
        if m_inline:
            left_team, hs_s, as_s, right_team = (
                m_inline.group(1),
                m_inline.group(2),
                m_inline.group(3),
                m_inline.group(4),
            )
            if (home_kw and home_kw in left_team) or (away_kw and away_kw in right_team):
                return int(hs_s), int(as_s)

    for i, ln in enumerate(lines[:100]):
        if re.fullmatch(r"\d{1,2}", ln):
            if (
                i + 2 < len(lines)
                and lines[i + 1] in {"-", "ー", "–", "−", "対", ":"}
                and re.fullmatch(r"\d{1,2}", lines[i + 2])
            ):
                return int(ln), int(lines[i + 2])
            if (
                i >= 1
                and i + 2 < len(lines)
                and home_kw
                and home_kw in lines[i - 1]
                and away_kw
                and away_kw in lines[i + 1]
                and re.fullmatch(r"\d{1,2}", lines[i + 2])
            ):
                return int(ln), int(lines[i + 2])

    return None, None


def fetch_sponavi_live_and_topics(
    now_jst: datetime, next_match: dict | None
) -> tuple[dict | None, dict]:
    today_slash = f"{now_jst.month}/{now_jst.day}"
    today_kanji = f"{now_jst.month}月{now_jst.day}日"

    sec_label = next_match.get("sec", "") if isinstance(next_match, dict) else ""
    home_name = next_match.get("home", "奈良クラブ") if isinstance(next_match, dict) else "奈良クラブ"
    away_name = next_match.get("away", "") if isinstance(next_match, dict) else ""
    ko_time = ""
    venue_name = next_match.get("venue", "") if isinstance(next_match, dict) else ""

    if isinstance(next_match, dict):
        ko_time = format_ko_hm(next_match.get("date", ""))

    sponavi_url, sponavi_html = find_valid_sponavi_game(now_jst)
    jleague_url, jleague_html = find_valid_jleague_match(now_jst)

    is_match_day = bool(sponavi_url or jleague_url) or (
        isinstance(next_match, dict)
        and (
            today_slash in next_match.get("date", "")
            or today_kanji in next_match.get("date", "")
        )
    )

    if not is_match_day:
        news_items = fetch_team_news_topics(now_jst, limit=1)
        if news_items:
            return None, {
                "mode": "offday",
                "title": "TOPICS｜最新情報",
                "subtitle": "本日は試合予定がありません（本日公開の主要ニュース）",
                "items": news_items[:1],
            }
        return None, {
            "mode": "offday",
            "title": "TOPICS｜最新情報",
            "subtitle": "本日は試合予定がありません",
            "items": [
                {
                    "badge": "NO NEWS",
                    "text": "本日の最新情報はありません。",
                    "url": "https://naraclub.jp/news",
                }
            ],
        }

    valid_link_url = sponavi_url or jleague_url or JLEAGUE_NARA_DAY_URL
    source_html = sponavi_html or jleague_html

    status_text = "試合前"
    state = "pre"
    hs_val: int | None = None
    as_val: int | None = None
    preview_items: list[dict] = []
    event_items: list[dict] = []

    if source_html:
        soup = BeautifulSoup(source_html, "html.parser")
        full_text = unicodedata.normalize("NFKC", soup.get_text("\n", strip=True))
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in full_text.splitlines() if ln.strip()]

        for ln in lines[:120]:
            if re.fullmatch(
                r"(?:前半|後半)(?:AT)?\d{1,2}分|ハーフタイム|HT|試合終了|FT|試合前|キックオフ前",
                ln,
            ):
                status_text = ln
                break
            m_time = re.search(r"((?:前半|後半)(?:AT)?\d{1,2}分|ハーフタイム|試合終了)", ln)
            if m_time and len(ln) <= 22:
                status_text = m_time.group(1)
                break

        if "試合終了" in status_text or status_text == "FT":
            state = "finished"
        elif any(k in status_text for k in ["前半", "後半", "ハーフタイム", "HT"]):
            state = "live"
        else:
            state = "pre"

        extracted_hs, extracted_as = extract_live_score_from_soup(
            soup, lines, home_name, away_name
        )
        if extracted_hs is not None and extracted_as is not None:
            hs_val, as_val = extracted_hs, extracted_as
            if state == "pre":
                state = "live"
                if status_text == "試合前":
                    status_text = "試合中"

        if state == "pre" and ko_time:
            try:
                ko_h, ko_m = map(int, ko_time.split(":"))
                ko_dt = now_jst.replace(hour=ko_h, minute=ko_m, second=0, microsecond=0)
                if now_jst >= ko_dt:
                    state = "live"
                    status_text = "試合中"
                    if hs_val is None or as_val is None:
                        hs_val, as_val = 0, 0
            except ValueError:
                pass

        for i, ln in enumerate(lines):
            if ("見どころ" in ln or "プレビュー" in ln) and len(ln) <= 18:
                for nxt in lines[i + 1 : i + 6]:
                    if len(nxt) >= 24 and not any(
                        ng in nxt
                        for ng in ["ログイン", "プライバシー", "利用規約", "Yahoo!", "Copyright"]
                    ):
                        preview_items.append(
                            {
                                "badge": "見どころ",
                                "text": nxt,
                                "url": valid_link_url,
                            }
                        )
                        if len(preview_items) >= 2:
                            break
                break

        for i, ln in enumerate(lines):
            m_min = re.fullmatch(r"((?:前半|後半)(?:AT)?\d{1,2}分|ハーフタイム|試合終了|\d{1,3}'?)", ln)
            if m_min and i + 1 < len(lines):
                min_label = m_min.group(1)
                body = lines[i + 1]
                if any(
                    kw in body
                    for kw in [
                        "交代",
                        "IN",
                        "OUT",
                        "警告",
                        "イエロー",
                        "レッド",
                        "退場",
                        "ゴール",
                        "得点",
                    ]
                ):
                    badge = "速報"
                    if "交代" in body or "IN" in body:
                        badge = "選手交代"
                    elif any(w in body for w in ["警告", "イエロー", "レッド", "退場"]):
                        badge = "警告・カード"
                    elif "ゴール" in body or "得点" in body:
                        badge = "GOAL"
                    event_items.append(
                        {
                            "badge": f"{min_label} {badge}",
                            "text": body,
                            "url": valid_link_url,
                        }
                    )

    if sponavi_url:
        text_url = sponavi_url.rstrip("/") + "/text"
        try:
            t_html = fetch_html(text_url)
            if is_valid_page_html(t_html):
                t_soup = BeautifulSoup(t_html, "html.parser")
                t_lines = [
                    re.sub(r"\s+", " ", ln).strip()
                    for ln in unicodedata.normalize("NFKC", t_soup.get_text("\n", strip=True)).splitlines()
                    if ln.strip()
                ]
                if hs_val is None or as_val is None:
                    t_hs, t_as = extract_live_score_from_soup(
                        t_soup, t_lines, home_name, away_name
                    )
                    if t_hs is not None and t_as is not None:
                        hs_val, as_val = t_hs, t_as
                for i, ln in enumerate(t_lines):
                    m_min = re.fullmatch(r"((?:前半|後半)(?:AT)?\d{1,2}分|ハーフタイム|試合終了)", ln)
                    if m_min and i + 1 < len(t_lines):
                        if state == "pre":
                            status_text = m_min.group(1)
                            state = "finished" if "試合終了" in status_text else "live"
                            if hs_val is None or as_val is None:
                                hs_val, as_val = 0, 0
                        body = t_lines[i + 1]
                        if any(
                            kw in body
                            for kw in ["交代", "IN", "OUT", "警告", "イエロー", "レッド", "退場", "ゴール", "得点"]
                        ):
                            badge = (
                                "選手交代"
                                if ("交代" in body or "IN" in body)
                                else (
                                    "警告・カード"
                                    if any(w in body for w in ["警告", "イエロー", "レッド", "退場"])
                                    else "GOAL"
                                )
                            )
                            event_items.append(
                                {
                                    "badge": f"{m_min.group(1)} {badge}",
                                    "text": body,
                                    "url": text_url,
                                }
                            )
        except Exception:
            pass

    if state in ("live", "finished") and (hs_val is None or as_val is None):
        hs_val, as_val = 0, 0

    live_match = {
        "isMatchDay": True,
        "state": state,
        "statusText": status_text
        if status_text != "試合前" or not ko_time
        else f"試合前（{ko_time} KO）",
        "sec": sec_label,
        "date": f"{now_jst.month}月{now_jst.day}日 {ko_time}".strip(),
        "home": home_name,
        "away": away_name,
        "hs": hs_val,
        "as": as_val,
        "venue": venue_name,
        "url": valid_link_url,
    }

    if state in ("live", "finished") and event_items:
        topics = {
            "mode": "live",
            "title": "TOPICS｜試合速報（交代・警告・得点）",
            "subtitle": f"{sec_label} {home_name} vs {away_name} テキスト速報",
            "items": event_items[:8],
        }
    else:
        topics = {
            "mode": "preview",
            "title": "TOPICS｜本日の試合見どころ",
            "subtitle": f"{sec_label} {home_name} vs {away_name}（{ko_time or '本日開催'}）",
            "items": preview_items
            or [
                {
                    "badge": "MATCH DAY",
                    "text": f"本日は{sec_label} {home_name} vs {away_name}の試合開催日です。キックオフ後はここに選手交代・警告・得点の速報が表示されます。",
                    "url": valid_link_url,
                }
            ],
        }

    return live_match, topics


def fetch_highlight_youtube_id(prev_match: dict | None, existing_yt_id: str | None = None) -> str | None:
    opponent_kw = ""
    sec_kw = ""
    if prev_match:
        home = prev_match.get("home", "")
        away = prev_match.get("away", "")
        opponent = away if "奈良" in home else home
        opponent_kw = re.sub(r"(FC|SC|AC)$", "", opponent, flags=re.IGNORECASE).strip()
        sec_kw = prev_match.get("sec", "")

    search_query = f"ハイライト 奈良クラブ {opponent_kw} {sec_kw}".strip()
    try:
        search_url = f"https://www.youtube.com/results?search_query={quote(search_query)}"
        html = fetch_html(search_url)
        matches = re.findall(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"', html)
        seen_ids: list[str] = []
        for vid in matches:
            if vid not in seen_ids:
                seen_ids.append(vid)

        for vid in seen_ids[:15]:
            idx = html.find(f'"videoId":"{vid}"')
            if idx == -1:
                continue
            window = unicodedata.normalize("NFKC", html[max(0, idx - 300) : idx + 600])
            has_highlight = ("ハイライト" in window) or ("HIGHLIGHT" in window.upper())
            has_nara = ("奈良" in window) or ("NARA" in window.upper())
            has_opp = (not opponent_kw) or (opponent_kw.lower() in window.lower())
            if has_highlight and has_nara and has_opp:
                return vid
    except Exception:
        pass

    try:
        ch_html = fetch_html(NARA_YT_VIDEOS_URL)
        vids = re.findall(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"', ch_html)
        for vid in vids[:12]:
            idx = ch_html.find(f'"videoId":"{vid}"')
            if idx == -1:
                continue
            window = unicodedata.normalize("NFKC", ch_html[max(0, idx - 250) : idx + 500])
            if "ハイライト" in window or "HIGHLIGHT" in window.upper():
                return vid
    except Exception:
        pass

    return existing_yt_id


def main() -> None:
    jst = timezone(timedelta(hours=9))
    now_dt = datetime.now(jst)
    now_str = now_dt.strftime("%Y/%m/%d %H:%M JST")
    season_info = resolve_season_info(now_dt)

    data = {}
    if JSON_PATH.exists():
        try:
            data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}

    data.setdefault("meta", {})
    prev_season = data["meta"].get("season", "")
    season_changed = bool(prev_season and prev_season != season_info["label"])
    data["meta"]["season"] = season_info["label"]

    if season_changed:
        data["results"] = []
        data["upcoming"] = []
        data["prevMatch"] = None
        data["nextMatch"] = None
        data["nextRoundSec"] = ""
        data["nextRoundFixtures"] = []
        data["aiPredictions"] = {}
        data["aiPredictionsMeta"] = {}
        data["manOfTheMatch"] = None
        data["players"] = []
        data["meta"]["roundLabel"] = f"{season_info['label']} 開幕前"

    existing_players = [] if season_changed else (
        data.get("players") if isinstance(data.get("players"), list) else []
    )
    existing_yt_id = (
        None
        if season_changed
        else (
            data.get("highlight", {}).get("youtubeId")
            if isinstance(data.get("highlight"), dict)
            else None
        )
    )
    status_notes = []

    try:
        fetched_standings = fetch_j3_standings()
        if len(fetched_standings) >= 10:
            data["standings"] = fetched_standings
            status_notes.append(f"順位表({len(fetched_standings)}クラブ)")
    except Exception:
        status_notes.append("順位表エラー")

    completed_count = 0
    try:
        schedule_url = discover_season_page_url(
            NARA_SCHEDULE_INDEX_URL, season_info["slug"], "シーズン"
        )
        results, upcoming = fetch_j3_matches(
            schedule_url, season_info["start_year"], season_info["label"]
        )
        if results or upcoming:
            completed_count = len(results)
            if results:
                results_desc = list(reversed(results))
                data["results"] = results_desc
                data["prevMatch"] = results_desc[0]
                data["meta"]["roundLabel"] = f"J3 {results_desc[0]['sec']}終了時点"

            if upcoming:
                data["upcoming"] = upcoming
                data["nextMatch"] = upcoming[0]
            elif results:
                data["upcoming"] = []
                data["nextMatch"] = None
            status_notes.append(f"J3(完了{len(results)}・予定{len(upcoming)})")
    except Exception:
        status_notes.append("J3日程エラー")

    try:
        round_sec, round_fixtures = fetch_round_fixtures_all_j3(
            data.get("nextMatch"),
            season_info["start_year"],
            data.get("standings"),
        )
        if round_fixtures:
            data["nextRoundSec"] = round_sec
            data["nextRoundFixtures"] = round_fixtures
            status_notes.append(f"次節カード({len(round_fixtures)}試合)")
    except Exception:
        if not data.get("nextRoundFixtures"):
            data["nextRoundSec"] = (data.get("nextMatch") or {}).get("sec", "第22節")
            data["nextRoundFixtures"] = [dict(item) for item in DEFAULT_NEXT_ROUND_FIXTURES]

    try:
        team_url = discover_season_page_url(
            NARA_TEAM_INDEX_URL, season_info["slug"], "トップチーム"
        )
        players = fetch_nara_top_team_players(team_url, existing_players)
        if len(players) >= 10:
            players = merge_jleague_stats(
                players,
                existing_players,
                completed_count,
                season_changed,
                season_info["start_year"],
            )
            data["players"] = players
            status_notes.append(f"選手({len(players)}名)")
        else:
            status_notes.append(f"選手要確認({len(players)}名)")
    except Exception:
        status_notes.append("選手取得エラー")

    try:
        ai_preds, ai_meta = fetch_external_ai_predictions(
            data.get("nextRoundFixtures") or DEFAULT_NEXT_ROUND_FIXTURES,
            data.get("standings"),
            data.get("players"),
            data.get("nextRoundSec") or "",
            now_str,
        )
        if ai_preds:
            data["aiPredictions"] = ai_preds
            data["aiPredictionsMeta"] = ai_meta
            status_notes.append(f"AI予想({ai_meta.get('sourceLabel', '完了')})")
    except Exception:
        pass

    if (
        isinstance(data.get("manOfTheMatch"), dict)
        and data["manOfTheMatch"].get("name") == "選手名"
    ):
        data["manOfTheMatch"] = None

    try:
        mom = fetch_latest_mom(data.get("players", []), data.get("prevMatch"))
        if mom:
            data["manOfTheMatch"] = mom
            status_notes.append("MOM更新")
    except Exception:
        pass

    try:
        prev_m = data.get("prevMatch")
        yt_id = fetch_highlight_youtube_id(prev_m, existing_yt_id)
        if yt_id:
            if isinstance(prev_m, dict):
                prev_m["highlightYoutubeId"] = yt_id
            data.setdefault("highlight", {})
            data["highlight"]["youtubeId"] = yt_id
            status_notes.append("ハイライト反映")
    except Exception:
        pass

    try:
        live_match, topics = fetch_sponavi_live_and_topics(now_dt, data.get("nextMatch"))
        data["liveMatch"] = live_match
        data["topics"] = topics
        if live_match:
            status_notes.append(f"速報({live_match['statusText']})")
        else:
            status_notes.append("TOPICS更新")
    except Exception:
        pass

    joined_notes = " / ".join(status_notes) if status_notes else "前回データ維持"
    data["meta"]["source"] = f"自動更新: {joined_notes}（{now_str}）"

    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
