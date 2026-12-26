# Olist — доставка, отзывы и повторные покупки

**Когда покупатели ставят низкие оценки за опоздание?** В выборке из 88 489 заказов с отзывами покупатели оценили своевременную доставку в среднем на 4,28 балла, задержанные заказы — на 2,23. При этом 4 274 из 5 972 отзывов о задержанных заказах написаны ещё до получения посылки. Если оставить только отзывы после получения, разрыв с учётом состава заказов снизится с 2,00 до 0,56 балла. Меняется и состав выборки, поэтому эти цифры описывают связь между задержками и оценками.

[Отчёт с графиками](reports/research/report.md) · [Ноутбук](reports/research/analysis.ipynb) · [SQL-запросы](research/extract.sql) · [Метрики](docs/metrics.md)

![Оценки заказов по сроку доставки и моменту отзыва](reports/research/figures/01_delivery.png)

Ещё два вопроса исследования — как часто покупатели возвращаются за 90 дней и за счёт чего выросли продажи в сопоставимых месяцах 2018 года. Дашборд позволяет менять период, штат и категорию товаров.

## Быстрый запуск дашборда

Проверено на Python 3.12 и PostgreSQL 16. Для временной базы на macOS или Linux нужны команды `initdb`, `pg_ctl` и `postgres` в PATH. Запускайте от обычного пользователя. Если PostgreSQL установлен через Homebrew и команды не найдены, добавьте папку `bin` в PATH с помощью `export PATH="$(brew --prefix postgresql@16)/bin:$PATH"`.

```bash
git clone https://github.com/geeksetter/olist-marketplace-analytics.git
cd olist-marketplace-analytics
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --timeout 120 -r requirements.txt
python scripts/get_data.py
python scripts/preview_dashboard.py
```

Дождитесь `Preview ready` и откройте указанный адрес, обычно [127.0.0.1:8501](http://127.0.0.1:8501). Скрипт загружает 550 688 строк в отдельную временную базу. Ctrl+C завершает просмотр и удаляет эту базу. CSV остаются для повторного запуска.

Если Kaggle попросит войти, скачайте [архив Olist v2](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce/versions/2) вручную. Выполните `python scripts/get_data.py --archive "/путь/к/архиву.zip"`, затем повторите запуск панели. Скрипт сверяет размер и SHA-256 семи файлов с [манифестом](docs/source_manifest.json).

![Обзор продаж в Streamlit](docs/preview/overview.png)

## Код и проверки


- Семь таблиц в `core` и отдельная схема `analytics` с представлениями.
- Первичные и внешние ключи, допустимые пропуски, проверки формата и диапазонов.
- Индексы для связей, поиска заказов человека, периода и категории.
- Проверка и атомарная загрузка всех семи CSV без дублей при повторном запуске.
- Отчёты по ошибкам, предупреждениям, загруженным строкам и контрольным суммам.
- Четыре направления SQL-аналитики, представления уровня заказа/позиции и фильтры произвольного периода, категории и региона.
- Четыре страницы на русском: обзор, покупатели, товары и доставка; фильтры, кеш и обновление после ETL.
- Исследование доставки, 90-дневных повторов и динамики продаж: четыре вывода, интервалы, проверки состава и временного покрытия.
- [Схема связей и объяснение архитектуры](docs/database_design.md).
- [Словарь всех 45 столбцов](docs/data_dictionary.md).
- [Результат проверки на PostgreSQL](docs/verification.md).
- [Запуск ETL, конфигурация и политика ошибок](docs/etl.md).
- [Проверка повторной загрузки и отката](docs/etl_verification.md).
- [Словарь метрик и правила интерпретации](docs/metrics.md).
- [Запуск SQL-аналитики](docs/analytics.md) и [её проверка](docs/analytics_verification.md).
- [Запуск дашборда и устройство приложения](docs/dashboard.md), [проверка карточек и интерфейса](docs/dashboard_verification.md).
- [Исследовательский отчёт](reports/research/report.md), [выполненный ноутбук](reports/research/analysis.ipynb) и [воспроизведение анализа](research/README.md).

## Данные и происхождение

Источник: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), версия 2. Получен оригинальный архив Kaggle, проверены все строки семи основных CSV. Для каждого файла сохранена SHA-256 в [манифесте](docs/source_manifest.json).

Это исторические данные. В данной выгрузке даты покупки находятся между `2016-09-04 21:15:19` и `2018-10-17 17:30:18`; покрытие соседних месяцев неодинаково. Не следует обрезать все даты по 2018 году: у `shipping_limit_date` встречается 2020 год, что требует исследования, а не автоматического удаления.

