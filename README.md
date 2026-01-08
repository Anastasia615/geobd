# Веб-приложение для анализа зелёных зон города

## Описание

Веб-приложение для визуализации и анализа зелёных зон города (парки, зелёные территории) с использованием геопространственных данных.

## Функциональность

- Загрузка геоданных из файлов GeoJSON или Shapefile
- Визуализация зелёных зон на интерактивной карте (Leaflet)
- **Выбор района** для фильтрации зелёных зон по административным районам
- Построение буферов вокруг зелёных зон (с фильтрацией по району)
- Расчёт статистики: площадь, количество объектов (с фильтрацией по району)
- Соотношение зелёных зон по районам (доля от площади района)
- Определение самого зелёного района по доле зелёных зон
- Кэширование данных при старте для быстрой работы
- REST API для работы с геоданными
- Опциональная работа с PostGIS (GeoБД) для расчёта статистики

## Быстрый старт (GeoJSON)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-basic.txt
python app.py
```

Откройте URL, который напечатает сервер (порт выбирается автоматически).

## Быстрый старт (PostGIS + Docker)

Ниже пример запуска PostGIS в Docker и загрузки GeoJSON:

```bash
# 1) Запуск PostGIS
docker run --name geoopr-postgis \
  -e POSTGRES_PASSWORD=green_pass \
  -e POSTGRES_USER=green_user \
  -e POSTGRES_DB=green_db \
  -p 5433:5432 -d postgis/postgis:16-3.4
# Если на Apple Silicon, добавьте: --platform linux/amd64

# 2) Создание схемы
psql "postgresql://green_user:green_pass@localhost:5433/green_db" -f sql/postgis_setup.sql
# или без локального psql:
docker exec -i geoopr-postgis psql -U green_user -d green_db < sql/postgis_setup.sql

# 3) Загрузка данных (через контейнер GDAL)
docker run --rm -v "$(pwd)":/data ghcr.io/osgeo/gdal:alpine-small-latest \
  ogr2ogr -f "PostgreSQL" \
  "PG:host=host.docker.internal port=5433 dbname=green_db user=green_user password=green_pass" \
  /data/data/parks_spb.geojson -nln green_areas -nlt PROMOTE_TO_MULTI -lco GEOMETRY_NAME=geom -overwrite

docker run --rm -v "$(pwd)":/data ghcr.io/osgeo/gdal:alpine-small-latest \
  ogr2ogr -f "PostgreSQL" \
  "PG:host=host.docker.internal port=5433 dbname=green_db user=green_user password=green_pass" \
  /data/data/districts_spb.geojson -nln districts -nlt PROMOTE_TO_MULTI -lco GEOMETRY_NAME=geom -overwrite

# 4) Запуск приложения
export POSTGIS_DSN="postgresql://green_user:green_pass@localhost:5433/green_db"
python app.py
```

## Режимы работы

- **GeoJSON (по умолчанию)**: все расчёты выполняются в памяти через Shapely.
- **PostGIS**: если задан `POSTGIS_DSN`, часть статистики считается в БД.

## Технологический стек

- **Backend**: Python, Flask
- **Геопространственные библиотеки**: Shapely, PyProj, GDAL/OGR (fiona) — опционально для Shapefile
- **Frontend**: HTML, JavaScript, Leaflet.js
- **Форматы данных**: GeoJSON (обязательно), Shapefile (опционально, требует GDAL)

## Установка и запуск

### 0. Виртуальное окружение (рекомендуется)
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 1. Установка зависимостей

**Вариант 1: Базовые зависимости (рекомендуется, без GDAL)**
```bash
pip install -r requirements-basic.txt
```

**Вариант 2: С поддержкой Shapefile (требует GDAL)**
```bash
pip install -r requirements.txt
```

**Важно**: GDAL и fiona **опциональны** и требуются только для работы с файлами Shapefile. 

- ✅ **Если используете только GeoJSON** (рекомендуется для учебного проекта) — используйте `requirements-basic.txt`, GDAL не нужен!
- ⚠️ **Если нужна поддержка Shapefile** — сначала установите GDAL (см. `INSTALL_GDAL.md`), затем используйте `requirements.txt`

Приложение полностью работает без GDAL при использовании GeoJSON файлов.

### 2. Подготовка данных

Поместите файлы с геоданными в папку `data/`:

**Обязательные файлы:**
- `parks_spb.geojson` — зелёные зоны (парки, леса, газоны и т.д.)
- `districts_spb.geojson` — административные районы для фильтрации

**Поддерживаемые форматы:**
- `.geojson`, `.json` (работает всегда)
- `.shp` (Shapefile) — требует установки GDAL (см. `INSTALL_GDAL.md`)

**Примечание:** Приложение автоматически загружает и кэширует данные при старте.

### 3. Запуск приложения

```bash
python app.py
```

Приложение будет доступно по адресу: `http://127.0.0.1:<PORT>`
По умолчанию выбирается первый свободный порт в диапазоне 5001–5010.

