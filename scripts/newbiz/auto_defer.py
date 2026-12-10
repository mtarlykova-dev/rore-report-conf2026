"""Переносит сделки NewBiz без движения в «Отложенный спрос».

Сделка «без движения» — стоит на рабочем этапе NewBiz (не итог) и не меняла этап
config.STALE_DAYS дней и больше. Такие сделки переводятся на этап config.DEF_TARGET_STATUS
воронки «Отложенный спрос», в карточку пишется примечание.

Работает по data/newbiz.json (сначала запустите fetch.py). Без --apply только печатает список.
В GitHub Actions включается переменной репозитория AUTO_DEFER=on.

Запуск: python3 scripts/newbiz/auto_defer.py [--apply]
"""
import json
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
S = json.loads((ROOT / "data" / "newbiz.json").read_text(encoding="utf-8"))
NOW = datetime.fromisoformat(S["generated_at"]).timestamp()
NB = str(C.NB_PIPELINE_ID)
names = {sid: n for sid, n in S["stages"][NB]}
closed = set(C.RESULT_STAGES) | C.WIN_STAGES | C.LOSS_STAGES

cands = []
for l in S["leads"]:
    if l["pipeline_id"] != C.NB_PIPELINE_ID or names.get(l["status_id"]) in closed:
        continue
    h = l.get("history") or []
    since = h[-1][0] if h else l["created_at"]
    days = int((NOW - since) // 86400)
    if days >= C.STALE_DAYS:
        cands.append((l["id"], l["name"], names.get(l["status_id"]), days))

print(f"Без движения {C.STALE_DAYS}+ дней: {len(cands)}")
for c in cands:
    print(f"  {c[0]}  {c[2]:<22} {c[3]:>4} дн.  {c[1]}")

if "--apply" not in sys.argv or not cands:
    sys.exit(0)

TOKEN = os.environ["AMO_TOKEN"]
BASE = os.environ.get("AMO_BASE_URL", f"https://{C.AMO_DOMAIN}")


def req(method, path, body):
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method=method,
                               headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60) as resp:
        return resp.status


for i in range(0, len(cands), 50):
    part = cands[i:i + 50]
    req("PATCH", "/api/v4/leads", [{"id": c[0], "pipeline_id": C.DEF_PIPELINE_ID,
                                    "status_id": C.DEF_TARGET_STATUS} for c in part])
    req("POST", "/api/v4/leads/notes", [{"entity_id": c[0], "note_type": "common", "params": {
        "text": f"Перенесено в «Отложенный спрос» автоматически: {c[3]} дн. без движения по этапам NewBiz "
                f"(этап «{c[2]}»)."}} for c in part])
print(f"Перенесено: {len(cands)}")
