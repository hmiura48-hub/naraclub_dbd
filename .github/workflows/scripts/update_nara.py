import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

json_path = Path("data/nara_2026_27_live.json")
jst = timezone(timedelta(hours=9))
now_str = datetime.now(jst).strftime("%Y/%m/%d %H:%M JST")

if json_path.exists():
    data = json.loads(json_path.read_text(encoding="utf-8"))
else:
    data = {}

data.setdefault("meta", {})
data["meta"]["source"] = f"GitHub Actions 自動更新（{now_str}）"

json_path.write_text(
    json.dumps(data, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
print("Updated:", now_str)
