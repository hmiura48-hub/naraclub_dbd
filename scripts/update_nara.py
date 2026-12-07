import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

STANDINGS_URL = "https://www.jleague.jp/j3/standings/"
JLEAGUE_NARA_DAY_URL = "https://www.jleague.jp/club/nara/day/"
NARA_SCHEDULE_URL = (
    "https://naraclub.jp/schedule-results/2026-27%E3%82%B7%E3%83%BC%E3%82%BA%E3%83%B3"
)
NARA_TOP_TEAM_URL = (
    "https://naraclub.jp/team/2026-27%E3%83%88%E3%83%83%E3%83%97%E3%83%81%E3%83%BC%E3%83%A0"
)
JLEAGUE_NARA_PLAYER_URL = "https://www.jleague.jp/club/nara/player/"
FOOTBALL_LAB_URLS = [
    "https://www.football-lab.jp/nara/stats/",
    "https://www.football-lab.jp/nara/",
]
SPONAVI_JLEAGUE_URLS = [
    "https://sports.yahoo.co.jp/soccer/jleague/j3/schedule/",
    "https://sports.yahoo.co.jp/soccer/jleague/",
    "https://soccer.yahoo.co.jp/jleague/category/j3",
]
NARA_NEWS_URL = "https://naraclub.jp/archives/category/info"
NARA_YT_VIDEOS_URL = "https://www.youtube.com/@naraclubtv/videos"
DEFAULT_LATEST_HIGHLIGHT_ID = "4sRWC1kYAn8"
JSON_PATH = Path("data/nara_2026_27_live.json")

PREFECTURES = (
    "北海道|青森県|岩手県|宮城県|秋田県|山形県|福島県|茨城県|栃木県|群馬県|"
    "埼玉県|千葉県|東京都|神奈川県|新潟県|富山県|石川県|福井県|山梨県|長野県|"
    "岐阜県|静岡県|愛知県|三重県|滋賀県|京都府|大阪府|兵庫県|奈良県|和歌山県|"
    "鳥取県|島根県|岡山県|広島県|山口県|徳島県|香川県|愛媛県|高知県|福岡県|"
    "佐賀県|長崎県|熊本県|大分県|宮崎県|鹿児島県|沖縄県"
)


def fetch_html(url: str) -> str:
    req = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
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
    s = unicodedata.normalize("NFKC", name or "")
    s = (
        s.replace("﨑", "崎")
        .replace("髙", "高")
        .replace("濱", "浜")
        .replace("邊", "辺")
        .replace("邉", "辺")
    )
    return re.sub(r"[\s　・･]+", "", s).strip()


def detect_pos(text: str) -> str | None:
    u = unicodedata.normalize("NFKC", text or "").upper().strip()
    if u in {"GK", "DF", "MF", "FW"}:
        return u
    for code in ("GK", "DF", "MF", "FW"):
        if re.search(rf"(?<![A-Z]){code}(?![A-Z])", u):
            return code
    return None


def clean_club_name(raw_club: str) -> str:
    text = re.sub(r"\s+", " ", raw_club or "").strip()
    if not text:
        return ""
    parts = text.split(" ")
    if len(parts) >= 2:
        first = parts[0]
        rest = " ".join(parts[1:])
        first_n = unicodedata.normalize("NFKC", first).lower()
        rest_n = unicodedata.normalize("NFKC", rest).lower()
        if rest_n == first_n or rest_n in first_n:
            return first
    return text


