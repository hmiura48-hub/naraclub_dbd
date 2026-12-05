import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

STANDINGS_URL = "https://www.jleague.jp/j3/standings/"
NARA_SCHEDULE_URL = (
    "https://naraclub.jp/schedule-results/2026-27%E3%82%B7%E3%83%BC%E3%82%BA%E3%83%B3"
)
NARA_TOP_TEAM_URL = (
    "https://naraclub.jp/team/2026-27%E3%83%88%E3%83%83%E3%83%97%E3%83%81%E3%83%BC%E3%83%A0"
)
JLEAGUE_NARA_PLAYER_URL = "https://www.jleague.jp/club/nara/player/"
JLEAGUE_DATA_STATS_URLS = [
    "https://data.j-league.or.jp/SFTP01/?team_id=30985&competition_frame_id=3&year=2026",
    "https://data.j-league.or.jp/SFTP01/?team_id=30985&competition_frame_id=3",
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
    parts = re.split(r"\s+(?:vs|VS|ー|-)\s+", cleaned, maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return cleaned, "奈良クラブ"


def parse_score(score_text: str) -> tuple[int, int] | None:
    norm = unicodedata.normalize("NFKC", score_text or "")
    m = re.search(r"(\d+)\s*[-–−ー]\s*(\d+)", norm)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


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


def parse_jleague_data_site_table(players: list[dict]) -> dict[str, tuple[int, int, int, int]]:
    """J.LEAGUE Data Site の出場記録表から（出場・先発・途中・得点）の4項目を取得"""
    stats_map: dict[str, tuple[int, int, int, int]] = {}
    for url in JLEAGUE_DATA_STATS_URLS:
        try:
            html = fetch_html(url)
            soup = BeautifulSoup(html, "html.parser")

            for table in soup.select("table"):
                header_cells = [
                    unicodedata.normalize("NFKC", th.get_text(" ", strip=True)).strip()
                    for th in table.find_all("th")
                ]
                header_joined = " ".join(header_cells)
                if "選手" not in header_joined and "出場" not in header_joined:
                    continue

                # ヘッダーの列インデックスを特定
                idx_apps = idx_starts = idx_subs = idx_goals = None
                for idx, h in enumerate(header_cells):
                    if ("出場" in h or "試合" in h) and idx_apps is None:
                        idx_apps = idx
                    elif "先発" in h and idx_starts is None:
                        idx_starts = idx
                    elif "途中" in h and idx_subs is None:
                        idx_subs = idx
                    elif "得点" in h and idx_goals is None:
                        idx_goals = idx

                for tr in table.find_all("tr"):
                    cells = [
                        unicodedata.normalize("NFKC", td.get_text(" ", strip=True)).strip()
                        for td in tr.find_all(["td", "th"])
                    ]
                    if len(cells) < 4:
                        continue

                    row_norm = normalize_name(" ".join(cells))
                    matched_p = None
                    for p in players:
                        pn = normalize_name(p["name"])
                        if pn and pn in row_norm:
                            matched_p = p
                            break
                    if not matched_p:
                        continue

                    if (
                        idx_apps is not None
                        and idx_starts is not None
                        and idx_subs is not None
                        and idx_goals is not None
                        and max(idx_apps, idx_starts, idx_subs, idx_goals) < len(cells)
                    ):
                        apps = to_int(cells[idx_apps])
                        starts = to_int(cells[idx_starts])
                        subs = to_int(cells[idx_subs])
                        goals = to_int(cells[idx_goals])
                    else:
                        # ヘッダー列数が異なる場合は名前以降の妥当な数値列（試合数・先発・途中・得点）から抽出
                        nums = []
                        passed_name = False
                        for c in cells:
                            if normalize_name(matched_p["name"]) in normalize_name(c):
                                passed_name = True
                                continue
                            if passed_name and re.fullmatch(r"\d{1,3}", c):
                                v = int(c)
                                if v <= 60:
                                    nums.append(v)
                        if len(nums) >= 4:
                            apps, starts, subs, goals = nums[0], nums[1], nums[2], nums[3]
                        elif len(nums) == 3:
                            apps, starts, goals = nums[0], nums[1], nums[2]
                            subs = max(0, apps - starts)
                        else:
                            continue

                    # 整合性補正（出場 = 先発 + 途中）
                    if apps > 0 and starts + subs != apps and starts <= apps:
                        subs = max(0, apps - starts)

                    stats_map[normalize_name(matched_p["name"])] = (apps, starts, subs, goals)

            if len(stats_map) >= 5:
                return stats_map
        except Exception as exc:
            print(f"J.League Data Site fetch error ({url}):", exc)
    return stats_map


def merge_jleague_stats(players: list[dict]) -> list[dict]:
    """J.LEAGUE Data Site（先発・途中内訳あり）を優先し、不足分をJリーグ公式選手ページから補完"""
    stats_by_norm_name = parse_jleague_data_site_table(players)

    if len(stats_by_norm_name) < 5:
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

                nums = []
                passed_name = False
                for c in cells:
                    if normalize_name(matched_p["name"]) in normalize_name(c):
                        passed_name = True
                        continue
                    if passed_name and re.fullmatch(r"\d{1,3}", c):
                        val = int(c)
                        if val <= 60:
                            nums.append(val)

                if len(nums) >= 4:
                    apps, starts, subs, goals = nums[-4:]
                elif len(nums) == 3:
                    apps, starts, goals = nums
                    subs = max(0, apps - starts)
                elif len(nums) == 2:
                    apps, goals = nums
                    starts = apps
                    subs = 0
                elif len(nums) == 1:
                    apps, starts, subs, goals = nums[0], nums[0], 0, 0
                else:
                    continue

                key = normalize_name(matched_p["name"])
                if key not in stats_by_norm_name:
                    stats_by_norm_name[key] = (apps, starts, subs, goals)
        except Exception as exc:
            print("Fallback stats merge error:", exc)

    for p in players:
        key = normalize_name(p["name"])
        if key in stats_by_norm_name:
            apps, starts, subs, goals = stats_by_norm_name[key]
            p["apps"] = apps
            p["starts"] = starts
            p["subs"] = subs
            p["goals"] = goals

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

    if prev_match and ("高知" in prev_match.get("home", "") or "高知" in prev_match.get("away", "")):
        return DEFAULT_LATEST_HIGHLIGHT_ID

    return DEFAULT_LATEST_HIGHLIGHT_ID


def main() -> None:
    jst = timezone(timedelta(hours=9))
    now_str = datetime.now(jst).strftime("%Y/%m/%d %H:%M JST")

    data = {}
    if JSON_PATH.exists():
        try:
            data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}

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

    try:
        results, upcoming = fetch_j3_matches_from_club_site()
        if results or upcoming:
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
            players = merge_jleague_stats(players)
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

    joined_notes = " / ".join(status_notes) if status_notes else "前回データ維持"
    data["meta"]["source"] = f"自動更新: {joined_notes}（{now_str}）"

    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