Карточка источника указывает лицензию **CC BY-NC-SA 4.0**. Авторство данных принадлежит Olist и указанным в карточке участникам. Исходные CSV и архив исключены из Git через `.gitignore`; для нового checkout их следует получать из источника.

## Запуск с постоянной базой

Нужен установленный и запущенный PostgreSQL, клиент `psql` и роль с правом создавать базу и схемы. Проверка выполнена на PostgreSQL 16.14. Запускай команды из корня репозитория.

```sh
createdb marketplace_db
psql -X --set ON_ERROR_STOP=1 -d marketplace_db -f database/schema.sql
psql -X --set ON_ERROR_STOP=1 -d marketplace_db -f database/indexes.sql
psql -X --set ON_ERROR_STOP=1 -d marketplace_db -f database/check_structure.sql
```

Если требуется другой пользователь или сервер, настрой стандартные параметры PostgreSQL `PGHOST`, `PGPORT`, `PGUSER`. Пароль вводи по запросу клиента или используй локальный `.pgpass`; не записывай его в SQL и Git.

`schema.sql` предназначен для **пустой базы** и запускается один раз. Повторный запуск намеренно завершается ошибкой, не изменяя существующую структуру: дальнейшие изменения должны оформляться миграциями. `indexes.sql` можно выполнить повторно. На первом большом импорте индексы допустимо создать после загрузки.

В DBeaver: создай подключение к PostgreSQL, выбери базу `marketplace_db`, открой SQL-редактор и выполни `schema.sql`, затем `indexes.sql`. Обнови дерево схем; должны появиться семь таблиц `core` и схема `analytics`. Представления создаются ниже отдельным шагом.

## Загрузка данных

Из корня проекта установи зависимости, создай локальную конфигурацию, если её ещё нет, и укажи в `.env` параметры своей PostgreSQL:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

После настройки `.env` и создания структуры запусти:

```sh
python -m etl.load_data
```

Фактически проверенные версии зависимостей для Python 3.12 сохранены в `requirements-tested.txt`.

Повторный запуск той же команды не добавляет дубли. Ошибка исходников останавливает весь снимок; ошибка записи откатывает все таблицы. Существующие строки с другими значениями не перезаписываются. Результат и путь к отчёту выводятся в конце команды. Подробности: [ETL](docs/etl.md).

## SQL-аналитика

После загрузки примените представления, обновите статистику под ролью-владельцем и выполните сверки:

```sh
psql -X --set ON_ERROR_STOP=1 -d marketplace_db -f analytics/views.sql
psql -X --set ON_ERROR_STOP=1 -d marketplace_db -f analytics/analyze.sql
psql -X --set ON_ERROR_STOP=1 -d marketplace_db -f analytics/checks.sql
```

`psql` использует стандартные параметры PostgreSQL; сам файл `.env` он не читает. Для запросов ниже используется подключение Python из `.env`:

```sh
python -m analytics.run_query sales --start 2017-01-01 --end 2018-01-01
python -m analytics.run_query customers --start 2017-01-01 --end 2018-01-01
python -m analytics.run_query products --start 2017-01-01 --end 2018-01-01 --category cama_mesa_banho --state SP
python -m analytics.run_query delivery --start 2017-01-01 --end 2018-01-01
```

Интервал включает начало и исключает конец. Основные показатели относятся к доставленным заказам с позициями; стоимость товаров считается без доставки. Категориальные суммы аддитивны, а число уникальных заказов по категориям — нет. Повторные покупки в периоде и покупки до начала периода — отдельные признаки. Все определения: [metrics.md](docs/metrics.md).

## Интерфейс Streamlit

После настройки `.env`, загрузки данных и установки представлений:

```sh
python -m streamlit run dashboard/app.py
```

Открой локальный адрес, показанный Streamlit. Доступны обзор, покупатели, товары и доставка; фильтры периода, категории и штата сохраняются между страницами. Конечная дата фильтра включается целиком. «Обновить данные» очищает пятиминутный кеш после ETL. Валюта — BRL; это исторические данные Olist.

Для просмотра без постоянной базы при наличии CSV и утилит PostgreSQL:

```sh
python scripts/preview_dashboard.py
```

Скрипт создаёт и загружает свою временную PostgreSQL, запускает интерфейс; `Ctrl+C` завершает оба процесса. Подробная [инструкция](docs/dashboard.md).

