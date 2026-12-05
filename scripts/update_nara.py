import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urljoin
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
NARA_NEWS_URL = "https://naraclub.jp/archives/category/info"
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
            )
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
    return re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", name or "")).strip()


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


def parse_player_detail(
    detail_url: str, fallback_num: int, fallback_pos: str, fallback_name: str
) -> dict:
    num = fallback_num
    pos = fallback_pos
    name = fallback_name
    origin = ""

    try:
        html = fetch_html(detail_url)
        soup = BeautifulSoup(html, "html.parser")
        full_txt = unicodedata.normalize("NFKC", soup.get_text("\n", strip=True))
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in full_txt.splitlines() if ln.strip()]

        for i, ln in enumerate(lines):
            if "出身地" in ln:
                after = re.sub(r".*出身地\s*[:：]?\s*", "", ln).strip()
                if not after and i + 1 < len(lines):
                    after = lines[i + 1].strip()
                m_pref = re.search(rf"({PREFECTURES}|[A-Za-z・]+)", after)
                if m_pref:
                    origin = m_pref.group(1)

            m_pos_num = re.fullmatch(r"(GK|DF|MF|FW)\s*(\d{1,2})", ln, re.IGNORECASE)
            if m_pos_num:
                pos = m_pos_num.group(1).upper()
                num = int(m_pos_num.group(2))
    except Exception as exc:
        print(f"Player detail error ({detail_url}):", exc)

    return {
        "num": num,
        "pos": pos,
        "name": name,
        "origin": origin,
        "apps": 0,
        "starts": 0,
        "subs": 0,
        "goals": 0,
    }


def fetch_nara_top_team_players() -> list[dict]:
    html = fetch_html(NARA_TOP_TEAM_URL)
    soup = BeautifulSoup(html, "html.parser")

    player_entries: list[tuple[str, int, str, str]] = []
    seen_urls: set[str] = set()

    for a in soup.select("a[href*='/archives/player/']"):
        href = a.get("href") or ""
        abs_url = urljoin(NARA_TOP_TEAM_URL, href)
        if abs_url in seen_urls:
            continue

        card = a.find_parent(["li", "article", "div"])
        card_txt = unicodedata.normalize(
            "NFKC", card.get_text(" ", strip=True) if card else a.get_text(" ", strip=True)
        )
        if len(card_txt) > 140:
            card_txt = unicodedata.normalize("NFKC", a.get_text(" ", strip=True))

        if any(role in card_txt for role in ["監督", "コーチ", "トレーナー", "スタッフ", "マネージャー"]):
            continue

        num_m = re.search(r"\b(\d{1,2})\b", card_txt)
        if not num_m:
            continue
        num = int(num_m.group(1))
        if not (1 <= num <= 99):
            continue

        pos = detect_pos(card_txt)
        if not pos:
            prev_h = a.find_previous(["h2", "h3", "h4"])
            if prev_h:
                pos = detect_pos(prev_h.get_text(" ", strip=True))
        pos = pos or "MF"

        work = re.sub(rf"\b{num}\b", " ", card_txt)
        work = re.sub(r"\b(?:GK|DF|MF|FW)\b", " ", work, flags=re.IGNORECASE)
        work = re.sub(rf"\b(?:{PREFECTURES})\b", " ", work)
        jp_parts = re.findall(r"[一-龠々ヶー]{1,8}(?:\s+[一-龠々ヶー]{1,8})?", work)
        name = ""
        for cand in jp_parts:
            c_clean = re.sub(r"\s+", " ", cand).strip()
            if 2 <= len(c_clean) <= 12 and c_clean not in {"奈良クラブ", "選手一覧", "プロフィール"}:
                name = c_clean
                break

        if not name:
            continue

        seen_urls.add(abs_url)
        player_entries.append((abs_url, num, pos, name))

    players: list[dict] = []
    seen_nums: set[int] = set()

    for detail_url, num, pos, name in player_entries:
        p = parse_player_detail(detail_url, num, pos, name)
        if p["num"] in seen_nums:
            continue
        seen_nums.add(p["num"])
        players.append(p)

    return sorted(players, key=lambda x: x["num"])


def merge_jleague_stats(players: list[dict]) -> list[dict]:
    try:
        html = fetch_html(JLEAGUE_NARA_PLAYER_URL)
        soup = BeautifulSoup(html, "html.parser")
        stats_by_norm_name: dict[str, tuple[int, int, int, int]] = {}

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

            nums = [int(c) for c in cells if re.fullmatch(r"\d{1,3}", c) and int(c) <= 60]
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

            stats_by_norm_name[normalize_name(matched_p["name"])] = (apps, starts, subs, goals)

        for p in players:
            key = normalize_name(p["name"])
            if key in stats_by_norm_name:
                apps, starts, subs, goals = stats_by_norm_name[key]
                p["apps"] = apps
                p["starts"] = starts
                p["subs"] = subs
                p["goals"] = goals
    except Exception as exc:
        print("Stats merge error:", exc)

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

    joined_notes = " / ".join(status_notes) if status_notes else "前回データ維持"
    data["meta"]["source"] = f"自動更新: {joined_notes}（{now_str}）"

    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
