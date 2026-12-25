# Загрузка Checkpoint 4 в GitHub

Архив содержит только новую папку `checkpoint_4/stepan_delivery_service/`. Существующие Checkpoint 2/3 и две папки CP4 не изменяются. В главную ветку напрямую не вносить изменения; сначала PR.

1. В терминале, в своей папке репозитория:

```bash
git switch main
git pull --ff-only origin main
git switch -c checkpoint4-stepan-delivery
```

Если есть незакоммиченные правки: сохранить их отдельно перед переключением. Если репозиторий еще не скачан, сначала `git clone https://github.com/VldslMr/fertilizer-supply-chain-digital-model.git` и `cd fertilizer-supply-chain-digital-model`.

2. Распаковать архив в корень репозитория (рядом с `checkpoint_2`, `checkpoint_3`, `checkpoint_4`). Не вкладывать еще одну папку `checkpoint_4` внутрь существующей. Должно получиться `checkpoint_4/stepan_delivery_service/README.md`.

3. Запустить проверки из корня (см. README). Затем:

```bash
git status --short
git add checkpoint_4/stepan_delivery_service
git diff --cached --stat
git diff --cached --name-only
git check-ignore -v checkpoint_4/stepan_delivery_service/data/processed/delivery_price_snapshot_2026_12.csv
```

У `git check-ignore` отсутствие вывода означает, что файл не игнорируется (или уже отслеживается/добавлен). Проверить `git diff --cached --name-only`: обязательно присутствуют `data/processed/delivery_price_snapshot_2026_12.csv`, `baseline/urea_logistics_module/logistics/data/logistics.sqlite3`, исходные CSV/SQL, README, тесты. Если подготовленные файлы исключены локальным ignore, добавлять только конкретные проверенные файлы `git add -f ...`, не всю папку сырых данных.

4. Убедиться, что статистические исходники можно распространять в публичном репозитории. Полные raw выгрузки, коммерческие котировки Argus и бинарные `.joblib` не включены. В исследовательской папке сохранены обработанные статистические таблицы и агрегированные результаты.

```bash
git commit -m "Add CP4 Stepan marine delivery calculator and ML estimates"
git push -u origin checkpoint4-stepan-delivery
```

5. GitHub в Pull requests в New pull request в base `main`, compare `checkpoint4-stepan-delivery`. Описание: `33 directed port pairs; 66 route/scenario variants; constrained delivery selectors; physical time + December 2026 statistical price snapshot; API contract and route crosswalk with regional logistics.` Назначить участников на взаимную проверку. После согласования merge.

Никаких правок в `main` этим архивом не внесено; интеграция в общую программу остается отдельной задачей. Не добавлять `/logistics/routes` второй раз.
