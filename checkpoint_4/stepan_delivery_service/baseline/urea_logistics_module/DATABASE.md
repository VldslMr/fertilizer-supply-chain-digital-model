> Публичный комплект CP4: индивидуальные котировки Argus исключены из справочника; исторические примеры ниже относятся к полной исследовательской версии. У 5 пар-кандидатов rank=NULL.

# Схема БД логистики

Данные в `logistics/data/*.csv`, имена CSV соответствуют таблицам без префикса `logistics_`. Типы, ограничения и FK — `logistics/schema.sql`. Готовая БД — `logistics/data/logistics.sqlite3`.

| Таблица | Строк | Первичный ключ | Внешние ключи |
|---|---:|---|---|
| logistics_regions | 19 | region_id | — |
| logistics_fuel_hubs | 6 | hub_id | — |
| logistics_ports | 27 | port_id | region_id, bunker_hub |
| logistics_routes | 66 | route_id | origin_port_id, dest_port_id |
| logistics_snapshots | 1 | snapshot_id | — |
| logistics_port_rates | 27 | (snapshot_id, port_id) | snapshots, ports |
| logistics_vessels | 3 | vessel_class | — |
| logistics_hire_rates | 3 | (snapshot_id, vessel_class) | snapshots, vessels |
| logistics_fuel_rates | 6 | (snapshot_id, hub_id) | snapshots, fuel_hubs |
| logistics_benchmarks | 0 (public) | (origin_region_id, dest_region_id, load_market, dest_market, parcel_t, quote_date) | regions × 2 |
| logistics_settings | 12 | (snapshot_id, parameter) | snapshots |
| logistics_sources | 4 | source_id | — |

## Связи

```mermaid
erDiagram
  logistics_regions ||--o{ logistics_ports : includes
  logistics_fuel_hubs ||--o{ logistics_ports : supplies
  logistics_ports ||--o{ logistics_routes : origin
  logistics_ports ||--o{ logistics_routes : destination
  logistics_snapshots ||--o{ logistics_port_rates : prices
  logistics_ports ||--o{ logistics_port_rates : at
  logistics_snapshots ||--o{ logistics_hire_rates : prices
  logistics_vessels ||--o{ logistics_hire_rates : class
  logistics_snapshots ||--o{ logistics_fuel_rates : prices
  logistics_fuel_hubs ||--o{ logistics_fuel_rates : at
  logistics_snapshots ||--o{ logistics_settings : assumptions
  logistics_regions ||--o{ logistics_benchmarks : origin
  logistics_regions ||--o{ logistics_benchmarks : destination
```

- Регион → порт: 1:N.
- Порт → маршрут: два отношения 1:N, отдельно для отправления и назначения. Между портами получается M:N через таблицу направленных коридоров. UNIQUE(origin_port_id, dest_port_id, scenario).
- Порт, класс судна или топливный хаб → версии тарифов: 1:N. Со снапшотами это M:N через соответствующие таблицы тарифов. Это позволяет хранить историю цен, не меняя маршруты.
- Регион отправления и назначения → котировки: две связи 1:N (котировки не задают цену рейса).
- `logistics_sources` — каталог общих ссылок; конкретные ссылочные поля сохраняются в соответствующих тарифах/справочниках. Особая таблица связи с sources пока не нужна.

## Связи с модулями команды (предлагаемые, не утверждённые)

| Сущность команды | Поле связи | Кардинальность/смысл |
|---|---|---|
| Страна (UN Comtrade) | logistics_ports.comtrade_country_code | страна 1:N портов. Коды из исходных ID маршрутов проекта, не предполагать совпадение с ISO 3166 numeric. Проверить маппинг. |
| Регион агрегации торговли | logistics_regions.region_id | сопоставить проектные классификаторы регионов; один регион 1:N портов |
| Завод-производитель | factory_port_map(factory_id, port_id) | M:N, завод может отгружать несколькими портами, порт обслуживает несколько заводов |
| Покупатель | buyer_port_map(buyer_id, port_id) | M:N, покупатель может принимать через несколько портов |
| Сценарий / сделка | route_id + snapshot_id; cargo_t | маршрут и версия ставок по 1:N к расчётам; cargo_t передаётся при вызове |
| Модель риска | результат delivery_days, total_cost_usd, cost_usd_per_t + route_id | отдельный расчёт-потребитель. Цена в USD и время в сутках |

Таблицы factory_port_map, buyer_port_map и таблица сохранения расчётов пока не создаются: ключи заводов/покупателей должны быть согласованы с командой. Для MVP сервис не сохраняет запросы (расчёт чистый, чтение БД). В общей БД можно добавить logistics_calculations(calculation_id PK, route_id FK, snapshot_id FK, cargo_t, departure_date, result_json, calculated_at); перед этим согласовать необходимость хранения и общий формат.

## Справочники и идентификаторы

В `ports.csv` и `routes.csv` уже есть все поддерживаемые ID. В частности `QAMES` — Mesaieed, `BRPNG` — Paranaguá, `OM_SUR_PROXY` — модельный порт Sur. Не заменять внутренние коды автоматически официальным UN/LOCODE. Region_id, country_code и port_id — строковые значения, а не числа или названия. Код страны используется для стыковки с исходными данными Comtrade, а не для выбора порта без проверки.

При обновлении ставок сохраните исторический snapshot, добавьте новый набор CSV-строк с собственным ID и сверяйте ограничения. Региональный выбор осуществляется через list_routes() / GET /logistics/delivery-routes, а не через домысливание пары портов. Результаты расчёта являются оценками на момент снимка данных, не офертой перевозчика.
