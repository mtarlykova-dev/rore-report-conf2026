"""Строит NEWBIZ.md и docs/newbiz.html из data/newbiz.json.

Запуск: python3 scripts/newbiz/build.py
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
S = json.loads((ROOT / "data" / "newbiz.json").read_text(encoding="utf-8"))
AMO = f"https://{S['domain']}/leads/detail/"
MSK = timezone(timedelta(hours=3))
NOW = datetime.fromisoformat(S["generated_at"]).timestamp()
DAY = 86400


def day(ts):
    return datetime.fromtimestamp(ts, MSK).strftime("%d.%m.%Y") if ts else "—"


def rub(x):
    return f"{x:,.0f}".replace(",", " ")


def cell(x):
    """Текст для ячейки markdown-таблицы: «|» в названиях и именах ломает колонки."""
    return str(x).replace("|", "\\|")


def mln(x):
    return f"{x / 1e6:,.1f}".replace(",", " ").replace(".", ",") if x else "—"


def agency(cf):
    vals = cf.get(str(C.F_AGENCY)) or []
    for a in C.AGENCIES:
        if a in vals:
            return a
    return vals[0] if vals else ""


def is_target(cf):
    fid = S["target_field"]["id"]
    v = cf.get(str(fid)) if fid else None
    return bool(v and v[0] not in (False, 0, "0", "", None))



stage_order = {}   # (pid, status_id) → (idx, name)
for pid, lst in S["stages"].items():
    for i, (sid, name) in enumerate(lst):
        stage_order[(int(pid), sid)] = (i, name)


def group(pid, sid, name):
    if sid in C.WON:
        return "won"
    if sid in C.LOST:
        return "lost"
    if name in C.RESULT_STAGES:
        return "result"
    return "work"


deals = []
for l in S["leads"]:
    pid, sid = l["pipeline_id"], l["status_id"]
    idx, stage = stage_order.get((pid, sid), (99, str(sid)))
    comp = [S["companies"].get(str(c)) for c in l["companies"]]
    deals.append({
        "id": l["id"], "name": l["name"], "pipe": C.PIPELINES[pid], "stage": stage, "si": idx,
        "grp": group(pid, sid, stage), "ag": agency(l["cf"]),
        "resp": S["users"].get(str(l["responsible_user_id"]), str(l["responsible_user_id"])),
        "budget": l["price"], "target": is_target(l["cf"]), "company": ", ".join(c for c in comp if c),
        "created": l["created_at"], "updated": l["updated_at"], "since": l.get("stage_since") or l["created_at"],
        "idle": int((NOW - l["updated_at"]) // DAY),
    })
deals.sort(key=lambda d: (d["pipe"] != "NewBiz", d["si"], -d["updated"]))
_other = Counter(d["ag"] for d in deals if d["ag"] and d["ag"] not in C.AGENCIES)
AG_KEYS = C.AGENCIES + [a for a, _ in _other.most_common()] + [""]
AG = {k: (k or C.NO_AGENCY) for k in AG_KEYS}

NB = [d for d in deals if d["pipe"] == "NewBiz"]
DEF = [d for d in deals if d["pipe"] == "Отложенный спрос"]
work = [d for d in NB if d["grp"] == "work"]
targets = [d for d in deals if d["target"]]
stale = [d for d in work if d["idle"] >= C.STALE_DAYS]
gen = datetime.fromisoformat(S["generated_at"]).astimezone(MSK).strftime("%d.%m.%Y %H:%M")

md = []
w = md.append


def stage_table(arr, pid, groups, skip_empty=False):
    """Этап × агентство: число сделок; последняя колонка — бюджет."""
    w("| Этап | Всего | " + " | ".join(cell(AG[a]) for a in AG_KEYS) + " | Бюджет, млн ₽ |")
    w("|---|---:|" + "---:|" * len(AG_KEYS) + "---:|")
    tot = Counter()
    for sid, name in S["stages"][str(pid)]:
        if group(pid, sid, name) not in groups:
            continue
        ds = [d for d in arr if d["stage"] == name]
        if not ds and (skip_empty or name == "Неразобранное"):
            continue
        c = Counter(d["ag"] for d in ds)
        b = sum(d["budget"] for d in ds)
        tot.update(c)
        tot["_b"] += b
        w(f"| {name} | **{len(ds)}** | " + " | ".join(str(c[a] or "") for a in AG_KEYS) + f" | {mln(b)} |")
    w(f"| **Итого** | **{sum(tot[a] for a in AG_KEYS)}** | "
      + " | ".join(f"**{tot[a]}**" for a in AG_KEYS) + f" | **{mln(tot['_b'])}** |")


def deal_row(d, extra=""):
    t = " ⚑" if d["target"] else ""
    return (f"| [{cell(d['name'])}]({AMO}{d['id']}){t} | {cell(AG[d['ag']])} | {cell(d['resp'])} | "
            f"{rub(d['budget']) if d['budget'] else ''} | {day(d['since'])} | {d['idle']} |{extra}")


w("# NewBiz и «Отложенный спрос»: что сейчас в работе")
w("")
w(f"Данные amoCRM на **{gen} МСК**. Отчёт обновляется сам каждый день. "
  f"[Интерактивная страница](https://mtarlykova-dev.github.io/rore-report-conf2026/newbiz.html) — "
  "с фильтрами по агентству, этапу, ответственному и поиском.")
w("")
w(f"- **В работе в NewBiz — {len(work)}**, бюджет {mln(sum(d['budget'] for d in work))} млн ₽ "
  f"(бюджет указан в {sum(1 for d in work if d['budget'])} из них).")
w(f"- С итогом, но ещё не закрыты (этапы «Выигрыш тендера» и «Отказ»): "
  f"**{sum(1 for d in NB if d['grp'] == 'result')}**. Закрыты: контракт — "
  f"**{sum(1 for d in NB if d['grp'] == 'won')}**, проигрыш — **{sum(1 for d in NB if d['grp'] == 'lost')}**.")
w(f"- **В «Отложенном спросе» — {len(DEF)}.**")
tf = S["target_field"]
w(f"- **Плановых таргетов 2027 — {len(targets)}** (раздел 1)" + ("" if tf["id"] else " — поле-флажок в amoCRM не найдено") + ".")
w(f"- Сделок в работе без агентства — **{sum(1 for d in work if not d['ag'])}**; "
  f"без изменений больше {C.STALE_DAYS} дней — **{len(stale)}** (кандидаты в «Отложенный спрос»).")
w("")
w("## 1. Плановые таргеты 2027")
w("")
w(f"Сделки с флажком «{tf['name'] or C.F_TARGET_NAME}» — ключевые клиенты, которых хотим получить в 2027 году. "
  "Входящие тендеры и брифы (сделки «… 2027» без флажка) сюда не входят.")
w("")
if targets:
    t_work = [d for d in targets if d["grp"] == "work"]
    tb = sum(d["budget"] for d in t_work)
    w(f"Всего **{len(targets)}**: в работе **{len(t_work)}**, с итогом **{len(targets) - len(t_work)}**. "
      + (f"Бюджет в работе — {mln(tb)} млн ₽." if tb else "Бюджет у таргетов в работе не указан."))
    w("")
    w("**По агентствам:** " + ", ".join(f"{AG[a]} — {n}" for a in AG_KEYS
                                         if (n := sum(1 for d in targets if d["ag"] == a))) + ".")
    w("")
    for pid, pname in C.PIPELINES.items():
        tp = [d for d in targets if d["pipe"] == pname]
        if tp:
            w(f"**{pname}**")
            w("")
            stage_table(tp, pid, {"work", "result", "won", "lost"}, skip_empty=True)
            w("")
    w("| Сделка | Агентство | Ответственный | Бюджет, ₽ | На этапе с | Дней без изменений | Воронка / этап |")
    w("|---|---|---|---:|---|---:|---|")
    for d in targets:
        w(deal_row(d, f" {d['pipe']} / {d['stage']} |"))
else:
    w("Флажок пока не стоит ни у одной сделки.")
w("")
w("## 2. NewBiz: сделки в работе по этапам и агентствам")
w("")
stage_table(NB, C.NB_PIPELINE_ID, {"work"})
w("")
w("## 3. NewBiz: итоги")
w("")
stage_table(NB, C.NB_PIPELINE_ID, {"result", "won", "lost"})
w("")
w("«Выигрыш тендера» и «Отказ» — этапы с известным итогом, которые ещё не переведены в «Контракт заключен» / "
  "«Проигрыш». По плану встречи их нужно передвинуть на актуальные этапы.")
w("")
w("## 4. «Отложенный спрос» по этапам")
w("")
if DEF:
    stage_table(DEF, C.DEF_PIPELINE_ID, {"work", "result", "won", "lost"})
else:
    w("Сделок пока нет: неактивные сделки ещё не переносили.")
w("")
w("## 5. Ответственные: сделки в работе")
w("")
by_resp = defaultdict(list)
for d in work:
    by_resp[d["resp"]].append(d)
stage_names = [n for _, n in S["stages"][str(C.NB_PIPELINE_ID)] if any(d["stage"] == n for d in work)]
w("| Ответственный | Всего | " + " | ".join(stage_names) + " |")
w("|---|---:|" + "---:|" * len(stage_names))
for r, ds in sorted(by_resp.items(), key=lambda x: -len(x[1])):
    c = Counter(d["stage"] for d in ds)
    w(f"| {cell(r)} | **{len(ds)}** | " + " | ".join(str(c[s] or "") for s in stage_names) + " |")
w("")
w("## 6. Сделки в работе")
w("")
w("⚑ — плановый таргет 2027. «Дней без изменений» — с последнего изменения сделки в amoCRM.")
for name in stage_names:
    ds = [d for d in work if d["stage"] == name]
    w("")
    w(f"### {name} — {len(ds)}")
    w("")
    w("| Сделка | Агентство | Ответственный | Бюджет, ₽ | На этапе с | Дней без изменений |")
    w("|---|---|---|---:|---|---:|")
    for d in ds:
        w(deal_row(d))
w("")
w("## 7. Что навести в порядке")
w("")
no_ag = [d for d in work if not d["ag"]]
w(f"**Агентство не указано — {len(no_ag)}** (в работе):")
w("")
for d in no_ag:
    w(f"- [{cell(d['name'])}]({AMO}{d['id']}) — {d['stage']}, {d['resp']}")
w("")
w(f"**Без изменений больше {C.STALE_DAYS} дней — {len(stale)}** (кандидаты в «Отложенный спрос»):")
w("")
for d in sorted(stale, key=lambda d: -d["idle"]):
    w(f"- [{cell(d['name'])}]({AMO}{d['id']}) — {d['stage']}, {d['resp']}, {d['idle']} дн.")
w("")
w("---")
w("Обновляется GitHub Actions раз в сутки и по кнопке *Run workflow* (workflow «Отчёт NewBiz»). "
  "Настройки — `scripts/newbiz/config.py`.")
(ROOT / "NEWBIZ.md").write_text("\n".join(md) + "\n", encoding="utf-8")

# ---------------------------------------------------------------- docs/newbiz.html
KEYS = ["id", "name", "pipe", "stage", "si", "grp", "ag", "resp", "budget", "target", "since", "updated", "idle"]
payload = {
    "generated": gen, "amo": AMO, "agKeys": AG_KEYS, "ag": AG, "staleDays": C.STALE_DAYS,
    "stages": {C.PIPELINES[int(p)]: [n for _, n in lst] for p, lst in S["stages"].items()},
    "targetField": tf["name"] or C.F_TARGET_NAME, "keys": KEYS,
    "deals": [[d[k] for k in KEYS] for d in deals],
}
tpl = (Path(__file__).resolve().parent / "template.html").read_text(encoding="utf-8")
data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
(ROOT / "docs").mkdir(exist_ok=True)
(ROOT / "docs" / "newbiz.html").write_text(tpl.replace("/*__DATA__*/null", data), encoding="utf-8")
print(f"OK: NewBiz {len(NB)} (в работе {len(work)}), отложенный спрос {len(DEF)}, таргетов {len(targets)}")