def clean_date_text(raw_date: str, raw_ko: str) -> str:
    d = re.sub(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", "", raw_date or "")
    d = re.sub(r"\b\d{1,2}:\d{2}:\d{2}\b", "", d)
    d = re.sub(r"\s+", " ", d).strip()
    ko = re.sub(r"\s+", " ", raw_ko or "").strip()
    if ko and ko not in d:
        return f"{d} {ko}".strip()
    return d


def date_sort_tuple(date_str: str) -> tuple[int, int, int, int]:
    """2026/27シーズン（8月〜翌6月）基準で日付をソートキー化"""
    s = unicodedata.normalize("NFKC", date_str or "")
    m = re.search(r"(\d{1,2})/(\d{1,2})", s)
    if not m:
        m = re.search(r"(\d{1,2})月(\d{1,2})日", s)
    if not m:
        return (99, 99, 99, 99)
    month = int(m.group(1))
    day = int(m.group(2))
    season_order = 0 if month >= 7 else 1
    m_ko = re.search(r"\b(\d{1,2}):(\d{2})\b", s)
    hh = int(m_ko.group(1)) if m_ko else 0
    mm = int(m_ko.group(2)) if m_ko else 0
    return (season_order, month, day, hh * 60 + mm)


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
        return parts[0].strip(), parts[1].strip()
    return cleaned, "奈良クラブ"


def parse_score(score_text: str) -> tuple[int, int] | None:
    norm = unicodedata.normalize("NFKC", score_text or "")
    m = re.search(r"(\d+)\s*[-–−ー]\s*(\d+)", norm)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def fetch_jleague_day_upcoming(
    existing_upcoming: list[dict], completed_results: list[dict]
) -> list[dict]:
    """Jリーグ公式の奈良クラブ日程ページから未開催試合（2月以降含む）を網羅的に抽出"""
    completed_secs = {
        int(re.search(r"(\d+)", r.get("sec") or "").group(1))
        for r in (completed_results or [])
        if re.search(r"(\d+)", r.get("sec") or "")
    }
    completed_dates = set()
    for r in completed_results or []:
        m_d = re.search(r"(\d{1,2}/\d{1,2})", unicodedata.normalize("NFKC", r.get("date") or ""))
        if m_d:
            completed_dates.add(m_d.group(1))

    extra_items: list[dict] = []
    try:
        html = fetch_html(JLEAGUE_NARA_DAY_URL)
        if not is_valid_page_html(html):
            return existing_upcoming or []
        soup = BeautifulSoup(html, "html.parser")
        seen_keys: set[str] = set()

        # ページ全体をテキストブロック・要素単位で走査し、日付＋対戦カードを含むブロックを抽出
        candidates = []
        for el in soup.select("tr, li, article, section, div, a"):
            txt = unicodedata.normalize("NFKC", re.sub(r"\s+", " ", el.get_text(" ", strip=True))).strip()
            if not txt or len(txt) > 350:
                continue
            if "奈良" not in txt:
                continue
            if any(cup in txt for cup in ["ルヴァン", "天皇杯", "予選"]):
                continue
            # 子要素にも同じ試合テキストがある親コンテナは除外
            child_matches = [
                c
                for c in el.find_all(["tr", "li", "article", "div", "a"])
                if "奈良" in unicodedata.normalize("NFKC", c.get_text(" ", strip=True))
                and re.search(r"\d{1,2}/\d{1,2}", unicodedata.normalize("NFKC", c.get_text(" ", strip=True)))
            ]
            if child_matches:
                continue
            candidates.append(txt)

        for txt in candidates:
            m_date = re.search(
                r"(\d{1,2}/\d{1,2}(?:\s*\([月火水木金土日]\))?(?:\s+\d{1,2}:\d{2})?)",
                txt,
            )
            if not m_date:
                continue
            date_str = re.sub(r"\s+", " ", m_date.group(1)).strip()
            m_md = re.search(r"(\d{1,2}/\d{1,2})", date_str)
            md_only = m_md.group(1) if m_md else ""
            if md_only and md_only in completed_dates:
                continue

            # スコア表記（例: 2 - 1, 0-0）が含まれる完了試合は除外
            txt_no_date = txt.replace(date_str, " ")
            txt_no_date = re.sub(r"\b\d{1,2}:\d{2}\b", " ", txt_no_date)
            if re.search(r"\b\d{1,2}\s*[-–−ー]\s*\d{1,2}\b", txt_no_date):
                continue

            m_sec = re.search(r"第(\d{1,2})節", txt)
            sec_num = int(m_sec.group(1)) if m_sec else None
            if sec_num is not None and sec_num in completed_secs:
                continue

            home_str = "奈良クラブ"
            away_str = ""
            m_vs = re.search(
                r"([^\s/・|｜()（）]{2,20})\s*(?:vs\.?|VS\.?|ー|－|対)\s*([^\s/・|｜()（）]{2,20})",
                txt_no_date,
            )
            if m_vs:
                c1 = re.sub(r"^(?:第\d{1,2}節|[月火水木金土日]|J3)\s*", "", m_vs.group(1)).strip()
                c2 = re.sub(r"\s*(?:予定|試合前|チケット|観戦|日程|詳細|会場).*$", "", m_vs.group(2)).strip()
                if "奈良" in c1 or "奈良" in c2:
                    home_str = c1 or "奈良クラブ"
                    away_str = c2

            if not away_str:
                # vs表記がない場合でも「奈良」の前後にあるクラブ名候補を探す
                m_opp = re.search(
                    r"(?:奈良(?:クラブ)?|NARA)\s+([^\s/・|｜()（）0-9:]{2,18})",
                    txt_no_date,
                )
                if m_opp:
                    home_str = "奈良クラブ"
                    away_str = m_opp.group(1).strip()

            if not away_str:
                continue

            m_venue = re.search(
                r"(ロートF|ロートフィールド奈良|沖縄県陸|タピック県総ひやごん|レクザム|正田醤油|とうスタ|サンアル|えがおS|白波スタ|Axis|ヒマスタ|ゴースタ|みらスタ|ミクスタ|ギオンス|カンセキ|ニンスタ|鞄工房|維新|味スタ|ニッパツ|等々力|パナスタ|ヨドコウ|サンガS|ノエスタ|エディオン|ベスト電器|トランスコスモス|駅前不動産)",
                txt,
            )
            venue_str = m_venue.group(1) if m_venue else ""

            sec_str = f"第{sec_num}節" if sec_num else ""
            dedup_key = f"{md_only}|{home_str}|{away_str}"
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            extra_items.append(
                {
                    "sec": sec_str,
                    "date": date_str,
                    "home": home_str,
                    "away": away_str,
                    "venue": venue_str,
                }
            )
    except Exception as exc:
        print("J.League upcoming schedule error:", exc)

    merged: list[dict] = []
    seen_all: set[str] = set()
    for item in (existing_upcoming or []) + extra_items:
        m_d = re.search(r"(\d{1,2}/\d{1,2})", unicodedata.normalize("NFKC", item.get("date") or ""))
        md_k = m_d.group(1) if m_d else (item.get("date") or "")
        k = f"{md_k}|{item.get('home','')}|{item.get('away','')}"
        if k not in seen_all:
            seen_all.add(k)
            merged.append(item)

    merged.sort(key=lambda it: date_sort_tuple(it.get("date") or ""))
    return merged


def fetch_j3_matches_from_club_site() -> tuple[list[dict], list[dict]]:
    html = fetch_html(NARA_SCHEDULE_URL)
    soup = BeautifulSoup(html, "html.parser")
    results = []
    upcoming = []
    sec_num = 0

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

            comp_norm = unicodedata.normalize("NFKC", tds[4] if len(tds) > 4 else "")
            if comp_norm and "J3" not in comp_norm:
                continue

            home, away = parse_match_card(tds[1])
            if "奈良" not in home and "奈良" not in away:
                continue

            sec_num += 1
            sec_label = f"第{sec_num}節"
            date_full = clean_date_text(tds[0], tds[2] if len(tds) > 2 else "")
            venue_str = tds[6] if len(tds) > 6 else (tds[5] if len(tds) > 5 else "")
            score_pair = parse_score(tds[3])

            if score_pair is not None:
                hs, as_ = score_pair
                results.append(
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
                upcoming.append(
                    {
                        "sec": sec_label,
                        "date": date_full,
                        "home": home,
                        "away": away,
                        "venue": venue_str,
                    }
                )

    upcoming = fetch_jleague_day_upcoming(upcoming, results)
    next_sec = len(results) + 1
    for item in upcoming:
        if not item.get("sec"):
            item["sec"] = f"第{next_sec}節"
        m_num = re.search(r"(\d+)", item["sec"])
        if m_num:
            next_sec = max(next_sec, int(m_num.group(1)) + 1)
        else:
            next_sec += 1

    return results, upcoming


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


def fetch_nara_top_team_players() -> list[dict]:
    html = fetch_html(NARA_TOP_TEAM_URL)
    soup = BeautifulSoup(html, "html.parser")

    players: list[dict] = []
    seen_urls: set[str] = set()
    seen_nums: set[int] = set()

    for a in soup.select("a[href*='/archives/player/']"):
        href = a.get("href") or ""
        abs_url = urljoin(NARA_TOP_TEAM_URL, href).split("#")[0].rstrip("/") + "/"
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

        origin = extract_origin_from_detail(abs_url)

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


def fetch_football_lab_breakdown(players: list[dict]) -> dict[str, tuple[int, int, int]]:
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
                    row_norm = normalize_name(" ".join(cells))
                    matched = None
                    for p in players:
                        pn = normalize_name(p["name"])
                        if pn and pn in row_norm:
                            matched = p
                            break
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
                        if apps > 0 and starts <= apps:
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
            if re.search(r"\d+\s*[-–−ー]\s*\d+", row_txt):
                seen_urls.add(base_url)
                match_urls.append(base_url)

        for m_url in match_urls[: max(completed_count + 2, 25)]:
            m_html = fetch_html(m_url)
            if not is_valid_page_html(m_html):
                continue
            m_soup = BeautifulSoup(m_html, "html.parser")
            m_text = unicodedata.normalize("NFKC", m_soup.get_text("\n", strip=True))
            m_lines = [re.sub(r"\s+", " ", ln).strip() for ln in m_text.splitlines() if ln.strip()]

            if not any(k in m_text for k in ["試合終了", "FT", "公式記録"]):
                continue

            parsed_matches += 1
            in_starting = False
            in_sub = False
            in_goal = False

            for ln in m_lines:
                if any(h in ln for h in ["先発メンバー", "スターティングメンバー", "スタメン"]):
                    in_starting, in_sub, in_goal = True, False, False
                    continue
                if any(h in ln for h in ["控えメンバー", "サブメンバー", "リザーブ"]):
                    in_starting, in_sub, in_goal = False, True, False
                    continue
                if any(h in ln for h in ["得点者", "ゴール", "得点経過"]):
                    in_starting, in_sub, in_goal = False, False, True
                    continue
                if any(h in ln for h in ["監督", "警告", "退場", "シュート数", "チームスタッツ"]):
                    in_starting, in_sub, in_goal = False, False, False
                    continue

                ln_norm = normalize_name(ln)
                for p in players:
                    key = normalize_name(p["name"])
                    if not key or key not in ln_norm:
                        continue
                    if in_starting:
                        tallies[key]["starts"] += 1
                        tallies[key]["apps"] += 1
                    elif in_sub:
                        if re.search(r"(\d{1,3}分|\d{1,3}'|IN|交代|▲|↑)", ln):
                            tallies[key]["subs"] += 1
                            tallies[key]["apps"] += 1
                    elif in_goal:
                        if re.search(r"(\d{1,3}分|\d{1,3}')", ln) and "OG" not in ln:
                            tallies[key]["goals"] += 1
    except Exception as exc:
        print("J.League match tallies error:", exc)

    return tallies, parsed_matches


def merge_jleague_stats(
    players: list[dict],
    existing_players: list[dict] | None = None,
    completed_count: int = 0,
) -> list[dict]:
    existing_by_key: dict[str, dict] = {}
    if existing_players:
        for ep in existing_players:
            if isinstance(ep, dict) and ep.get("name"):
                existing_by_key[normalize_name(ep["name"])] = ep

    breakdown = fetch_football_lab_breakdown(players)
    match_tallies, parsed_matches = fetch_jleague_official_match_tallies(players, completed_count)

    jleague_apps_goals: dict[str, tuple[int, int]] = {}
    try:
        html = fetch_html(JLEAGUE_NARA_PLAYER_URL)
        soup = BeautifulSoup(html, "html.parser")

        for tr in soup.select("table tr"):
            cells = [
                unicodedata.normalize("NFKC", td.get_text(" ", strip=True)).strip()
                for td in tr.find_all(["td", "th"])
            ]
            if len(cells) < 3:
                continue

            row_norm_joined = normalize_name(" ".join(cells))
            matched_p = None
            for p in players:
                pn = normalize_name(p["name"])
                if pn and pn in row_norm_joined:
                    matched_p = p
                    break

            if not matched_p:
                continue

            key = normalize_name(matched_p["name"])
            nums = []
            passed_name = False
            for c in cells:
                if key in normalize_name(c):
                    passed_name = True
                    continue
                if passed_name and re.fullmatch(r"\d{1,3}", c):
                    val = int(c)
                    if val <= 60:
                        nums.append(val)

            if len(nums) >= 2:
                apps, goals = nums[0], nums[-1]
            elif len(nums) == 1:
                apps, goals = nums[0], 0
            else:
                continue

            jleague_apps_goals[key] = (apps, goals)
    except Exception as exc:
        print("J.League stats fetch error:", exc)

    max_flab_apps = max((v[0] for v in breakdown.values()), default=0)
    max_jl_apps = max((v[0] for v in jleague_apps_goals.values()), default=0)
    max_tally_apps = max((v["apps"] for v in match_tallies.values()), default=0)

    for p in players:
        key = normalize_name(p["name"])
        prev_ep = existing_by_key.get(key)
        t_stat = match_tallies.get(key)

        if parsed_matches >= completed_count and max_tally_apps > max(max_flab_apps, max_jl_apps) and t_stat:
            p["apps"] = t_stat["apps"]
            p["starts"] = t_stat["starts"]
            p["subs"] = t_stat["subs"]
            p["goals"] = t_stat["goals"]
            continue

        if key in breakdown and max_flab_apps >= max_jl_apps:
            apps, starts, subs = breakdown[key]
            p["apps"] = apps
            p["starts"] = starts
            p["subs"] = subs
        elif key in jleague_apps_goals:
            apps, _ = jleague_apps_goals[key]
            p["apps"] = apps
            if key in breakdown:
                _, prev_starts, _ = breakdown[key]
                p["starts"] = min(apps, prev_starts)
                p["subs"] = max(0, apps - p["starts"])
            elif (
                prev_ep
                and to_int(str(prev_ep.get("apps", 0))) == apps
                and to_int(str(prev_ep.get("subs", 0))) > 0
            ):
                p["starts"] = to_int(str(prev_ep.get("starts", apps)), apps)
                p["subs"] = to_int(str(prev_ep.get("subs", 0)), 0)
            else:
                p["starts"] = apps
                p["subs"] = 0
        elif prev_ep:
            p["apps"] = to_int(str(prev_ep.get("apps", 0)), 0)
            p["starts"] = to_int(str(prev_ep.get("starts", 0)), 0)
            p["subs"] = to_int(str(prev_ep.get("subs", 0)), 0)

        jl_g = jleague_apps_goals[key][1] if key in jleague_apps_goals else 0
        tally_g = t_stat["goals"] if t_stat else 0
        prev_g = to_int(str(prev_ep.get("goals", 0)), 0) if prev_ep else 0
        if not (0 <= prev_g <= 50):
            prev_g = 0
        p["goals"] = max(jl_g, tally_g, prev_g)

    return players


def fetch_latest_mom(players: list[dict], prev_match: dict | None) -> dict | None:
    try:
        html = fetch_html(NARA_NEWS_URL)
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.select("a"):
            title = unicodedata.normalize("NFKC", a.get_text(" ", strip=True))
            if "MAN OF THE MATCH" not in title.upper() and "MOM" not in title.upper():
                continue

            matched_player = None
            for p in players:
                p_clean = normalize_name(p["name"])
                if p_clean and p_clean in normalize_name(title):
                    matched_player = p
                    break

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
        m_ko = re.search(r"\b(\d{1,2}:\d{2})\b", next_match.get("date", ""))
        if m_ko:
            ko_time = m_ko.group(1)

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

        if state in ("live", "finished"):
            for i, ln in enumerate(lines[:100]):
                if re.fullmatch(r"\d{1,2}", ln) and i + 2 < len(lines):
                    if lines[i + 1] in {"-", "ー", "対"} and re.fullmatch(
                        r"\d{1,2}", lines[i + 2]
                    ):
                        hs_val = int(ln)
                        as_val = int(lines[i + 2])
                        break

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
                for i, ln in enumerate(t_lines):
                    m_min = re.fullmatch(r"((?:前半|後半)(?:AT)?\d{1,2}分|ハーフタイム|試合終了)", ln)
                    if m_min and i + 1 < len(t_lines):
                        if state == "pre":
                            status_text = m_min.group(1)
                            state = "finished" if "試合終了" in status_text else "live"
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


def fetch_highlight_youtube_id(prev_match: dict | None) -> str:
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

    if prev_match and (
        "高知" in prev_match.get("home", "") or "高知" in prev_match.get("away", "")
    ):
        return DEFAULT_LATEST_HIGHLIGHT_ID

    return DEFAULT_LATEST_HIGHLIGHT_ID


def main() -> None:
    jst = timezone(timedelta(hours=9))
    now_dt = datetime.now(jst)
    now_str = now_dt.strftime("%Y/%m/%d %H:%M JST")

    data = {}
    if JSON_PATH.exists():
        try:
            data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}

    existing_players = data.get("players") if isinstance(data.get("players"), list) else []

    data.setdefault("meta", {})
    data["meta"]["season"] = "2026/27"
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
        results, upcoming = fetch_j3_matches_from_club_site()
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
            status_notes.append(f"J3(完了{len(results)}・予定{len(upcoming)})")
    except Exception as exc:
        status_notes.append("J3日程エラー")
        print("Schedule fetch error:", exc)

    try:
        players = fetch_nara_top_team_players()
        if len(players) >= 10:
            players = merge_jleague_stats(players, existing_players, completed_count)
            data["players"] = players
            status_notes.append(f"選手({len(players)}名)")
        else:
            status_notes.append(f"選手要確認({len(players)}名)")
    except Exception as exc:
        status_notes.append("選手取得エラー")
        print("Players fetch error:", exc)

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
    except Exception as exc:
        print("MOM update error:", exc)

    try:
        prev_m = data.get("prevMatch")
        yt_id = fetch_highlight_youtube_id(prev_m)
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
