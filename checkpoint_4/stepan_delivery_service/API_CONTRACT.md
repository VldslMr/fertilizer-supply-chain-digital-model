# API, интеграция и общая БД — Степан Минаков

## Один FastAPI app

В существующем общем `main.py` (когда будет добавлен) после создания `app`:

```python
from checkpoint_4.stepan_delivery_service.api_adapter import router as delivery_router
from checkpoint_4.aleksandr_logistics_service.api_adapter import router as netback_router
app.include_router(delivery_router)
app.include_router(netback_router)
```

Не импортировать оба демонстрационных `app` и не менять `/forward`. Снимок main: `5a3943bb12b890def49c3295c24aeac9b250fc29`, PR #2. В дереве main пока нет общего CP4 FastAPI приложения; Влад имеет Streamlit-прототип в checkpoint_3. `/logistics/routes` остаётся у Саши, `/logistics/delivery-routes` — у Степана. Саша не изменён этим PR.

## Клиентский сценарий

1. GET `/logistics/origins?scenario=normal`; показывать `port_name`, хранить `port_id`.
2. После выбора отправления GET `/logistics/destinations?origin_port_id=...&scenario=normal`.
3. Передать только выбранное доступное назначение. При смене отправления/сценария сбрасывать назначение и расчёт.
4. Пользователь вводит массу в метрических тоннах. Виджет показывает допустимый диапазон. Запрос POST `/logistics/estimate-ml`.
5. Вывести срок (сутки), расстояние (nm), USD/т и USD за партию, метод, период, ограничения. Не маскировать fallback как ML; запретить произвольную пару.

| Вход | Тип | Единицы / значения |
|---|---|---|
| `origin_port_id`, `dest_port_id` | string | внутренние ID; направленная пара |
| `cargo_t` | number | метрические тонны, 10 000–около 69 285,7 |
| `scenario` | string | `normal` (default), `no_red_sea` |
| `estimate_month` | string | `2026-12` только; формат YYYY-MM |

| Выход | Единицы / смысл |
|---|---|
| `route_id` | внутренний ID сценарного варианта |
| `distance_nm` | морские мили |
| `delivery_days`, `time_breakdown` | календарные сутки и компоненты |
| `estimated_cost_usd` | USD за груз |
| `estimated_cost_usd_per_t` | USD / метрическую т |
| `cost_basis` | `monthly_country_pair_customs_transport_charge_proxy`, `experimental_annual_hs3102_adjusted_country_pair_proxy` либо `engineering_historical_rate_snapshot` |
| `cost_reference_month` | 2026-12 или 2026-Q1 |
| `statistical_estimate` | объект/null, метод, scope, USD/т, USD, покрытие |
| `physical_estimate` | инженерная оценка отдельно, класс судна, состав расходов, исторический снимок ставок |
| `historical_argus_benchmark` | null в публичной версии; отдельный исторический ориентир в полном исследовательском архиве |
| `warnings` | обязательные оговорки |

Не суммировать статистическую и физическую цену: это две альтернативные оценки. Округление USD/т в ответе до 2 знаков, total рассчитан по неокруглённой ставке. Не смешивать валюты. Сценарий `no_red_sea` не моделирует фактическую блокировку Ормуза.

## Саша — региональная CIF и netback

Текущий `forecast_netback(origin, destination, as_of, ...)` вызывает собственный `quote_route` из `logistics_service.py`; тот использует CP2 физический `freight.py`, BDI/Brent, 47 000 т Supramax, страховки и ограничения проливов. Его `/logistics/routes` возвращает 26 пар стран/портов, наша модель имеет 33; точные пары представлены в `data/reference/sasha_route_crosswalk.csv`: 12 общих, 14 только у Саши, 21 только у Степана. Даже общие пары имеют немного разные дистанции. Пример Qatar→India у Саши есть, у Степана нет; Qatar→Brazil есть у обоих. Не подменять несовпадающий порт соседним автоматически.