## Повторение проверки

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/get_data.py
python scripts/profile_source.py
python scripts/verify_schema.py
python -m unittest discover -s tests -v
python scripts/verify_etl.py
python scripts/verify_analytics.py
```

Для проверок с временным PostgreSQL нужны `initdb`, `pg_ctl` и `postgres` в `PATH`. Скрипты создают временные кластеры с частными Unix-сокетами, отключают TCP, проверяют данные и удаляют свои кластеры. Существующие серверы и базы не используются. Временная аутентификация `trust` доступна только через сокет в приватной папке.

`verify_schema.py` проверяет схему однократным COPY. `verify_etl.py` запускает настоящий ETL дважды на **550 688 строках** в одной базе и отдельно проверяет откат. Результаты: `docs/schema_verification.json` и `docs/etl_verification.json`. Для проверки собственной загруженной базы:

```sh
psql -X --set ON_ERROR_STOP=1 -d marketplace_db -f database/check_data.sql
```

Сравни результат с `docs/source_profile.json` и `docs/verification.md`. Все денежные контрольные суммы относятся ко всем исходным строкам, без бизнес-фильтров; это не определения KPI.

`verify_analytics.py` отдельно сверяет четыре SQL-направления с `core` на полном Olist, фильтрах и пограничных синтетических случаях. Результат: `docs/analytics_verification.json`.

## Структура файлов

```text
database/
  schema.sql               — схемы, таблицы, ключи, ограничения
  indexes.sql              — дополнительные индексы
  check_structure.sql      — просмотр столбцов, ограничений, индексов
  check_data.sql           — сверка данных после загрузки
etl/
  contracts.py             — контракт семи исходных таблиц
  config.py                — параметры окружения и подключение
  extract.py               — чтение и проверка структуры CSV
  validate.py              — преобразования, проверки и предупреждения
  database.py              — сверка схемы, COPY, транзакция и идемпотентность
  audit.py                 — отчёты и журналы запусков
  load_data.py             — команда запуска
analytics/
  views.sql                — пять представлений и общий параметризованный фильтр
  sales.sql                — продажи и непрерывный месячный календарь
  customers.sql            — человек, повторы в периоде и история до него
  products.sql             — категории и помесячные позиции
  delivery.sql             — сроки, опоздания и последние отзывы
  checks.sql               — независимые сверки с core
  analyze.sql              — статистика после большой загрузки
  run_query.py             — CLI чтения с параметрами
  dashboard.sql             — справочники, частота покупок и итог позиций
dashboard/
  app.py                   — навигация, фильтры и оформление
  data.py                  — PostgreSQL, связанные параметры, кеш
  ui.py                    — русские форматы, карточки и состояния
  charts.py                — графики Plotly
  views/                   — четыре страницы
.streamlit/config.toml     — тема и локальный адрес без секретов
docs/
  database_design.md       — архитектура, связи, порядок загрузки
  data_dictionary.md       — все столбцы и допустимые пропуски
  source_manifest.json     — источник, версия и контрольные суммы файлов
  source_profile.json      — результаты профилирования исходных CSV
  schema_verification.json — результат проверки в PostgreSQL
  verification.md          — краткое описание проверки и ограничений
  etl.md                   — запуск и правила загрузки
  etl_verification.json    — доказательства повторной загрузки и отката
  etl_examples/            — проверенные примеры отчётов и журналов
  metrics.md               — определения, фильтры, знаменатели и ограничения
  analytics.md             — установка представлений и запуск SQL
  analytics_verification.json — свидетельства проверки аналитики
  dashboard.md             — запуск и область фильтров дашборда
  dashboard_verification.json — сверка карточек и браузерная проверка
  preview/                 — снимки четырёх страниц
scripts/
  get_data.py              — загрузка и проверка семи файлов по SHA-256
  profile_source.py        — воспроизводимая проверка исходных данных
  verify_schema.py         — изолированная приёмочная проверка
  verify_etl.py            — проверка полного ETL на временной PostgreSQL
  verify_analytics.py      — сверка SQL с core и проверка пограничных случаев
  preview_dashboard.py     — приложение с собственной временной PostgreSQL
  verify_dashboard.py      — проверка SQL/карточек, фильтров и браузера
tests/                     — пограничные случаи загрузки
data/raw/                  — оригинальные CSV и архив, исключены из Git
reports/etl/               — отчёты обычных запусков, исключены из Git
```

## Воспроизведение исследования

[Отчёт](reports/research/report.md) содержит четыре вывода с графиками, методами, размерами выборок, неопределённостью и практическими проверками. SQL и Python находятся в `research/`, результаты и выполненный ноутбук — в `reports/research/`. [Инструкция](research/README.md) описывает повторный запуск на существующей PostgreSQL и повторный расчёт в Jupyter. Наблюдаемая связь отделяется от причинности, а неполный хвост — от измеренного падения спроса.
