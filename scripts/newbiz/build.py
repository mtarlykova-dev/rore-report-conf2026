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


def num(cf, fid):
    v = (cf.get(str(fid)) or [None])[0]
    try:
        return float(v) if v not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def lead_of(cf):
    for fid in C.F_LEAD:
        v = (cf.get(str(fid)) or [None])[0]
        if v and str(v).strip():
            return " ".join(str(v).split())
    return ""


def bln(x):
    """Сумма в человеческом виде: 1,2 млрд / 340 млн / 0."""
    if not x:
        return "0"
    if x >= 1e9:
        return f"{x / 1e9:,.2f} млрд".replace(".", ",")
    return f"{x / 1e6:,.0f} млн".replace(",", " ") if x >= 1e7 else f"{x / 1e6:,.1f} млн".replace(".", ",")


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


NB_PID, DEF_PID = C.NB_PIPELINE_ID, C.DEF_PIPELINE_ID
NB_NAMES = {sid: n for sid, n in S["stages"][str(NB_PID)]}
NB_LIST = [n for _, n in S["stages"][str(NB_PID)]]
FI = {n: i for i, n in enumerate(C.FUNNEL)}
OUT_MAX = FI[C.OUTBOUND_LAST_STAGE]


def analyze(l):
    """Путь сделки по этапам NewBiz из истории смен этапа.

    entry — когда сделка появилась в NewBiz; segs — [этап, начало, конец|None];
    first — первый заход на каждый этап воронки; mx — дальний этап воронки (индекс FUNNEL);
    out — work / won / lost / deferred; res — дата итога; start — этап, с которого начала.
    """
    h = l.get("history") or []
    path = []
    if h and h[0][1]:
        path.append((l["created_at"], h[0][1], h[0][2]))
    path += [(e[0], e[3], e[4]) for e in h]
    if not path:
        path = [(l["created_at"], l["pipeline_id"], l["status_id"])]
    segs = []
    for i, (ts, p, sid) in enumerate(path):
        if p == NB_PID and sid in NB_NAMES:
            segs.append([NB_NAMES[sid], ts, path[i + 1][0] if i + 1 < len(path) else None])
    entry = segs[0][1] if segs else l["created_at"]
    first = {}
    for n, ts, _ in segs:
        first.setdefault(n, ts)
    mx = max((FI[n] for n in first if n in FI), default=-1)
    cur = NB_NAMES.get(l["status_id"]) if l["pipeline_id"] == NB_PID else None
    res = None
    if l["pipeline_id"] == DEF_PID:
        out = "deferred"
        res = next((ts for ts, p, _ in reversed(path) if p == DEF_PID and ts > entry), None)
    elif cur in C.WIN_STAGES:
        out, res = "won", min(first[n] for n in C.WIN_STAGES if n in first)
    elif cur in C.LOSS_STAGES:
        out, res = "lost", (segs[-1][1] if segs else l["created_at"])
    else:
        out = "work"
    start = segs[0][0] if segs else None
    return {"nb": bool(segs), "entry": entry, "segs": segs, "first": first, "mx": mx, "out": out, "res": res,
            "start": start, "since": path[-1][0],
            "kind": ("out" if FI[start] <= OUT_MAX else "in") if start in FI else "unk"}