Для явного задания порта:
```bash
PORT=5050 python app.py
```

## Переменные окружения

- `PORT` — порт сервера (если не задан, выбирается автоматически)
- `POSTGIS_DSN` / `DATABASE_URL` — строка подключения к PostGIS
- `POSTGIS_GREEN_TABLE` — таблица зелёных зон (по умолчанию `green_areas`)
- `POSTGIS_DISTRICT_TABLE` — таблица районов (по умолчанию `districts`)
- `POSTGIS_GREEN_GEOM` — колонка геометрии зелёных зон (по умолчанию `geom`)
- `POSTGIS_DISTRICT_GEOM` — колонка геометрии районов (по умолчанию `geom`)
- `POSTGIS_DISTRICT_NAME` — колонка названия района (по умолчанию `name`)
- `POSTGIS_GREEN_NAME` — колонка названия зелёной зоны (по умолчанию `name`)

## Использование

1. Откройте браузер и перейдите на `http://127.0.0.1:<PORT>`
2. **Выберите район** из выпадающего списка (или оставьте "Все районы" для просмотра всех данных)
3. Нажмите кнопку **"Загрузить зелёные зоны"** для отображения данных на карте
   - Если выбран район, отобразятся только зоны внутри этого района
   - Если не выбран, отобразятся все зоны
4. Используйте кнопку **"Показать буфер"** для визуализации буферных зон (можно настроить расстояние)
   - Буфер строится только для зон выбранного района
5. Нажмите **"Получить статистику"** для просмотра:
   - Названия выбранного района
   - Количества зелёных зон
   - Суммарной площади (в га и км²)
   - Средней площади зоны (в га и м²)

## Примеры запросов (curl)

```bash
curl "http://127.0.0.1:<PORT>/districts"
curl "http://127.0.0.1:<PORT>/green-areas"
curl "http://127.0.0.1:<PORT>/green-areas?district=Центральный%20район"
curl "http://127.0.0.1:<PORT>/buffer?distance=100"
curl "http://127.0.0.1:<PORT>/stats"
curl "http://127.0.0.1:<PORT>/districts-green-ratio"
```

PostGIS эндпоинты:
```bash
curl "http://127.0.0.1:<PORT>/db/districts?limit=10"
curl "http://127.0.0.1:<PORT>/db/districts/greenest"
curl "http://127.0.0.1:<PORT>/db/green-areas/nearest?lat=59.93&lon=30.33"
```

## API Эндпоинты

### `GET /districts`
Возвращает список районов для выпадающего списка.

**Ответ:**
```json
[
  {
    "id": "relation/391133",
    "name": "Ломоносовский район"
  },
  ...
]
```

### `GET /green-areas?district=<name>`
Возвращает зелёные зоны в формате GeoJSON.

**Параметры:**
- `district` (string, опционально): имя или ID района для фильтрации

**Примеры:**
- `/green-areas` — все зелёные зоны
- `/green-areas?district=Центральный район` — только зоны выбранного района

