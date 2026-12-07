"""Выгружает из amoCRM сделки воронок NewBiz и «Отложенный спрос» в data/newbiz.json.

Нужны переменные окружения:
  AMO_TOKEN  — долгосрочный токен интеграции amoCRM (тот же, что для отчёта по конференции)
  AMO_DOMAIN — домен аккаунта (по умолчанию roregroup.amocrm.ru)

Запуск: python3 scripts/newbiz/fetch.py
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
TOKEN = os.environ.get("AMO_TOKEN")
if not TOKEN:
    sys.exit("Нет AMO_TOKEN: создайте долгосрочный токен в amoCRM и передайте его в переменной окружения.")
BASE = os.environ.get("AMO_BASE_URL", f"https://{C.AMO_DOMAIN}")


def get(path, params=None):
    """GET с учётом лимита amoCRM (до 7 запросов/с) и повтором на 429/5xx. 204 → None."""
    url = BASE + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    for attempt in range(6):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOKEN}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                time.sleep(0.16)
                if r.status == 204:
                    return None
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            if e.code == 401:
                sys.exit("amoCRM ответил 401: токен недействителен или истёк.")
            raise
    raise RuntimeError(f"amoCRM не отвечает: {url}")


def paged(path, key, params=None, limit=250):
    params = dict(params or {})
    params["limit"] = limit
    page = 1
    while True:
        params["page"] = page
        j = get(path, params)
        if not j:
            return
        yield from j["_embedded"][key]
        if not j.get("_links", {}).get("next"):
            return
        page += 1


def cf_values(lead):
    out = {}
    for f in lead.get("custom_fields_values") or []:
        out[str(f["field_id"])] = [v.get("value") for v in f["values"]]
    return out


def leads(pipeline_id):
    res = []
    for l in paged("/api/v4/leads", "leads", {"filter[pipeline_id][]": pipeline_id}):
        res.append({
            "id": l["id"], "name": l["name"], "pipeline_id": l["pipeline_id"], "status_id": l["status_id"],
            "responsible_user_id": l["responsible_user_id"], "price": l.get("price") or 0,
            "created_at": l["created_at"], "updated_at": l["updated_at"], "closed_at": l.get("closed_at"),
            "cf": cf_values(l),
            "companies": [c["id"] for c in (l.get("_embedded") or {}).get("companies") or []],
        })
    return res


def status_history(lead_ids):
    """Все смены этапа/воронки → {lead_id: [[ts, pipe_before, status_before, pipe_after, status_after], ...]}."""
    out = {}
    ids = sorted(lead_ids)
    for i in range(0, len(ids), 10):
        params = {"filter[type]": "lead_status_changed", "filter[entity]": "lead"}
        for k, lid in enumerate(ids[i:i + 10]):
            params[f"filter[entity_id][{k}]"] = lid
        for e in paged("/api/v4/events", "events", params, limit=100):
            b = ((e.get("value_before") or [{}])[0]).get("lead_status") or {}
            a = e["value_after"][0]["lead_status"]
            out.setdefault(e["entity_id"], []).append(
                [e["created_at"], b.get("pipeline_id"), b.get("id"), a["pipeline_id"], a["id"]])
    for v in out.values():
        v.sort()
    return out


def find_target_field():
    names = [C.F_TARGET_NAME] + C.F_TARGET_ALT
    for f in paged("/api/v4/leads/custom_fields", "custom_fields"):
        if f["name"].strip().lower() in {n.lower() for n in names}:
            return f["id"], f["name"]
    return None, None


def main():
    print("Воронки…")
    pipes = {p["id"]: p for p in get("/api/v4/leads/pipelines")["_embedded"]["pipelines"]}
    stages = {}
    for pid in C.PIPELINES:
        if pid not in pipes:
            sys.exit(f"В amoCRM нет воронки {pid} ({C.PIPELINES[pid]}) — поправьте scripts/newbiz/config.py")
        stages[str(pid)] = [[s["id"], s["name"]] for s in sorted(pipes[pid]["_embedded"]["statuses"],
                                                                 key=lambda s: (s["sort"], s["id"]))]
    print("Пользователи…")
    users = {str(u["id"]): u["name"] for u in paged("/api/v4/users", "users")}
    print("Поле «Плановый таргет 2027»…")
    target_id, target_name = find_target_field()
    print(f"  {target_id} {target_name}")
    all_leads = []
    for pid, name in C.PIPELINES.items():
        print(f"Сделки «{name}»…")
        ls = leads(pid)
        print(f"  {len(ls)}")
        all_leads += ls
    print("История этапов…")
    hist = status_history({l["id"] for l in all_leads})
    print(f"  событий: {sum(map(len, hist.values()))}")
    for l in all_leads:
        l["history"] = hist.get(l["id"], [])

    comp_ids = sorted({c for l in all_leads for c in l["companies"]})
    companies = {}
    for i in range(0, len(comp_ids), 50):
        for c in paged("/api/v4/companies", "companies", {"filter[id][]": comp_ids[i:i + 50]}):
            companies[str(c["id"])] = c["name"]

    snap = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "domain": C.AMO_DOMAIN, "stages": stages, "users": users, "companies": companies,
        "target_field": {"id": target_id, "name": target_name}, "leads": all_leads,
    }
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "newbiz.json").write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    print("Готово: data/newbiz.json")


if __name__ == "__main__":
    main()
