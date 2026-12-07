"""Настройки отчёта «NewBiz + Отложенный спрос». Всё, что зависит от конкретного amoCRM, — здесь."""
import os

AMO_DOMAIN = os.environ.get("AMO_DOMAIN", "roregroup.amocrm.ru")

# Воронки
NB_PIPELINE_ID = 9673226        # «NewBiz»
DEF_PIPELINE_ID = 11585178      # «Отложенный спрос»
PIPELINES = {NB_PIPELINE_ID: "NewBiz", DEF_PIPELINE_ID: "Отложенный спрос"}

# Поля сделки
F_AGENCY = 1124357              # Агентство (мультисписок)
F_TARGET_NAME = "Плановый таргет 2027"   # флажок; id ищется по названию,
F_TARGET_ALT = ["K-targets", "K-таргет", "Таргет 2027"]  # если поле переименуют

# Агентства: значение поля → сегмент отчёта. Порядок — порядок колонок.
AGENCIES = ["DARR", "ROI MEDIA", "STARTEAM"]
AGENCY_LABEL = {"DARR": "Dar", "ROI MEDIA": "Roy Media", "STARTEAM": "Startim",
                "RoRe": "RoRe Group / Media", "": "Не указано"}
AGENCY_ALIASES = {"RoRe Group": "RoRe", "RoRe Media": "RoRe"}

# Этапы, которые считаются итогом, а не работой (кроме системных 142/143)
RESULT_STAGES = {"Выигрыш тендера", "Отказ"}
WON = {142}                     # «Контракт заключен» / «Успешно реализовано»
LOST = {143}                    # «Проигрыш» / «Закрыто и не реализовано»

# Сделка в работе без изменений дольше этого — кандидат в «Отложенный спрос»
STALE_DAYS = 90
