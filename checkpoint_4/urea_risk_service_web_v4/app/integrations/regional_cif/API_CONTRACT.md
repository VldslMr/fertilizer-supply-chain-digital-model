# Интерфейс для Влада и команды

## Новый клиентский режим (24.12.2026)

`from checkpoint_4.aleksandr_logistics_service.current_service import forecast_current_netback`

`POST /logistics/current-netback` принимает `origin`, `destination`, опционально `request_month`, `scenario` (normal/no_red_sea), `hormuz_closed`, `inland_cost_usd_t`, `production_variable_cost_usd_t`. Не принимает ручные extra_wait_days. Пример:
```json
{"origin":"Saudi Arabia","destination":"Brazil","request_month":"2026-12","inland_cost_usd_t":10,"production_variable_cost_usd_t":100}
```
В ответе `request_month` (клиентский месяц), `effective_observation_month` (фактический месяц рыночных данных), `forecast_mode` (regional_cif_from_lisa или global_fob_proxy), `market.bdi_month`/`market.brent_month`, `quote.delay_policy`, `quote.delivery_days_estimated`, `traffic`. Для декабрьского запроса три строки январь–март 2027; поле `observation_horizon` равно 2/3/4. Lead 4 — отдельное расширение, не оригинальная модель Лизы. `fob_model` маркирует это. При regional CIF `spread_multiplier` × FOB P50 даёт `point_cif`; интервал P10/P50/P90 получен по ошибкам всей цепочки. При FOB proxy морские расходы не вычитаются. Прежние исторические и внешние вызовы ниже сохранены; для конкретного месяца live используется новый снимок.

`forecast_current_netback` использует базовый сценарный фрахт, последнюю BDI и Brent; будущие задержки сверх базовых 3 суток не прогнозируются. Возвращает ограничения и сценарные ставки автоматически. Общий FastAPI сервер пока должен включить router. 



Модуль импортируется как `from checkpoint_4.aleksandr_logistics_service.netback_service import forecast_netback, supported_routes` из корня репозитория, либо как `from netback_service import ...` из папки модуля. FastAPI не требуется для самого вычисления и не добавляется в общий сервер без согласования.

## GET: список допустимых направлений (предлагаемый /logistics/routes)

`supported_routes()` возвращает 26 уникальных комбинаций: страны на английском, порты-представители, расстояния в nm и флаги проливов. Это ограниченный справочник; другие пары отклоняются, а не угадываются.

## POST: расчёт (предлагаемый /logistics/netback)

`forecast_netback(**request)` — одна JSON-совместимая функция.

| Поле | Тип | Значение / единица |
|---|---|---|
| origin, destination | string | страна (англ.) или порт из supported_routes() |
| as_of | string ISO | месяц исходных данных YYYY-MM или YYYY-MM-01 (после публикации месячной статистики, точный срок не проверен) |
| external_prices | list/null | три записи {as_of,target_month,horizon,p10,p50,p90}; цены USD/т; если null — внутренняя CIF ML |
| price_basis, price_source | string/null | обязательны только при внешней цене: CIF или FOB, источник; внутренний режим = CIF |
| scenario | string | normal / no_red_sea |
| bdi, brent_usd_bbl | float/null | оба или ни одного; по умолчанию последняя общая наблюдаемая дата ≤ as_of; не прогноз |
| war_gulf_pct, war_red_sea_pct | float/null | % стоимости корпуса за рейс, обязательны для используемой зоны; 0 означает явную нулевую ставку |
| extra_wait_days | float | дополнительные дни ожидания |
| hormuz_closed | bool | сценарий закрытия; true блокирует соответствующие маршруты |
| cargo_insurance_usd_t | float/null | отдельная страховка груза USD/т; null означает неполную оценку доставки |
| inland_cost_usd_t | float/null | не включённые в морскую оценку расходы до порта USD/т; без них нет оценки цены у завода |
| production_variable_cost_usd_t | float/null | переменные производственные расходы USD/т, без повторного включения транспорта; только при явном inland |

