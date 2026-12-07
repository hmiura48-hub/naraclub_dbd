import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

# 汎用ベースURL（シーズン番号をハードコードしない）
STANDINGS_URL = "https://www.jleague.jp/j3/standings/"
JLEAGUE_NARA_DAY_URL = "https://www.jleague.jp/club/nara/day/"
JLEAGUE_NARA_PLAYER_URL = "https://www.jleague.jp/club/nara/player/"

NARA_SCHEDULE_INDEX_URL = "https://naraclub.jp/schedule-results/"
NARA_TEAM_INDEX_URL = "https://naraclub.jp/team/"
NARA_NEWS_URL = "https://naraclub.jp/archives/category/info"
NARA_YT_VIDEOS_URL = "https://www.youtube.com/@naraclubtv/videos"

FOOTBALL_LAB_URLS = [
    "https://www.football-lab.jp/nara/stats/",
    "https://www.football-lab.jp/nara/",
]
SPONAVI_JLEAGUE_URLS = [
    "https://sports.yahoo.co.jp/soccer/jleague/j3/schedule/",
    "https://sports.yahoo.co.jp/soccer/jleague/",
]

# 既存フロントエンド（index.html）互換の出力パス
JSON_PATH = Path("data/nara_2026_27_live.json")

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
    """現在日時（JST）から秋春制シーズン表記とURLスラッグ候補を自動生成"""
    start_year = now_jst.year if now_jst.month >= 7 else now_jst.year - 1
    end_year_short = (start_year + 1) % 100
    label = f"{start_year}/{end_year_short:02d}"
    slug = f"{start_year}-{end_year_short:02d}"
    return {
        "start_year": start_year,
        "end_year": start_year + 1,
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
    """全角/半角カタカナ・漢字異体字・記号・空白を統一"""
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
    """フルネームとJリーグ短縮登録名（例: オラスンカンミ アブドゥルワヒード ダヨ -> オラスンカンミ）の候補を生成"""
    norm_full = normalize_name(full_name)
    aliases = [norm_full] if norm_full else []
    raw_norm = unicodedata.normalize("NFKC", full_name or "").strip()
    tokens = [t for t in re.split(r"[・･\s　]+", raw_norm) if t]
    if len(tokens) >= 2:
        first_norm = normalize_name(tokens[0])
        # カタカナ登録名（オラスンカンミ等）や3文字以上の姓・通称をエイリアスに追加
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
    """任意の西暦（YYYY/MM/DD, YY/MM/DD, YYYY年M月D日, M/D, M月D日）から(年, 月, 日)を抽出"""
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
    """親ページから該当シーズン（または最新年度）のURLを自動探索する"""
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
    except Exception as exc:
        print(f"Season URL discovery error ({index_url}):", exc)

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
    """HTML内のテーブル・リスト行からJ3の完了試合と予定試合を抽出"""
    res_list: list[dict] = []
    up_list: list[dict] = []

    for row_el in soup.select("tr, li"):
        # ネストした親要素の重複処理を避けるためテキスト長を制限
        txt = unicodedata.normalize("NFKC", re.sub(r"\s+", " ", row_el.get_text(" ", strip=True))).strip()
        if not txt or len(txt) > 220 or "奈良" not in txt:
            continue
        if any(cup in txt for cup in ["ルヴァン", "天皇杯", "予選", "プレーオフ"]):
            continue
        if any(tok in txt for tok in ["入場可能数", "チケット", "発売中", "先行抽選"]):
            continue

        ymd = extract_ymd(txt, season_start_year)
        if not ymd:
            continue

        m_sec = re.search(r"第(\d{1,2})節", txt)
        sec_str = f"第{m_sec.group(1)}節" if m_sec else ""

        txt_clean = re.sub(r"(?:20)?\d{2}[/.-]\d{1,2}[/.-]\d{1,2}", " ", txt)
        txt_clean = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", txt_clean)
        txt_clean = re.sub(r"第\d{1,2}節", " ", txt_clean)

        m_wd = re.search(r"\(([月火水木金土日])\)", txt)
        wd_str = f"({m_wd.group(1)})" if m_wd else ""
        ko_hm = format_ko_hm(txt)
        ko_str = f" {ko_hm}" if ko_hm else ""
        date_formatted = f"{ymd[1]}月{ymd[2]}日{wd_str}{ko_str}"

        m_venue = re.search(
            r"(ロートフィールド奈良|ロートF|沖縄県総合運動公園陸上競技場|沖縄県陸|タピック県総ひやごん|レクザム|正田醤油|とうスタ|サンアル|えがおS|白波スタ|Axis|ヒマスタ|ゴースタ|みらスタ|ミクスタ|ギオンス|カンセキ|ニンスタ|鞄工房|維新|味スタ|ニッパツ|等々力|パナスタ|ヨドコウ|サンガS|ノエスタ|エディオン|長野U|花園|GIKENスタジアム)",
            txt,
        )
        venue_str = m_venue.group(1) if m_venue else ""

        m_score = re.search(
            r"([^\s/・|｜()（）]{2,18})\s+(\d{1,2})\s*[-–−ー]\s*(\d{1,2})\s+([^\s/・|｜()（）]{2,18})",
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
            r"([^\s/・|｜()（）]{2,18})\s*(?:vs\.?|VS\.?|ー|－)\s*([^\s/・|｜()（）]{2,18})",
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
    """Jリーグ公式日程ページ（年・月別ページ含む）からシーズン全日程を取得"""
    jl_results: list[dict] = []
    jl_upcoming: list[dict] = []

    try:
        html = fetch_html(JLEAGUE_NARA_DAY_URL)
        if not is_valid_page_html(html):
            return [], []
        soup = BeautifulSoup(html, "html.parser")
        r0, u0 = parse_matches_from_html_soup(soup, season_start_year)
        jl_results.extend(r0)
        jl_upcoming.extend(u0)

        # 後半戦（翌年1月〜6月など）の月別URLがあれば追加巡回
        extra_urls: list[str] = []
        seen_u: set[str] = {JLEAGUE_NARA_DAY_URL}
        for a in soup.select("a[href*='/club/nara/day/']"):
            href = (a.get("href") or "").split("#")[0]
            if not href:
                continue
            abs_u = urljoin(JLEAGUE_NARA_DAY_URL, href)
            if abs_u not in seen_u and re.search(r"/20\d{2}", abs_u):
                seen_u.add(abs_u)
                extra_urls.append(abs_u)

        for e_url in extra_urls[:14]:
            try:
                e_html = fetch_html(e_url)
                if is_valid_page_html(e_html):
                    e_soup = BeautifulSoup(e_html, "html.parser")
                    re_i, ue_i = parse_matches_from_html_soup(e_soup, season_start_year)
                    jl_results.extend(re_i)
                    jl_upcoming.extend(ue_i)
            except Exception:
                continue
    except Exception as exc:
        print("J.League day matches fetch error:", exc)

    return jl_results, jl_upcoming


def fetch_sponavi_all_nara_matches(season_start_year: int) -> tuple[list[dict], list[dict]]:
    """SportsnaviのJ3日程ページからも全節の日程を補完取得"""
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


def fetch_j3_matches(schedule_url: str, season_start_year: int) -> tuple[list[dict], list[dict]]:
    """クラブ公式サイト・Jリーグ公式日程・Sportsnaviを統合し、全38節の試合と正確な節番号を取得"""
    club_results: list[dict] = []
    club_upcoming: list[dict] = []
    j3_row_counter = 0

    try:
        html = fetch_html(schedule_url)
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
    except Exception as exc:
        print("Club schedule fetch error:", exc)

    jl_results, jl_upcoming = fetch_jleague_day_matches(season_start_year)
    sp_results, sp_upcoming = fetch_sponavi_all_nara_matches(season_start_year)

    # 節番号マップ（Jリーグ公式・クラブ公式に明記された第◯節を日付ごとに保持）
    sec_by_ymd: dict[tuple[int, int, int], str] = {}
    for item in jl_results + jl_upcoming + club_results + club_upcoming + sp_results + sp_upcoming:
        ymd = extract_ymd(item.get("date") or "", season_start_year)
        if ymd and item.get("sec") and ymd not in sec_by_ymd:
            sec_by_ymd[ymd] = item["sec"]

    merged_results: list[dict] = []
    seen_res_keys: set[tuple] = set()
    for item in club_results + jl_results + sp_results:
        ymd = extract_ymd(item.get("date") or "", season_start_year)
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
    for item in club_upcoming + jl_upcoming + sp_upcoming:
        ymd = extract_ymd(item.get("date") or "", season_start_year)
        dedup_key = ymd if ymd else (item.get("sec"), item.get("home"), item.get("away"))
        if dedup_key in seen_res_keys or dedup_key in seen_up_keys:
            continue
        seen_up_keys.add(dedup_key)
        if ymd and ymd in sec_by_ymd:
            item["sec"] = sec_by_ymd[ymd]
        merged_upcoming.append(item)
    merged_upcoming.sort(key=lambda it: date_sort_tuple(it.get("date") or "", season_start_year))

    # 全試合通しの昇順で節番号を補完（未設定のもののみ連番付与）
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
    except Exception as exc:
        print(f"Origin fetch error ({detail_url}):", exc)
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
    """フルネーム・短縮登録名（オラスンカンミ等）・スペース違いを考慮して選手を照合"""
    ln_norm = normalize_name(line_text)
    if not ln_norm:
        return None

    # 1. フルネーム完全包含（最優先）
    for p in players:
        key = normalize_name(p["name"])
        if key and key in ln_norm:
            return p

    # 2. 短縮登録名（例: オラスンカンミ アブドゥルワヒード ダヨ -> オラスンカンミ）での照合
    for p in players:
        for alias in get_name_aliases(p["name"])[1:]:
            if len(alias) >= 4 and alias in ln_norm:
                return p

    return None


def fetch_jleague_player_table_stats(
    players: list[dict],
) -> dict[str, tuple[int, int, int, int]]:
    """
    Jリーグ公式 選手出場記録ページ（jleague.jp/club/nara/player/）のテーブルヘッダーを解析し、
    各選手の (出場, 先発, 途中出場, 得点) を直接取得する
    """
    stats_by_key: dict[str, tuple[int, int, int, int]] = {}
    try:
        html = fetch_html(JLEAGUE_NARA_PLAYER_URL)
        soup = BeautifulSoup(html, "html.parser")

        for table in soup.select("table"):
            header_rows = table.select("thead tr") or table.select("tr")[:2]
            headers: list[str] = []
            for hr in header_rows:
                ths = [
                    unicodedata.normalize("NFKC", c.get_text(" ", strip=True)).strip()
                    for c in hr.find_all(["th", "td"])
                ]
                if any("出場" in h or "選手" in h for h in ths):
                    headers = ths
                    break

            idx_apps = idx_starts = idx_subs = idx_goals = None
            for i, h in enumerate(headers):
                if ("出場" in h or "試合" in h) and idx_apps is None:
                    idx_apps = i
                elif ("先発" in h or "スタメン" in h) and idx_starts is None:
                    idx_starts = i
                elif ("途中" in h or "交代" in h) and idx_subs is None:
                    idx_subs = i
                elif ("得点" in h or "ゴール" in h) and idx_goals is None:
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
                        starts = to_int(cells[idx_starts], apps)
                    else:
                        starts = apps
                    if idx_subs is not None and idx_subs < len(cells):
                        subs = to_int(cells[idx_subs], max(0, apps - starts))
                    else:
                        subs = max(0, apps - starts)
                    if idx_goals is not None and idx_goals < len(cells):
                        goals = to_int(cells[idx_goals], 0)
                else:
                    # ヘッダー列名が特殊だった場合のフォールバック（選手名セル以降の数値列から抽出）
                    nums: list[int] = []
                    passed_name = False
                    for c in cells:
                        if match_player_in_line(c, [matched_p]):
                            passed_name = True
                            continue
                        if passed_name and re.fullmatch(r"\d{1,3}", c):
                            val = int(c)
                            if val <= 60:
                                nums.append(val)
                    if len(nums) >= 3:
                        # Jリーグ公式の標準列順: 出場試合, 先発試合, 出場時間(または得点)
                        apps, starts, goals = nums[0], min(nums[0], nums[1]), nums[-1]
                        subs = max(0, apps - starts)
                    elif len(nums) == 2:
                        apps, goals = nums[0], nums[1]
                        starts, subs = apps, 0
                    elif len(nums) == 1:
                        apps = nums[0]
                        starts, subs, goals = apps, 0, 0
                    else:
                        continue

                if starts > apps:
                    starts = apps
                subs = max(0, apps - starts)
                stats_by_key[key] = (apps, starts, subs, goals)
    except Exception as exc:
        print("J.League player table stats error:", exc)

    return stats_by_key


def fetch_football_lab_breakdown(players: list[dict]) -> dict[str, tuple[int, int, int]]:
    """Football LABから各選手の（出場, 先発, 途中出場）を取得"""
    breakdown: dict[str, tuple[int, int, int]] = {}
    for url in FOOTBALL_LAB_URLS:
        try:
            html = fetch_html(url)
            soup = BeautifulSoup(html, "html.parser")
            for table in soup.select("table"):
                headers = [
                    unicodedata.normalize("NFKC", th.get_text(" ", strip=True)).strip()
                    for th in table.find_all("th")
                ]
                idx_apps = idx_starts = idx_subs = None
                for i, h in enumerate(headers):
                    if ("出場" in h or "試合" in h) and idx_apps is None:
                        idx_apps = i
                    elif ("先発" in h or "スタメン" in h) and idx_starts is None:
                        idx_starts = i
                    elif ("途中" in h or "交代" in h) and idx_subs is None:
                        idx_subs = i

                for tr in table.find_all("tr"):
                    cells = [
                        unicodedata.normalize("NFKC", td.get_text(" ", strip=True)).strip()
                        for td in tr.find_all(["td", "th"])
                    ]
                    if len(cells) < 3:
                        continue
                    matched = match_player_in_line(" ".join(cells), players)
                    if not matched:
                        continue

                    if (
                        idx_apps is not None
                        and idx_starts is not None
                        and max(idx_apps, idx_starts) < len(cells)
                    ):
                        apps = to_int(cells[idx_apps])
                        starts = to_int(cells[idx_starts])
                        subs = (
                            to_int(cells[idx_subs])
                            if idx_subs is not None and idx_subs < len(cells)
                            else max(0, apps - starts)
                        )
                        if starts > apps:
                            starts = apps
                        subs = max(0, apps - starts)
                        breakdown[normalize_name(matched["name"])] = (apps, starts, subs)

            if len(breakdown) >= 5:
                return breakdown
        except Exception as exc:
            print(f"Football LAB fetch error ({url}):", exc)
    return breakdown


def fetch_jleague_official_match_tallies(
    players: list[dict], completed_count: int
) -> tuple[dict[str, dict[str, int]], int]:
    """Jリーグ公式の各試合ページから先発・途中出場・得点を厳密集計"""
    tallies: dict[str, dict[str, int]] = {
        normalize_name(p["name"]): {"apps": 0, "starts": 0, "subs": 0, "goals": 0}
        for p in players
    }
    parsed_matches = 0
    try:
        day_html = fetch_html(JLEAGUE_NARA_DAY_URL)
        soup = BeautifulSoup(day_html, "html.parser")
        match_urls: list[str] = []
        seen_urls: set[str] = set()

        for a in soup.select("a[href*='/match/j3/']"):
            href = (a.get("href") or "").split("#")[0].split("?")[0]
            if not href:
                continue
            m_base = re.search(r"(/match/j3/\d{4}/\d+/)", href)
            if not m_base:
                continue
            base_url = urljoin(JLEAGUE_NARA_DAY_URL, m_base.group(1))
            if base_url in seen_urls:
                continue

            row = a.find_parent(["tr", "li", "div", "section"])
            row_txt = unicodedata.normalize(
                "NFKC", row.get_text(" ", strip=True) if row else a.get_text(" ", strip=True)
            )
            if re.search(r"(?<!\d)\d{1,2}\s*[-–−ー]\s*\d{1,2}(?!\d)", row_txt):
                seen_urls.add(base_url)
                match_urls.append(base_url)

        for m_url in match_urls[: max(completed_count + 2, 40)]:
            m_html = fetch_html(m_url)
            if not is_valid_page_html(m_html):
                continue
            m_soup = BeautifulSoup(m_html, "html.parser")
            m_text = unicodedata.normalize("NFKC", m_soup.get_text("\n", strip=True))
            m_lines = [re.sub(r"\s+", " ", ln).strip() for ln in m_text.splitlines() if ln.strip()]

            if not any(k in m_text for k in ["試合終了", "FT", "公式記録"]):
                continue

            parsed_matches += 1
            seen_starter_this_match: set[str] = set()
            seen_sub_in_this_match: set[str] = set()
            section_mode = ""  # "starting" | "bench" | "goal" | ""

            for ln in m_lines:
                if len(ln) <= 24:
                    if any(h in ln for h in ["先発メンバー", "スターティングメンバー", "スタメン"]):
                        section_mode = "starting"
                        continue
                    if any(h in ln for h in ["控えメンバー", "サブメンバー", "リザーブ"]):
                        section_mode = "bench"
                        continue
                    if any(h in ln for h in ["得点者", "得点経過"]):
                        section_mode = "goal"
                        continue
                    if any(
                        h in ln
                        for h in ["監督", "警告", "退場", "シュート数", "チームスタッツ", "テキスト速報"]
                    ):
                        section_mode = ""
                        continue

                matched_p = match_player_in_line(ln, players)
                if not matched_p:
                    continue
                key = normalize_name(matched_p["name"])

                if section_mode == "starting":
                    if key not in seen_starter_this_match:
                        seen_starter_this_match.add(key)
                        tallies[key]["starts"] += 1
                        tallies[key]["apps"] += 1
                elif section_mode == "bench":
                    if key not in seen_starter_this_match and key not in seen_sub_in_this_match:
                        if re.search(r"(\d{1,3}分|\d{1,3}'|IN|交代|→|▲|↑)", ln):
                            seen_sub_in_this_match.add(key)
                            tallies[key]["subs"] += 1
                            tallies[key]["apps"] += 1
                elif section_mode == "goal":
                    if re.search(r"(\d{1,3}分|\d{1,3}')", ln) and "OG" not in ln.upper():
                        tallies[key]["goals"] += 1
                else:
                    if key not in seen_starter_this_match and key not in seen_sub_in_this_match:
                        if "→" in ln or "交代" in ln or re.search(r"\bIN\b", ln):
                            sub_part = ln.split("→", 1)[1] if "→" in ln else ln
                            sub_p = match_player_in_line(sub_part, players)
                            if sub_p:
                                s_key = normalize_name(sub_p["name"])
                                if (
                                    s_key not in seen_starter_this_match
                                    and s_key not in seen_sub_in_this_match
                                ):
                                    seen_sub_in_this_match.add(s_key)
                                    tallies[s_key]["subs"] += 1
                                    tallies[s_key]["apps"] += 1

            # テキスト速報（/live-commentary/）からも交代出場を補完
            comm_url = m_url.rstrip("/") + "/live-commentary/"
            try:
                c_html = fetch_html(comm_url)
                if is_valid_page_html(c_html):
                    c_soup = BeautifulSoup(c_html, "html.parser")
                    c_text = unicodedata.normalize("NFKC", c_soup.get_text("\n", strip=True))
                    for c_ln in c_text.splitlines():
                        c_ln_clean = re.sub(r"\s+", " ", c_ln).strip()
                        if not c_ln_clean:
                            continue
                        if "→" in c_ln_clean or "交代" in c_ln_clean or "IN" in c_ln_clean:
                            sub_part = c_ln_clean.split("→", 1)[1] if "→" in c_ln_clean else c_ln_clean
                            sub_p = match_player_in_line(sub_part, players)
                            if sub_p:
                                s_key = normalize_name(sub_p["name"])
                                if (
                                    s_key not in seen_starter_this_match
                                    and s_key not in seen_sub_in_this_match
                                ):
                                    seen_sub_in_this_match.add(s_key)
                                    tallies[s_key]["subs"] += 1
                                    tallies[s_key]["apps"] += 1
            except Exception:
                pass

    except Exception as exc:
        print("J.League match tallies error:", exc)

    return tallies, parsed_matches


def merge_jleague_stats(
    players: list[dict],
    existing_players: list[dict] | None = None,
    completed_count: int = 0,
    season_changed: bool = False,
) -> list[dict]:
    existing_by_key: dict[str, dict] = {}
    if existing_players and not season_changed:
        for ep in existing_players:
            if isinstance(ep, dict) and ep.get("name"):
                existing_by_key[normalize_name(ep["name"])] = ep

    jl_table = fetch_jleague_player_table_stats(players)
    flab_breakdown = fetch_football_lab_breakdown(players)
    match_tallies, parsed_matches = fetch_jleague_official_match_tallies(players, completed_count)

    max_jl_apps = max((v[0] for v in jl_table.values()), default=0)
    max_flab_apps = max((v[0] for v in flab_breakdown.values()), default=0)
    max_tally_apps = max((v["apps"] for v in match_tallies.values()), default=0)

    for p in players:
        key = normalize_name(p["name"])
        prev_ep = existing_by_key.get(key)
        jl_stat = jl_table.get(key)
        flab_stat = flab_breakdown.get(key)
        t_stat = match_tallies.get(key)

        # 1. 各試合公式記録の直接集計が全試合分取れている場合は最優先
        if parsed_matches >= completed_count and max_tally_apps >= max(max_jl_apps, max_flab_apps) and t_stat:
            p["apps"] = t_stat["apps"]
            p["starts"] = t_stat["starts"]
            p["subs"] = t_stat["subs"]
            p["goals"] = max(t_stat["goals"], jl_stat[3] if jl_stat else 0)
            continue

        # 2. Jリーグ公式選手テーブル（出場・先発・得点）を優先反映
        if jl_stat and max_jl_apps >= max_flab_apps:
            apps, starts, subs, jl_g = jl_stat
            # テキスト速報側で直近節の交代出場が追加確認された場合は補完
            if t_stat and t_stat["subs"] > subs and apps == starts and apps < completed_count:
                apps += 1
                subs += 1
            p["apps"] = apps
            p["starts"] = starts
            p["subs"] = subs
            p["goals"] = max(jl_g, t_stat["goals"] if t_stat else 0)
            continue

        # 3. Football LAB の出場・先発・途中出場内訳を反映
        if flab_stat:
            apps, starts, subs = flab_stat
            p["apps"] = apps
            p["starts"] = starts
            p["subs"] = subs
            p["goals"] = max(
                jl_stat[3] if jl_stat else 0,
                t_stat["goals"] if t_stat else 0,
                to_int(str(prev_ep.get("goals", 0)), 0) if prev_ep else 0,
            )
            continue

        # 4. 試合集計側の個別選手データ（例: 第21節途中出場のオラスンカンミ選手など）
        if t_stat and t_stat["apps"] > 0:
            p["apps"] = t_stat["apps"]
            p["starts"] = t_stat["starts"]
            p["subs"] = t_stat["subs"]
            p["goals"] = t_stat["goals"]
            continue

        # 5. 前回保存データの維持
        if prev_ep:
            p["apps"] = to_int(str(prev_ep.get("apps", 0)), 0)
            p["starts"] = to_int(str(prev_ep.get("starts", 0)), 0)
            p["subs"] = to_int(str(prev_ep.get("subs", 0)), 0)
            p["goals"] = to_int(str(prev_ep.get("goals", 0)), 0)

    return players


def fetch_latest_mom(players: list[dict], prev_match: dict | None) -> dict | None:
    try:
        html = fetch_html(NARA_NEWS_URL)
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
    except Exception as exc:
        print("MOM fetch error:", exc)
    return None


def fetch_team_news_topics(limit: int = 5) -> list[dict]:
    items: list[dict] = []
    seen_titles: set[str] = set()
    try:
        html = fetch_html(NARA_NEWS_URL)
        soup = BeautifulSoup(html, "html.parser")

        for a in soup.select("a[href*='/archives/']"):
            href = a.get("href") or ""
            if "/category/" in href or "/player/" in href:
                continue
            abs_url = urljoin(NARA_NEWS_URL, href)
            raw = unicodedata.normalize("NFKC", a.get_text(" ", strip=True)).strip()
            if not raw or len(raw) < 8:
                continue

            m_date = re.search(r"(20\d{2}[./-]\d{1,2}[./-]\d{1,2})", raw)
            date_str = m_date.group(1) if m_date else ""
            title = re.sub(r"20\d{2}[./-]\d{1,2}[./-]\d{1,2}", "", raw)
            title = re.sub(
                r"^(?:INFO|NEWS|TICKET|GOODS|EVENT|TEAM|お知らせ)\s*",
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
                    "badge": date_str or "TEAM NEWS",
                    "text": title,
                    "url": abs_url,
                }
            )
            if len(items) >= limit:
                break
    except Exception as exc:
        print("Team news topics error:", exc)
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
        except Exception as exc:
            print(f"Sponavi search error ({list_url}):", exc)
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
    except Exception as exc:
        print("J.League match page search error:", exc)
    return None, None


def extract_live_score_from_soup(
    soup: BeautifulSoup, lines: list[str], home_name: str, away_name: str
) -> tuple[int | None, int | None]:
    """スポナビ・Jリーグ公式の速報HTMLからホーム/アウェイの現在スコアを多角的に抽出"""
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
        news_items = fetch_team_news_topics(limit=5)
        return None, {
            "mode": "offday",
            "title": "TOPICS｜チーム最新情報",
            "subtitle": "本日は試合予定がありません（奈良クラブ公式ニュース）",
            "items": news_items,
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
        except Exception as exc:
            print("Sponavi text page error:", exc)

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
    except Exception as exc:
        print("YouTube search highlight error:", exc)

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
    except Exception as exc:
        print("NARA CLUB TV highlight error:", exc)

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

    existing_players = [] if season_changed else (
        data.get("players") if isinstance(data.get("players"), list) else []
    )
    existing_yt_id = (
        data.get("highlight", {}).get("youtubeId")
        if isinstance(data.get("highlight"), dict)
        else None
    )
    status_notes = []

    try:
        fetched_standings = fetch_j3_standings()
        if len(fetched_standings) >= 10:
            data["standings"] = fetched_standings
            status_notes.append(f"順位表({len(fetched_standings)}クラブ)")
    except Exception as exc:
        status_notes.append("順位表エラー")
        print("Standings fetch error:", exc)

    completed_count = 0
    try:
        schedule_url = discover_season_page_url(
            NARA_SCHEDULE_INDEX_URL, season_info["slug"], "シーズン"
        )
        results, upcoming = fetch_j3_matches(schedule_url, season_info["start_year"])
        if results or upcoming:
            completed_count = len(results)
            if results:
                results_desc = list(reversed(results))
                data["results"] = results_desc
                data["prevMatch"] = results_desc[0]
                data["meta"]["roundLabel"] = f"J3 {results_desc[0]['sec']}終了時点"
            elif season_changed:
                data["results"] = []
                data["prevMatch"] = None
                data["meta"]["roundLabel"] = f"{season_info['label']} 開幕前"

            if upcoming:
                data["upcoming"] = upcoming
                data["nextMatch"] = upcoming[0]
            status_notes.append(f"J3(完了{len(results)}・予定{len(upcoming)})")
    except Exception as exc:
        status_notes.append("J3日程エラー")
        print("Schedule fetch error:", exc)

    try:
        team_url = discover_season_page_url(
            NARA_TEAM_INDEX_URL, season_info["slug"], "トップチーム"
        )
        players = fetch_nara_top_team_players(team_url, existing_players)
        if len(players) >= 10:
            players = merge_jleague_stats(
                players, existing_players, completed_count, season_changed
            )
            data["players"] = players
            status_notes.append(f"選手({len(players)}名)")
        else:
            status_notes.append(f"選手要確認({len(players)}名)")
    except Exception as exc:
        status_notes.append("選手取得エラー")
        print("Players fetch error:", exc)

    if (
        season_changed
        or (
            isinstance(data.get("manOfTheMatch"), dict)
            and data["manOfTheMatch"].get("name") == "選手名"
        )
    ):
        data["manOfTheMatch"] = None

    try:
        mom = fetch_latest_mom(data.get("players", []), data.get("prevMatch"))
        if mom:
            data["manOfTheMatch"] = mom
            status_notes.append("MOM更新")
    except Exception as exc:
        print("MOM update error:", exc)

    try:
        prev_m = data.get("prevMatch")
        yt_id = fetch_highlight_youtube_id(prev_m, existing_yt_id)
        if yt_id:
            if isinstance(prev_m, dict):
                prev_m["highlightYoutubeId"] = yt_id
            data.setdefault("highlight", {})
            data["highlight"]["youtubeId"] = yt_id
            status_notes.append("ハイライト反映")
    except Exception as exc:
        print("Highlight update error:", exc)

    try:
        live_match, topics = fetch_sponavi_live_and_topics(now_dt, data.get("nextMatch"))
        data["liveMatch"] = live_match
        data["topics"] = topics
        if live_match:
            status_notes.append(f"速報({live_match['statusText']})")
        else:
            status_notes.append("TOPICS更新")
    except Exception as exc:
        print("Live/Topics update error:", exc)

    joined_notes = " / ".join(status_notes) if status_notes else "前回データ維持"
    data["meta"]["source"] = f"自動更新: {joined_notes}（{now_str}）"

    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
