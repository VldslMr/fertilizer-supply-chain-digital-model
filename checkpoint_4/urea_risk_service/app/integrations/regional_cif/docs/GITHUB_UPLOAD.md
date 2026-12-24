# Как передать финальный пакет в командный репозиторий

Репозиторий проекта: https://github.com/VldslMr/fertilizer-supply-chain-digital-model

1. Распакуйте предоставленный ZIP. Внутри одна верхняя папка: `checkpoint_4`.
2. В локальной копии репозитория обновите рабочую ветку и создайте отдельную ветку для своей части, например `checkpoint4-aleksandr-logistics` (или используйте согласованную ветку).
3. Скопируйте только `checkpoint_4/aleksandr_logistics_service/` в одноименный путь в корне репозитория. Если `checkpoint_4` уже существует, не заменяйте ее содержимое: добавьте/обновите только свою подпапку.
4. Проверьте staged files, особенно `data/cif_download`, `data/market`, `data/reference`, `reports` и `notebooks`. Не загружайте виртуальное окружение и `__pycache__`.
5. Коммит: `Add CP4 regional CIF and logistics netback service`. Создайте pull request в ветку, которую согласовала команда; не вливайте изменения автоматически.

Через терминал (из корня локального репозитория, после копирования):
```bash
git status
git add checkpoint_4/aleksandr_logistics_service
git diff --cached --stat
git commit -m "Add CP4 regional CIF and logistics netback service"
git push -u origin checkpoint4-aleksandr-logistics
```
Последняя команда предполагает, что локальная ветка называется именно так; при другом имени подставьте его. Если работаете через веб-интерфейс GitHub, откройте нужную ветку, Add file в Upload files, добавьте папку с сохранением вложенности и создайте PR. На телефоне папку целиком бывает сложно перенести; можно отправить архив цифровому двойнику для интеграции или воспользоваться GitHub Desktop на компьютере.

Передать цифровому двойнику: ссылка на папку в PR, README, API_CONTRACT.md и примеры JSON. Названия путей HTTP предложены, не проверены на конфликты с живой командной системой.

**Статус:** пакет подготовлен для ручной загрузки. Удаленный GitHub не изменен; merge и deployment не выполнялись.