Пример запроса с исторической датой (ставки условные):
```json
{"origin":"Saudi Arabia","destination":"India","as_of":"2023-09","war_gulf_pct":0.1,"cargo_insurance_usd_t":1}
```

Ответ:
- route, market, quote, warnings (справочник, исходные транспортные предпосылки, состав затрат/продолжительность, ограничения).
- forecasts: 3 строки с target_month, horizon, price_basis, p10/p50/p90 (цена до вычета), point_cif (для внутренней модели), applied_delivery_usd_t, marine_netback, point_marine_netback, plant_netback, plant_margin. Три последних сценарных словаря используют ключи p10/p50/p90. central point и эмпирический P50 не тождественны.
- status=blocked: стоимость морской доставки/сценарии netback отсутствуют; нельзя превращать null в ноль. Сама независимая CIF-цена при этом не моделирует закрытие.
- ValueError/KeyError на неподдержанные направления, неверные единицы/календарь/отсутствие свежей цены. API-команда может преобразовать в HTTP 422/404. Не замещать ошибку выдуманным прогнозом.

Исходный исторический CIF прогноз ограничен as_of=2022-01..2023-09 и требованиями к истории каждого направления. Для даты вне исторического и нового live-снимка передать внешний прогноз с реальной датой и базисом (пример формата в examples/external_fob_demo.json содержит **синтетические**, не цены Лизы). Оригинальный прогноз Лизы, если он глобальный FOB, не является CIF и не уменьшается на морской фрахт. Для FOB результат только прокси экспортной цены, не региональная цена. Для актуального CIF требуется свежая история и согласованный режим обучения после финального теста.

## Связь с частями участников

- Лиза: внешний прогноз (месяц формирования, горизонт, целевой месяц, три сценария и базис). Её фактический CP4 API-эндпоинт не подтверждён; карта полей договорная.
- Степан: модель морских расходов (hire/fuel/fees/war), физические справочники и месячные BDI/Brent; фиксированная партия 47 тыс. т.
- Влад: при наличии затрат на производство и довоз до порта получает сценарии маржи USD/т; далее умножает маржу на собственную оценку потерянных тонн. Это не готовый расчёт цены простоя, вероятности сбоя и потерянного объёма.
- Общий DB: schema.sql (предложение, проверено на SQLite). route 1:N route_variant; route 1:N regional_cif_observation; variant 1:N forecast_run; run 1:1 quote; run 1:N price_forecast и netback_forecast, связь по (run_id,horizon). plant_id намеренно без внешнего ключа до согласования общей таблицы. BDI/Brent связываются по market_month для наблюдаемого снимка. quote_json хранит детализацию и исходные вводы/предупреждения, которые могут расширяться. Предполагается сохранение полного запроса или его хеша в orchestration/logging сервиса; запись в командную БД не подключена.

## Тест и пример
```bash
python -m pip install -r requirements.txt
python example_stage4.py
python -m unittest discover -s tests -v
```
Примеры ответа в examples/netback_demo.json и examples/netback_closed.json. Полные исходные данные в data; расчёты и таблицы сравнения в reports. Код не требует сети для сценария, если архив сохранён целиком.

## Финальный адаптер (опционально)

В `api_adapter.py` есть готовый FastAPI router с указанными двумя путями. Установка `requirements-api.txt`, запуск из папки модуля: `uvicorn api_adapter:app --host 127.0.0.1 --port 8000`. Для подключения к существующему приложению: `from checkpoint_4.aleksandr_logistics_service.api_adapter import router; app.include_router(router)`. Выходы проверены локально с TestClient; общий сервис и конечные пути не изменялись. `point_plant_netback` и `point_plant_margin` возвращаются отдельно от сценарных словарей при наличии явно переданных затрат и точечного CIF. Для фактического внешнего FOB точка не выдумывается.

`python db_example.py` проверяет запись одного результата в SQLite в памяти (можно указать новый локальный файл через `--db`). Командная база не подключена. Ключи и plant_id необходимо согласовать с Владом.