**Ответ:**
```json
{
  "type": "FeatureCollection",
  "features": [...]
}
```

### `GET /buffer?distance=50&district=<name>`
Строит буфер вокруг зелёных зон на указанном расстоянии (в метрах).

**Параметры:**
- `distance` (float): расстояние буфера в метрах (по умолчанию 50)
- `district` (string, опционально): имя или ID района для фильтрации

**Примеры:**
- `/buffer?distance=100` — буфер для всех зон
- `/buffer?distance=100&district=Центральный район` — буфер только для зон выбранного района

**Ответ:** GeoJSON с буферными зонами

**Примечание:** Буфер строится с точным преобразованием координат через UTM проекцию для корректных вычислений в метрах.

### `GET /stats?district=<name>`
Возвращает статистику по зелёным зонам.

**Параметры:**
- `district` (string, опционально): имя или ID района для фильтрации

**Примеры:**
- `/stats` — статистика для всех зон
- `/stats?district=Центральный район` — статистика для выбранного района

**Ответ:**
```json
{
  "district_name": "Центральный район",
  "count": 101,
  "total_area_m2": 9431200.0,
  "total_area_ha": 943.12,
  "total_area_km2": 9.43,
  "average_area_m2": 93378.0,
  "average_area_ha": 9.34
}
```

### `GET /districts-green-ratio`
Возвращает соотношение зелёных зон по всем районам и статистику самого зелёного района.

**Ответ:**
```json
{
  "source": "geojson",
  "total_green_area_m2": 1234567.89,
  "total_green_area_ha": 123.46,
  "total_green_area_km2": 1.23,
  "districts": [
    {
      "district_name": "Центральный район",
      "district_id": "relation/391133",
      "green_count": 101,
      "green_area_m2": 9431200.0,
      "green_area_ha": 943.12,
      "green_area_km2": 9.43,
      "district_area_m2": 23100000.0,
      "district_area_ha": 2310.0,
      "district_area_km2": 23.1,
      "green_ratio_percent": 40.82,
      "share_of_total_green_percent": 12.4
    }
  ],
  "greenest_district": {
    "district_name": "Центральный район",
    "green_ratio_percent": 40.82,
    "green_area_ha": 943.12
  }
}
```

### PostGIS API (DB запросы)
Ниже набор эндпоинтов, которые выполняют SQL-запросы в PostGIS (нужен `POSTGIS_DSN`):

- `GET /db/districts?limit=50` — районы и их площади
- `GET /db/green-areas?limit=50&name=парк` — зелёные зоны и площади (фильтр по имени)
- `GET /db/districts/green-summary?district=<name>` — статистика по району
- `GET /db/districts/green-ratio` — соотношение зелёных зон по районам
- `GET /db/districts/greenest` — самый зелёный район по доле
- `GET /db/districts/top?by=ratio&limit=5` — топ районов (ratio или area)
- `GET /db/green-areas/nearest?lat=59.93&lon=30.33` — ближайшая зона к точке
- `GET /db/green-areas/bbox?min_lon=30.2&min_lat=59.8&max_lon=30.5&max_lat=59.99` — зоны в bbox
- `GET /db/green-areas/buffer-area?distance=50` — суммарная площадь буферов
- `GET /db/districts/green-intersection?district=<name>` — пересечение зелёных зон с районом

## Структура проекта

```
GreenAreasAnalysis/
├── app.py                 # Backend приложение (Flask)
├── data/                  # Исходные геоданные
│   ├── parks_spb.geojson  # Зелёные зоны Санкт-Петербурга
│   └── districts_spb.geojson # Районы Санкт-Петербурга
├── templates/             # HTML шаблоны
│   └── index.html         # Главная страница с картой
├── static/                # Статические файлы (CSS, JS)
│   └── app.js             # JavaScript для работы с картой
├── sql/                   # SQL для PostGIS
│   ├── postgis_setup.sql  # Схема и индексы
│   └── postgis_queries.sql # 10 SQL-запросов
├── requirements.txt       # Зависимости Python (с опциональным GDAL)
├── requirements-basic.txt # Базовые зависимости (без GDAL)
├── INSTALL_GDAL.md        # Инструкции по установке GDAL
└── README.md             # Документация
```