Сейчас — два самостоятельных расчёта с различными областями применимости. Для исторического as_of 2022–2023, моделирования Ормуза, BDI/Brent, ручной страховки и ожидания сохранить существующую функцию Саши. Для нового клиентского расчёта в 2026-12 — `estimate_delivery`. В дальнейшем согласовать с Сашей явное добавление аргумента `delivery_override_usd_t` вместе с датой/составом/методом и использовать только на точных совпадениях, нормальном сценарии и совместимом базисе. Такое поле пока НЕ реализовано и не является параметром текущего API. IF CIF: вычесть совместимую стоимость морской доставки из CIF один раз. IF FOB: фрахт не вычитать; прогноз Лизы глобальный и не эквивалентен заводскому FOB. Для закрытого маршрута возвращать null/blocked, а не ноль. Снимок 2026-12 нельзя использовать при обучении или проверке CIF 2022–2023. Не добавлять страховку второй раз к неизвестному составу таможенной транспортной цели.

## Лиза — цена и энергия

`forecast_price(prices, as_of, horizons)` из `checkpoint_4/elizaveta_price_service/price_service.py`, предлагает GET `/price/forecast`. Возвращает `as_of`, `target_month`, `horizon`, P10/P50/P90 в USD/т, базис FOB согласно README, а `gas_price` — USD/MMBtu. `target_month` нужно сравнивать с месяцем цены логистики; сейчас сопоставим только декабрь 2026. Её реальные данные заканчиваются 2026-09. Для пользовательской оценки поставки можно вычислять FOB proxy + сопоставимые морские затраты, но это не полноценная точная CIF цена конкретного рынка. Цена газа идёт Владу, не подставляется в стоимость морского топлива. Не использовать прогноз товара вместо исторически доступного рыночного признака: `macro_monthly.csv` содержит лагированные месячные признаки, исторические винтажи не проверены. Пересогласовать свежие ряды при ежемесячном обновлении.

## Влад — производство, экономика и UI

Существующий `checkpoint_3/Vlad_models/urea_streamlit/src/economics.py` считает gas unit cost = energy_per_ton × gas_price, годовой выпуск и затраты. Модуль Саши возвращает сценарии `plant_margin` при заданных производственных и довозных затратах. Влад должен согласовать `factory_id`/`buyer_id` → доступные `port_id`, передать массу N и сценарий калькулятору, использовать стоимость USD/т для сопоставления с ценой, срок в сутках — для сроков поставки/сценария. При расчёте потерь: потерянные тонны × согласованная маржа USD/т, не вся цена товара; учитывать фактический сценарий риска, не считать логистику вероятностью поломки. Для FOB расходы покупателя не автоматически становятся расходами производителя. Не вычитать стоимость доставки из маржи, в которой она уже учтена. В текущем main сервисы не соединены автоматически.

## Предлагаемая схема объединения БД

Локальная SQLite готова в `baseline/urea_logistics_module/logistics/data/logistics.sqlite3`; `schema.sql` и CSV — исходная структура. Для публичной версии в таблице benchmark нет индивидуальных коммерческих котировок. Часть маршрутов не имеет ранга (`NULL`, не выдуманный ранг). Ключи согласовать до переноса в общую БД:

- `logistics_regions(region_id)` 1:N `logistics_ports(port_id, region_id)`; `logistics_ports` 1:N `logistics_routes(route_id, origin_port_id, dest_port_id)` по двум FK. Уникально `(origin_port_id,dest_port_id,scenario)`.
- `logistics_routes` 1:N предлагаемой `delivery_estimate_snapshots(route_id, estimate_month, method, rate_usd_t, scope)`; снимок v5 нормального сценария. Для физической модели отдельный `logistics_snapshots(snapshot_id)` → ставки судов, портов, топлива.
- `factory_port_map(factory_id,port_id)` M:N и `buyer_port_map(buyer_id,port_id)` M:N — будущие таблицы; код страны UN Comtrade только для сопоставления стран. Не заменять `OM_SUR_PROXY` автоматическим UN/LOCODE.
- `delivery_calculations(calculation_id,route_id,estimate_month,method,cargo_t,delivery_days,cost_usd,cost_usd_t,result_json)` 1:N от маршрута. Если сохраняются повторы, отдельный `calculation_id`; общей БД пока нет.
- `runs` Влада ↔ `delivery_calculations` (договорная связь M:N через `run_delivery_calculations`, один запуск может рассматривать несколько сценариев/направлений). У Лизы `price_forecasts` по `(as_of,horizon,model_version)`, к сценариям/расчётам через run_id. Рыночные признаки по месяцу, не по индексу строки. Саша: его `route` → crosswalk → `logistics_routes` только для совпадений; собственные идентификаторы до согласования единого справочника сохраняются.

Не заявлять, что предлагаемая общая схема реализована: сейчас есть локальная схема логистики и автономные модули команды.