deals = []
for l in S["leads"]:
    pid, sid = l["pipeline_id"], l["status_id"]
    idx, stage = stage_order.get((pid, sid), (99, str(sid)))
    comp = [S["companies"].get(str(c)) for c in l["companies"]]
    deals.append({
        "id": l["id"], "name": l["name"], "pipe": C.PIPELINES[pid], "stage": stage, "si": idx,
        "grp": group(pid, sid, stage), "ag": agency(l["cf"]),
        "resp": S["users"].get(str(l["responsible_user_id"]), str(l["responsible_user_id"])),
        "budget": l["price"], "billing": num(l["cf"], C.F_BILLING), "lead": lead_of(l["cf"]),
        "target": is_target(l["cf"]), "company": ", ".join(c for c in comp if c),
        "created": l["created_at"], "updated": l["updated_at"],
        **analyze(l),
    })
    deals[-1]["idle"] = int((NOW - deals[-1]["since"]) // DAY)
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

# ---------------------------------------------------------------- конверсии, цикл, срезы
A = [d for d in deals if d["nb"]]   # все, кто был в NewBiz (включая перенесённых в «Отложенный спрос»)
KIND = {"out": "Зашли сами (появились на этапах по «Прогрев» включительно)", "in": "Сразу тендер / бриф (с «Подготовки к тендеру» и дальше)",
        "unk": "Появились в «Неразобранном» или сразу с итогом"}
OUT_NAMES = {"work": "В работе", "won": "Выиграли", "lost": "Отказ / проигрыш", "deferred": "Отложенный спрос"}


def med(xs):
    xs = sorted(xs)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def dd(x):
    return "—" if x is None else f"{x:.0f}"


def pc(a, b):
    return f"{a / b * 100:.0f}%" if b else "—"


def outcome_row(ds):
    c = Counter(d["out"] for d in ds)
    won = [d for d in ds if d["out"] == "won"]
    lost = [d for d in ds if d["out"] == "lost"]
    return (len(ds), c["work"], c["won"], c["lost"], c["deferred"], pc(c["won"], c["won"] + c["lost"]),
            dd(med([(d["res"] - d["entry"]) / DAY for d in won])), dd(med([(d["res"] - d["entry"]) / DAY for d in lost])))


def period(ts, q=True):
    t = datetime.fromtimestamp(ts, MSK)
    return f"{t.year} Q{(t.month - 1) // 3 + 1}" if q else t.strftime("%Y-%m")



# ---------------------------------------------------------------- деньги, прогноз, отложенный спрос
FUNNEL_WORK = [n for n in C.FUNNEL if n not in C.WIN_STAGES]
# Вероятность выигрыша с этапа — по истории закрытых сделок: среди дошедших до этапа и получивших
# итог (выиграли / отказ или проигрыш) доля выигравших. Перенесённые в «Отложенный спрос» не учитываются.
PROB = {}
for k, n in enumerate(C.FUNNEL):
    closed = [d for d in A if d["mx"] >= k and d["out"] in ("won", "lost")]
    PROB[n] = (sum(d["out"] == "won" for d in closed) / len(closed), len(closed)) if len(closed) >= 5 else (None, len(closed))
for d in deals:
    p_ = PROB.get(d["stage"], (None, 0))[0] if d["grp"] == "work" else None
    d["prob"] = p_
    d["wbill"] = d["billing"] * p_ if p_ is not None else 0

# Переносы NewBiz → «Отложенный спрос» (из истории смен воронки)
NAME_BY_ID = {l["id"]: l for l in S["leads"]}
DEFER_MOVES = []   # [id, ts, этап NewBiz, откуда ушла]
for l in S["leads"]:
    for ts, bp, bs, ap, as_ in l.get("history") or []:
        if bp == NB_PID and ap == DEF_PID:
            DEFER_MOVES.append([l["id"], ts, NB_NAMES.get(bs, str(bs))])
DEFER_MOVES.sort(key=lambda x: x[1])
DBY = {d["id"]: d for d in deals}


def money_by_stage(arr):
    """[(этап, сделок, биллинг, с биллингом, revenue, с revenue, взвешенный биллинг, вероятность)] по рабочим этапам."""
    out = []
    for n in [n for n in NB_LIST if n not in C.RESULT_STAGES and n not in C.WIN_STAGES and n not in C.LOSS_STAGES]:
        ds = [d for d in arr if d["stage"] == n and d["grp"] == "work" and d["pipe"] == "NewBiz"]
        if not ds and n == "Неразобранное":
            continue
        out.append((n, len(ds), sum(d["billing"] for d in ds), sum(1 for d in ds if d["billing"]),
                    sum(d["budget"] for d in ds), sum(1 for d in ds if d["budget"]),
                    sum(d["wbill"] for d in ds), PROB.get(n, (None, 0))[0]))
    return out


def money_table(arr):
    rows = money_by_stage(arr)
    w("| Этап | Сделок | Биллинг, ₽ | заполнен | Revenue, ₽ | заполнен | Шанс выигрыша | Биллинг × шанс, ₽ |")
    w("|---|---:|---:|---:|---:|---:|---:|---:|")
    T = [0] * 6
    for n, c, b, bc, r, rc, wb, p_ in rows:
        w(f"| {n} | {c} | {bln(b)} | {bc}/{c} | {bln(r)} | {rc}/{c} | {pc(p_, 1) if p_ is not None else '—'} | {bln(wb)} |")
        for i, v in enumerate((c, b, bc, r, rc, wb)):
            T[i] += v
    w(f"| **Весь пайплайн** | **{T[0]}** | **{bln(T[1])}** | {T[2]}/{T[0]} | **{bln(T[3])}** | {T[4]}/{T[0]} | | **{bln(T[5])}** |")


ON_STAGE = {"Неразобранное": "в неразобранном", "Исследование": "на исследовании", "Таргет": "на таргете",
            "Первый контакт": "на первом контакте", "Встреча назначена": "на встрече", "Прогрев": "на прогреве",
            "Подготовка к тендеру": "в подготовке к тендеру", "Участие в тендере": "в тендере"}


def pipeline_phrase(arr, who):
    rows = [r for r in money_by_stage(arr) if r[1]]
    tot = sum(r[2] for r in rows)
    parts = ", ".join(f"{ON_STAGE.get(n, '«' + n + '»')} — {bln(b)}" for n, c, b, *_ in rows if b)
    nob = sum(r[1] - r[3] for r in rows)
    return (f"В пайплайне {who} **{bln(tot)} ₽ биллинга** в {sum(r[1] for r in rows)} сделках: {parts or 'биллинг не заполнен'}."
            + (f" Сделок без биллинга — {nob}, они в сумму не попали." if nob else ""))


def full_cycle(ds):
    xs = sorted((d["res"] - d["entry"]) / DAY for d in ds if d["out"] == "won" and d["res"] and d["res"] > d["entry"])
    if not xs:
        return None
    q = lambda f: xs[min(len(xs) - 1, int(f * (len(xs) - 1) + 0.5))]
    return {"n": len(xs), "med": med(xs), "p25": q(.25), "p75": q(.75), "avg": sum(xs) / len(xs)}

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
w(f"Данные amoCRM на **{gen} МСК**. Отчёт обновляется сам каждый час в рабочее время. "
  f"[Интерактивная страница](https://mtarlykova-dev.github.io/rore-report-conf2026/newbiz.html) — "
  "с фильтрами по агентству, этапу, ответственному и поиском, вкладка [DARR](https://mtarlykova-dev.github.io/rore-report-conf2026/newbiz.html#darr).")
w("")
w("> " + pipeline_phrase(deals, "NewBiz"))
w("")
w(f"- **В работе в NewBiz — {len(work)}**, бюджет {mln(sum(d['budget'] for d in work))} млн ₽ "
  f"(бюджет указан в {sum(1 for d in work if d['budget'])} из них).")
w(f"- С итогом, но ещё не закрыты (этапы «Выигрыш тендера» и «Отказ»): "
  f"**{sum(1 for d in NB if d['grp'] == 'result')}**. Закрыты: контракт — "
  f"**{sum(1 for d in NB if d['grp'] == 'won')}**, проигрыш — **{sum(1 for d in NB if d['grp'] == 'lost')}**.")
w(f"- **В «Отложенном спросе» — {len(DEF)}.**")
tf = S["target_field"]
w(f"- **Плановых таргетов 2027 — {len(targets)}** (раздел «Плановые таргеты 2027»)" + ("" if tf["id"] else " — поле-флажок в amoCRM не найдено") + ".")
w(f"- Сделок в работе без агентства — **{sum(1 for d in work if not d['ag'])}**; "
  f"без движения по этапам {C.STALE_DAYS}+ дней — **{len(stale)}** (должны уйти в «Отложенный спрос»).")
w(f"- Ушло в «Отложенный спрос» за 30 дней — **{sum(1 for m in DEFER_MOVES if NOW - m[1] <= 30 * DAY)}**, "
  f"за 90 дней — **{sum(1 for m in DEFER_MOVES if NOW - m[1] <= 90 * DAY)}**.")
w("")

# ---------------------------------------------------------------- DARR
FA = C.FOCUS_AGENCY
FD = [d for d in deals if d["ag"] == FA]
FW = [d for d in FD if d["grp"] == "work" and d["pipe"] == "NewBiz"]
w(f"## {FA}")
w("")
w("> " + pipeline_phrase(FD, FA))
w("")
w(f"Сделки с «{FA}» в поле «Агентство». Шанс выигрыша — доля выигранных среди закрытых сделок NewBiz, дошедших до этапа "
  "(по всей воронке, по истории). «Биллинг × шанс» — ожидаемый биллинг, грубый прогноз.")
w("")
money_table(FD)
w("")
fc = full_cycle([d for d in A if d["ag"] == FA])
fc_all = full_cycle(A)
if fc:
    w(f"**Полный цикл {FA}** — от появления в NewBiz до выигрыша: медиана **{dd(fc['med'])} дн.**, "
      f"у половины сделок от {dd(fc['p25'])} до {dd(fc['p75'])} дн. (выигранных: {fc['n']}). "
      + (f"По всей воронке — медиана {dd(fc_all['med'])} дн." if fc_all else ""))
    w("")
w(f"### {FA}: кто лидирует сделки в работе")
w("")
w("Лид — поле «Питч-лид», если пусто — «Лид проекта» или «Питч лидер». Ответственный — ответственный в amoCRM.")
w("")
w(f"| Лид | Сделок | Биллинг, ₽ | Revenue, ₽ | Без движения {C.STALE_DAYS}+ дн. | Ответственные |")
w("|---|---:|---:|---:|---:|---|")
byl = defaultdict(list)
for d in FW:
    byl[d["lead"] or C.NO_LEAD].append(d)
for k, ds in sorted(byl.items(), key=lambda x: (x[0] == C.NO_LEAD, -sum(d["billing"] for d in x[1]))):
    rs = ", ".join(f"{r} ({n})" for r, n in Counter(d["resp"] for d in ds).most_common())
    w(f"| {cell(k)} | {len(ds)} | {bln(sum(d['billing'] for d in ds))} | {bln(sum(d['budget'] for d in ds))} | "
      f"{sum(d['idle'] >= C.STALE_DAYS for d in ds)} | {cell(rs)} |")
w("")
w(f"### {FA}: сделки в работе")
w("")
w(f"| Сделка | Этап | Лид | Ответственный | Биллинг, ₽ | Revenue, ₽ | Дней без движения |")
w("|---|---|---|---|---:|---:|---:|")
for d in sorted(FW, key=lambda d: (d["si"], -d["billing"])):
    w(f"| [{cell(d['name'])}]({AMO}{d['id']}){' ⚑' if d['target'] else ''} | {d['stage']} | {cell(d['lead'] or '—')} | "
      f"{cell(d['resp'])} | {rub(d['billing']) if d['billing'] else ''} | {rub(d['budget']) if d['budget'] else ''} | "
      f"{d['idle']}{' ⚠' if d['idle'] >= C.STALE_DAYS else ''} |")
w("")

# ---------------------------------------------------------------- деньги и отложенный спрос по всей воронке
w("## Деньги по этапам: вся воронка NewBiz")
w("")
money_table(deals)
w("")
w("## Отложенный спрос: сколько туда уходит")
w("")
w("Переносы из NewBiz в «Отложенный спрос» по датам перехода (из истории amoCRM).")
w("")
mon = defaultdict(Counter)
for lid, ts, frm in DEFER_MOVES:
    d = DBY.get(lid)
    mon[period(ts, False)]["all"] += 1
    if d and d["ag"] == FA:
        mon[period(ts, False)]["f"] += 1
w(f"| Месяц | Ушло в отложенный спрос | из них {FA} |")
w("|---|---:|---:|")
for m in sorted(mon)[-12:]:
    w(f"| {m} | {mon[m]['all']} | {mon[m]['f']} |")
w("")
w("| С какого этапа ушли | Сделок | из них " + FA + " |")
w("|---|---:|---:|")
for st, n in Counter(m[2] for m in DEFER_MOVES).most_common():
    w(f"| {st} | {n} | {sum(1 for m in DEFER_MOVES if m[2] == st and DBY.get(m[0], {}).get('ag') == FA)} |")
w("")
w("## Плановые таргеты 2027")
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
    w("| Сделка | Агентство | Ответственный | Бюджет, ₽ | На этапе с | Дней без движения | Воронка / этап |")
    w("|---|---|---|---:|---|---:|---|")
    for d in targets:
        w(deal_row(d, f" {d['pipe']} / {d['stage']} |"))
else:
    w("Флажок пока не стоит ни у одной сделки.")
w("")
w("## NewBiz: сделки в работе по этапам и агентствам")
w("")
stage_table(NB, C.NB_PIPELINE_ID, {"work"})
w("")
w("## NewBiz: итоги")
w("")
stage_table(NB, C.NB_PIPELINE_ID, {"result", "won", "lost"})
w("")
w("«Выигрыш тендера» и «Отказ» — этапы с известным итогом, которые ещё не переведены в «Контракт заключен» / "
  "«Проигрыш». По плану встречи их нужно передвинуть на актуальные этапы.")
w("")
w("## «Отложенный спрос» по этапам")
w("")
if DEF:
    stage_table(DEF, C.DEF_PIPELINE_ID, {"work", "result", "won", "lost"})
else:
    w("Сделок пока нет: неактивные сделки ещё не переносили.")
w("")
w("## Конверсии")
w("")
w(f"Все сделки, которые были в NewBiz: **{len(A)}** (вместе с перенесёнными в «Отложенный спрос»). "
  "«Дошли до этапа» — были на нём или на любом более позднем: входящий тендер, заведённый сразу на «Участие в тендере», "
  "считается прошедшим ранние этапы. Даты — из истории смен этапов в amoCRM.")
w("")
w("| Этап | Дошли | % от всех | % от предыдущего | Медиана дней от появления в NewBiz |")
w("|---|---:|---:|---:|---:|")
prev = len(A)
for k, n in enumerate(C.FUNNEL):
    r = sum(1 for d in A if d["mx"] >= k)
    moved = [(d["first"][n] - d["entry"]) / DAY for d in A if n in d["first"] and d["first"][n] > d["entry"]]
    w(f"| {n} | {r} | {pc(r, len(A))} | {pc(r, prev)} | {dd(med(moved))}" + (f" (n={len(moved)})" if moved else "") + " |")
    prev = r
w("")
won_n, lost_n = sum(d["out"] == "won" for d in A), sum(d["out"] == "lost" for d in A)
w(f"**Win rate** (выиграли / (выиграли + отказ или проигрыш)): **{pc(won_n, won_n + lost_n)}** — "
  f"{won_n} из {won_n + lost_n} сделок с итогом. «Выиграли» — «Выигрыш тендера» или «Контракт заключен».")
w("")
w("| Срез | Сделок | В работе | Выиграли | Отказ / проигрыш | Отложены | Win rate | Дней до выигрыша (медиана) | Дней до отказа (медиана) |")
w("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
w("| **Все** | " + " | ".join(map(str, outcome_row(A))) + " |")
for k in ("out", "in", "unk"):
    ds = [d for d in A if d["kind"] == k]
    if ds:
        w(f"| {KIND[k]} | " + " | ".join(map(str, outcome_row(ds))) + " |")
for a in AG_KEYS:
    ds = [d for d in A if d["ag"] == a]
    if ds:
        w(f"| Агентство: {cell(AG[a])} | " + " | ".join(map(str, outcome_row(ds))) + " |")
ds = [d for d in A if d["target"]]
if ds:
    w("| Плановые таргеты 2027 | " + " | ".join(map(str, outcome_row(ds))) + " |")
w("")
w("## Цикл сделки")
w("")
w("Сколько дней сделки проводят на каждом этапе. «Прошли этап» — сделка на нём была и ушла дальше или в итог; "
  "«сейчас на этапе» — сколько дней сделки в работе уже на нём стоят.")
w("")
w("| Этап | Прошли этап: медиана дней | среднее | сделок | Сейчас на этапе: медиана дней | сделок |")
w("|---|---:|---:|---:|---:|---:|")
for n in [n for n in C.FUNNEL if n not in C.WIN_STAGES]:
    done = [(e - b) / DAY for d in A for sn, b, e in d["segs"] if sn == n and e]
    now_ = [(NOW - b) / DAY for d in A if d["out"] == "work" for sn, b, e in d["segs"] if sn == n and not e]
    w(f"| {n} | {dd(med(done))} | {dd(sum(done) / len(done)) if done else '—'} | {len(done)} | {dd(med(now_))} | {len(now_)} |")
w("")
cyc_w = [(d["res"] - d["entry"]) / DAY for d in A if d["out"] == "won"]
cyc_l = [(d["res"] - d["entry"]) / DAY for d in A if d["out"] == "lost"]
w(f"От появления в NewBiz до выигрыша — медиана **{dd(med(cyc_w))} дн.** ({len(cyc_w)} сделок), "
  f"до отказа или проигрыша — **{dd(med(cyc_l))} дн.** ({len(cyc_l)}). "
  "Сделки, заведённые сразу с итогом, дают 0 дней.")
w("")
w("## Срезы по датам")
w("")
w("### По кварталу появления в NewBiz")
w("")
w("| Квартал | Новых | Дошли до «Первого контакта» | до «Участия в тендере» | В работе | Выиграли | Отказ / проигрыш | Отложены | Win rate |")
w("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
coh = defaultdict(list)
for d in A:
    coh[period(d["entry"])].append(d)
for per in sorted(coh):
    ds = coh[per]
    c = Counter(d["out"] for d in ds)
    r1 = sum(d["mx"] >= FI["Первый контакт"] for d in ds)
    r2 = sum(d["mx"] >= FI["Участие в тендере"] for d in ds)
    w(f"| {per} | {len(ds)} | {r1} ({pc(r1, len(ds))}) | {r2} ({pc(r2, len(ds))}) | {c['work']} | {c['won']} | "
      f"{c['lost']} | {c['deferred']} | {pc(c['won'], c['won'] + c['lost'])} |")
w("")
w("### Движение по месяцам (последние 12)")
w("")
w("Что происходило в каждом месяце по датам переходов: сколько сделок появилось, сколько сдвинулось вперёд по воронке, "
  "сколько выиграли и сколько ушло в отказ / проигрыш.")
w("")
w("| Месяц | Новых | Шагов вперёд | Выиграли | Отказ / проигрыш |")
w("|---|---:|---:|---:|---:|")
act = defaultdict(Counter)
for d in A:
    act[period(d["entry"], False)]["new"] += 1
    for (pn, _, _), (n, b, _) in zip(d["segs"], d["segs"][1:]):
        m = period(b, False)
        if n in FI and pn in FI and FI[n] > FI[pn]:
            act[m]["fwd"] += 1
    if d["out"] in ("won", "lost"):
        act[period(d["res"], False)][d["out"]] += 1
for m in sorted(act)[-12:]:
    c = act[m]
    w(f"| {m} | {c['new']} | {c['fwd']} | {c['won']} | {c['lost']} |")
w("")
w("## Ответственные: сделки в работе")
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
w("## Сделки в работе")
w("")
w("⚑ — плановый таргет 2027. «Дней без движения» — с последнего изменения сделки в amoCRM.")
for name in stage_names:
    ds = [d for d in work if d["stage"] == name]
    w("")
    w(f"### {name} — {len(ds)}")
    w("")
    w("| Сделка | Агентство | Ответственный | Бюджет, ₽ | На этапе с | Дней без движения |")
    w("|---|---|---|---:|---|---:|")
    for d in ds:
        w(deal_row(d))
w("")
w("## Что навести в порядке")
w("")
no_ag = [d for d in work if not d["ag"]]
w(f"**Агентство не указано — {len(no_ag)}** (в работе):")
w("")
for d in no_ag:
    w(f"- [{cell(d['name'])}]({AMO}{d['id']}) — {d['stage']}, {d['resp']}")
w("")
w(f"**Без движения по этапам {C.STALE_DAYS}+ дней — {len(stale)}** (кандидаты в «Отложенный спрос»):")
w("")
for d in sorted(stale, key=lambda d: -d["idle"]):
    w(f"- [{cell(d['name'])}]({AMO}{d['id']}) — {d['stage']}, {d['resp']}, {d['idle']} дн.")
w("")
w("---")
w("Обновляется GitHub Actions каждый час в рабочее время и по кнопке *Run workflow* (workflow «Отчёт NewBiz»). "
  "Настройки — `scripts/newbiz/config.py`.")
(ROOT / "NEWBIZ.md").write_text("\n".join(md) + "\n", encoding="utf-8")

# ---------------------------------------------------------------- docs/newbiz.html
KEYS = ["id", "name", "pipe", "stage", "si", "grp", "ag", "resp", "budget", "target", "since", "updated", "idle",
        "billing", "lead", "prob", "wbill"]
payload = {
    "generated": gen, "amo": AMO, "agKeys": AG_KEYS, "ag": AG, "staleDays": C.STALE_DAYS,
    "stages": {C.PIPELINES[int(p)]: [n for _, n in lst] for p, lst in S["stages"].items()},
    "targetField": tf["name"] or C.F_TARGET_NAME, "keys": KEYS,
    "deals": [[d[k] for k in KEYS] for d in deals],
    "funnel": C.FUNNEL, "win": sorted(C.WIN_STAGES), "loss": sorted(C.LOSS_STAGES), "nbStages": NB_LIST,
    "kindNames": KIND, "now": NOW, "focus": C.FOCUS_AGENCY, "noLead": C.NO_LEAD,
    "prob": {n: [p_, c] for n, (p_, c) in PROB.items()},
    "workStages": [r[0] for r in money_by_stage([])],
    "deferMoves": DEFER_MOVES,   # [id сделки, дата, с какого этапа NewBiz]
    "repo": "mtarlykova-dev/rore-report-conf2026",
    # аналитика пути: id → [entry, out, res, mx, kind, first[по FUNNEL], segs[[idx этапа NB, начало, конец]]]
    "path": {d["id"]: [d["entry"], d["out"], d["res"], d["mx"], d["kind"],
                       [d["first"].get(n) for n in C.FUNNEL],
                       [[NB_LIST.index(n), b, e] for n, b, e in d["segs"]]] for d in A},
}
tpl = (Path(__file__).resolve().parent / "template.html").read_text(encoding="utf-8")
data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
(ROOT / "docs").mkdir(exist_ok=True)
(ROOT / "docs" / "newbiz.html").write_text(tpl.replace("/*__DATA__*/null", data), encoding="utf-8")
print(f"OK: NewBiz {len(NB)} (в работе {len(work)}), отложенный спрос {len(DEF)}, таргетов {len(targets)}")