## Особенности реализации

- **Кэширование данных**: Данные загружаются один раз при старте приложения для быстрой работы
- **Работа с геоданными**: Использование Shapely для геометрических операций
- **Преобразование координат**: Автоматическое преобразование в WGS84 (EPSG:4326) при необходимости
- **Фильтрация по району**: Использование `district.contains(green_centroid)` для точной фильтрации зон внутри района
- **Вычисление площади**: Расчёт площади в квадратных метрах через проекцию EPSG:3857 (Web Mercator)
- **Построение буфера**: Точное построение буфера в метрах через UTM проекцию с последующим преобразованием обратно в WGS84
- **Автоматическое определение зелёных зон**: По ключевым словам в атрибутах (парк, лес, газон и т.д.)

## Формулы и метрики

- Площадь района: `ST_Area(ST_Transform(geom, 3857))`
- Доля зелёных зон в районе: `green_area / district_area * 100`
- Самый зелёный район: максимум по доле (при равенстве — по площади зелени)

## Примечания

- Пространственные вычисления по умолчанию выполняются через Shapely (без использования БД)
- При наличии PostGIS можно включить расчёты через GeoБД (см. ниже)

## Работа с GeoБД (PostGIS)

Для экзамена можно использовать PostGIS как источник статистики по районам.

### 1) Установка зависимости
```bash
pip install psycopg2-binary
```

### 2) Настройка переменных окружения
Приложение автоматически переключится на PostGIS для расчёта соотношений по районам, если задан `POSTGIS_DSN` (или `DATABASE_URL`).

Пример:
```bash
export POSTGIS_DSN="postgresql://user:password@localhost:5432/green_db"
export POSTGIS_GREEN_TABLE="green_areas"
export POSTGIS_DISTRICT_TABLE="districts"
export POSTGIS_GREEN_GEOM="geom"
export POSTGIS_DISTRICT_GEOM="geom"
export POSTGIS_DISTRICT_NAME="name"
export POSTGIS_GREEN_NAME="name"
```

### 3) Создание схемы (опционально)
```bash
psql "$POSTGIS_DSN" -f sql/postgis_setup.sql
```

### 4) Загрузка данных в PostGIS (пример)
```bash
ogr2ogr -f "PostgreSQL" PG:"dbname=green_db user=user password=pass" data/parks_spb.geojson -nln green_areas
ogr2ogr -f "PostgreSQL" PG:"dbname=green_db user=user password=pass" data/districts_spb.geojson -nln districts
```

### 5) SQL-запросы для экзамена
Готовые SQL-запросы лежат в:
- `sql/postgis_setup.sql` — схема и индексы
- `sql/postgis_queries.sql` — 10 примеров запросов

После этого эндпоинт `GET /districts-green-ratio` начнёт использовать PostGIS (source: `postgis`).

Для запуска SQL-запросов:
```bash
psql "$POSTGIS_DSN" -f sql/postgis_queries.sql
# или через контейнер:
docker exec -i geoopr-postgis psql -U green_user -d green_db < sql/postgis_queries.sql
```

## Устранение проблем

- **Port already in use**: задайте `PORT=5050` или другой свободный порт.
- **Нет Flask/Shapely**: активируйте venv и установите зависимости.
- **Shapely + NumPy 2.x**: зафиксируйте `numpy==1.26.4` (уже в requirements).
- **PostGIS не подключается**: проверьте `POSTGIS_DSN`, порт и запущенный контейнер.

## Примеры использования

### Анализ всех зелёных зон
1. Оставьте выбор района как "Все районы"
2. Нажмите "Загрузить зелёные зоны"
3. Получите статистику для всего города

### Анализ конкретного района
1. Выберите район из списка (например, "Центральный район")
2. Зоны автоматически отфильтруются
3. Постройте буфер или получите статистику только для этого района
