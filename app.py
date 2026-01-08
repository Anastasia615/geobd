"""
Веб-приложение для анализа зелёных зон города
Backend на Flask для работы с геопространственными данными
"""

from flask import Flask, jsonify, render_template
from flask_cors import CORS
import os
import json
import socket
from shapely.geometry import shape, mapping
from shapely.ops import transform
import pyproj
from contextlib import contextmanager
from functools import partial

# Опциональный импорт для работы с PostGIS
try:
    import psycopg2
    from psycopg2 import sql
    POSTGIS_SUPPORT = True
except ImportError:
    POSTGIS_SUPPORT = False
    psycopg2 = None
    sql = None

# Опциональный импорт fiona для работы с Shapefile
try:
    import fiona
    from fiona.crs import from_epsg
    SHAPEFILE_SUPPORT = True
except ImportError:
    SHAPEFILE_SUPPORT = False
    print("Предупреждение: fiona не установлена. Поддержка Shapefile отключена. Работает только GeoJSON.")

app = Flask(__name__)
CORS(app)  # Разрешаем CORS для работы с фронтендом

# Конфигурация
DATA_DIR = 'data'
GREEN_AREAS_FILE = None  # Будет определён при загрузке данных

# Глобальные переменные для кэширования данных
green_areas_data = None  # Все зелёные зоны (кэш)
districts_data = None  # Все районы (кэш)
districts_green_stats_cache = None  # Кэш статистики по районам

# Конфигурация PostGIS (опционально)
POSTGIS_DSN = os.environ.get('POSTGIS_DSN') or os.environ.get('DATABASE_URL')
POSTGIS_GREEN_TABLE = os.environ.get('POSTGIS_GREEN_TABLE', 'green_areas')
POSTGIS_DISTRICT_TABLE = os.environ.get('POSTGIS_DISTRICT_TABLE', 'districts')
POSTGIS_GREEN_GEOM = os.environ.get('POSTGIS_GREEN_GEOM', 'geom')
POSTGIS_DISTRICT_GEOM = os.environ.get('POSTGIS_DISTRICT_GEOM', 'geom')
POSTGIS_DISTRICT_NAME = os.environ.get('POSTGIS_DISTRICT_NAME', 'name')
POSTGIS_GREEN_NAME = os.environ.get('POSTGIS_GREEN_NAME', 'name')


def is_port_available(port):
    """Проверяет, свободен ли порт"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(('127.0.0.1', port))
        except OSError:
            return False
    return True


def find_free_port():
    """Находит свободный порт"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def get_server_port():
    """Возвращает порт для запуска сервера"""
    env_port = os.environ.get('PORT')
    if env_port:
        try:
            return int(env_port)
        except ValueError:
            print("  ⚠ Некорректный PORT, используется автоподбор")

    for port in range(5001, 5011):
        if is_port_available(port):
            return port

    return find_free_port()


def load_geojson_file(file_path, filter_func=None):
    """
    Загружает GeoJSON файл и возвращает список объектов с геометрией и атрибутами
    filter_func: опциональная функция для фильтрации объектов
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Файл {file_path} не найден")
    
    features = []
    
    with open(file_path, 'r', encoding='utf-8') as f:
        geojson_data = json.load(f)
        
        if 'features' in geojson_data:
            for feature in geojson_data['features']:
                # Применяем фильтр, если он задан
                if filter_func is None or filter_func(feature):
                    geom = shape(feature['geometry'])
                    features.append({
                        'geometry': geom,
                        'properties': feature.get('properties', {})
                    })
    
    return features


def load_geodata(file_path):
    """
    Загружает геоданные из файла (GeoJSON или Shapefile)
    Возвращает список объектов с геометрией и атрибутами
    """
    global green_areas_data, districts_green_stats_cache
    
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Файл {file_path} не найден")
    
    features = []
    
    # Определяем формат файла по расширению
    if file_path.endswith('.geojson') or file_path.endswith('.json'):
        # Чтение GeoJSON
        features = load_geojson_file(file_path, filter_func=is_green_area)
    
    elif file_path.endswith('.shp'):
        # Чтение Shapefile через fiona (требует установки GDAL)
        if not SHAPEFILE_SUPPORT:
            raise ImportError(
                "Для работы с Shapefile требуется установить fiona и GDAL. "
                "Используйте GeoJSON или установите GDAL (см. README.md)"
            )
        
        with fiona.open(file_path, 'r') as src:
            # Проверяем и преобразуем систему координат в WGS84 (EPSG:4326)
            source_crs = src.crs
            target_crs = from_epsg(4326)
            
            for feature in src:
                if is_green_area(feature):
                    geom = shape(feature['geometry'])
                    
                    # Преобразуем координаты в WGS84, если необходимо
                    if source_crs != target_crs:
                        project = pyproj.Transformer.from_crs(
                            source_crs, target_crs, always_xy=True
                        ).transform
                        geom = transform(project, geom)
                    
                    features.append({
                        'geometry': geom,
                        'properties': feature.get('properties', {})
                    })
    
    green_areas_data = features
    districts_green_stats_cache = None
    return features


def load_districts():
    """
    Загружает районы Санкт-Петербурга из GeoJSON файла
    Кэширует данные в глобальной переменной
    """
    global districts_data, districts_green_stats_cache
    
    if districts_data is not None:
        return districts_data
    
    districts_file = os.path.join(DATA_DIR, 'districts_spb.geojson')
    
    if not os.path.exists(districts_file):
        raise FileNotFoundError(f"Файл {districts_file} не найден")
    
    districts_data = load_geojson_file(districts_file)
    districts_green_stats_cache = None
    return districts_data


def get_district_by_name_or_id(district_param):
    """
    Находит район по имени или ID
    Возвращает объект района с геометрией и свойствами
    """
    districts = load_districts()
    
    for district in districts:
        props = district.get('properties', {})
        # Проверяем по имени
        if props.get('name') == district_param:
            return district
        # Проверяем по ID (если есть)
        if str(props.get('@id', '')) == str(district_param):
            return district
    
    return None


def postgis_enabled():
    """Проверяет, включён ли режим PostGIS"""
    return bool(POSTGIS_DSN) and POSTGIS_SUPPORT


@contextmanager
def postgis_connection():
    """Контекстный менеджер для подключения к PostGIS"""
    if not postgis_enabled():
        raise RuntimeError("PostGIS не настроен")
    conn = psycopg2.connect(POSTGIS_DSN)
    try:
        yield conn
    finally:
        conn.close()


def postgis_identifiers():
    """SQL-идентификаторы для таблиц и колонок PostGIS"""
    return {
        'district_table': sql.Identifier(POSTGIS_DISTRICT_TABLE),
        'green_table': sql.Identifier(POSTGIS_GREEN_TABLE),
        'district_geom': sql.Identifier(POSTGIS_DISTRICT_GEOM),
        'green_geom': sql.Identifier(POSTGIS_GREEN_GEOM),
        'district_name': sql.Identifier(POSTGIS_DISTRICT_NAME),
        'green_name': sql.Identifier(POSTGIS_GREEN_NAME)
    }


def postgis_select(query, params=None):
    """Выполняет SELECT в PostGIS и возвращает список словарей"""
    with postgis_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query, params or [])
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]

    return [dict(zip(columns, row)) for row in rows]


def postgis_unavailable_response():
    return jsonify({
        'error': 'PostGIS не настроен. Установите psycopg2-binary и задайте POSTGIS_DSN.'
    }), 500


def ensure_green_areas_loaded():
    """Гарантирует загрузку зелёных зон в память"""
    global green_areas_data
    if green_areas_data is not None:
        return green_areas_data

    priority_file = os.path.join(DATA_DIR, 'parks_spb.geojson')
    if not os.path.exists(priority_file):
        raise FileNotFoundError('Файл с зелёными зонами не найден')

    load_geodata(priority_file)

    if not green_areas_data:
        raise ValueError('Зелёные зоны не найдены в данных')
    return green_areas_data


def get_cached_area_m2(item):
    """Возвращает площадь с кэшированием для ускорения повторных расчётов"""
    cached_area = item.get('_area_m2')
    if cached_area is not None:
        return cached_area

    area = calculate_area_m2(item['geometry'])
    item['_area_m2'] = area
    return area


def filter_green_areas_by_district(green_areas, district):
    """
    Фильтрует зелёные зоны по району
    Использует проверку: district.contains(green_centroid) для точной фильтрации
    """
    if district is None:
        return green_areas
    
    district_geom = district['geometry']
    filtered = []
    
    for green_area in green_areas:
        green_geom = green_area['geometry']
        
        # Проверяем, находится ли центр зелёной зоны внутри района
        # Это более точный способ, чем intersects (не берём зоны, которые едва касаются границы)
        try:
            centroid = green_geom.centroid
            if district_geom.contains(centroid):
                filtered.append(green_area)
        except Exception:
            # Если не удалось проверить, пропускаем
            continue
    
    return filtered


def is_green_area(feature):
    """
    Определяет, является ли объект зелёной зоной
    Проверяет атрибуты на наличие ключевых слов (парк, лес, газон и т.д.)
    """
    properties = feature.get('properties', {})
    
    # Ключевые слова для определения зелёных зон
    green_keywords = [
        'park', 'parc', 'парк', 'лес', 'forest', 'газон', 'lawn',
        'зелен', 'green', 'сад', 'garden', 'сквер', 'square',
        'рекреац', 'recreation', 'природ', 'nature'
    ]
    
    # Проверяем все значения свойств на наличие ключевых слов
    for key, value in properties.items():
        if isinstance(value, str):
            value_lower = value.lower()
            for keyword in green_keywords:
                if keyword in value_lower:
                    return True
    
    # Если ключевых слов нет, но есть геометрия - считаем зелёной зоной
    if feature.get('geometry'):
        return True
    
    return False


def convert_to_geojson(features):
    """
    Преобразует список объектов с геометрией Shapely в формат GeoJSON
    """
    geojson_features = []
    
    for item in features:
        geom = item['geometry']
        properties = item.get('properties', {})
        
        # Преобразуем геометрию Shapely в GeoJSON
        geojson_geom = mapping(geom)
        
        geojson_features.append({
            'type': 'Feature',
            'geometry': geojson_geom,
            'properties': properties
        })
    
    return {
        'type': 'FeatureCollection',
        'features': geojson_features
    }


def calculate_area_m2(geometry):
    """
    Вычисляет площадь геометрии в квадратных метрах
    Геометрия должна быть в WGS84 (EPSG:4326)
    """
    # Создаём проекцию для вычисления площади в метрах
    # Используем равновеликую проекцию для точного расчёта площади
    geom_4326 = geometry
    
    # Проекция для вычисления площади (Web Mercator или UTM)
    # Для простоты используем проекцию, подходящую для региона
    # В данном случае используем равновеликую проекцию
    project = pyproj.Transformer.from_crs(
        'EPSG:4326',
        'EPSG:3857',  # Web Mercator (для приблизительных расчётов)
        always_xy=True
    ).transform
    
    geom_projected = transform(project, geom_4326)
    
    # Вычисляем площадь в квадратных метрах
    area_m2 = geom_projected.area

    return area_m2


def build_districts_green_stats_response(stats_raw, total_green_area_m2):
    """Формирует ответ для статистики по районам"""
    districts = []

    for item in stats_raw:
        green_area_m2 = item.get('green_area_m2', 0.0)
        district_area_m2 = item.get('district_area_m2', 0.0)
        ratio = item.get('green_ratio_percent', 0.0)
        share = (green_area_m2 / total_green_area_m2 * 100) if total_green_area_m2 > 0 else 0.0

        districts.append({
            'district_name': item.get('district_name'),
            'district_id': item.get('district_id'),
            'green_count': item.get('green_count', 0),
            'green_area_m2': round(green_area_m2, 2),
            'green_area_ha': round(green_area_m2 / 10000, 2),
            'green_area_km2': round(green_area_m2 / 1000000, 2),
            'district_area_m2': round(district_area_m2, 2),
            'district_area_ha': round(district_area_m2 / 10000, 2),
            'district_area_km2': round(district_area_m2 / 1000000, 2),
            'green_ratio_percent': round(ratio, 2),
            'share_of_total_green_percent': round(share, 2)
        })

    districts.sort(
        key=lambda item: (item['green_ratio_percent'], item['green_area_m2']),
        reverse=True
    )

    greenest_district = districts[0] if districts else None

    return {
        'districts': districts,
        'greenest_district': greenest_district,
        'total_green_area_m2': round(total_green_area_m2, 2),
        'total_green_area_ha': round(total_green_area_m2 / 10000, 2),
        'total_green_area_km2': round(total_green_area_m2 / 1000000, 2)
    }


def format_area_summary(area_m2, prefix='area'):
    """Возвращает площадь в разных единицах"""
    area_m2 = float(area_m2 or 0)
    return {
        f'{prefix}_m2': round(area_m2, 2),
        f'{prefix}_ha': round(area_m2 / 10000, 2),
        f'{prefix}_km2': round(area_m2 / 1000000, 2)
    }


def calculate_districts_green_stats_geojson():
    """Расчёт статистики по районам на основе GeoJSON (Shapely)"""
    global districts_green_stats_cache

    if districts_green_stats_cache is not None:
        return districts_green_stats_cache

    green_areas = ensure_green_areas_loaded()
    districts = load_districts()

    if not districts:
        raise ValueError('Районы не найдены в данных')

    stats_raw = []
    total_green_area_m2 = 0.0

    for idx, district in enumerate(districts):
        props = district.get('properties', {})
        district_name = props.get('name', f'Район {idx + 1}')
        district_id = props.get('@id', f'district_{idx}')

        try:
            district_area_m2 = get_cached_area_m2(district)
        except Exception:
            district_area_m2 = 0.0

        green_area_m2 = 0.0
        green_count = 0

        for green_area in filter_green_areas_by_district(green_areas, district):
            try:
                green_area_m2 += get_cached_area_m2(green_area)
                green_count += 1
            except Exception:
                continue

        total_green_area_m2 += green_area_m2
        ratio = (green_area_m2 / district_area_m2 * 100) if district_area_m2 > 0 else 0.0

        stats_raw.append({
            'district_name': district_name,
            'district_id': district_id,
            'green_count': green_count,
            'green_area_m2': green_area_m2,
            'district_area_m2': district_area_m2,
            'green_ratio_percent': ratio
        })

    result = build_districts_green_stats_response(stats_raw, total_green_area_m2)
    districts_green_stats_cache = result
    return result


def calculate_districts_green_stats_postgis():
    """Расчёт статистики по районам через PostGIS"""
    if not postgis_enabled():
        raise RuntimeError('PostGIS не настроен')

    stats_raw = []
    total_green_area_m2 = 0.0

    query = sql.SQL(
        """
        SELECT
            d.{district_name} AS district_name,
            ST_Area(ST_Transform(d.{district_geom}, 3857)) AS district_area_m2,
            COUNT(g.*) AS green_count,
            COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0) AS green_area_m2
        FROM {district_table} d
        LEFT JOIN {green_table} g
            ON ST_Contains(d.{district_geom}, ST_Centroid(g.{green_geom}))
        GROUP BY d.{district_name}, d.{district_geom}
        """
    ).format(
        district_name=sql.Identifier(POSTGIS_DISTRICT_NAME),
        district_geom=sql.Identifier(POSTGIS_DISTRICT_GEOM),
        green_geom=sql.Identifier(POSTGIS_GREEN_GEOM),
        district_table=sql.Identifier(POSTGIS_DISTRICT_TABLE),
        green_table=sql.Identifier(POSTGIS_GREEN_TABLE)
    )

    with postgis_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query)
            rows = cursor.fetchall()

    for row in rows:
        district_name, district_area_m2, green_count, green_area_m2 = row
        district_area_m2 = float(district_area_m2 or 0)
        green_area_m2 = float(green_area_m2 or 0)
        green_count = int(green_count or 0)

        ratio = (green_area_m2 / district_area_m2 * 100) if district_area_m2 > 0 else 0.0
        total_green_area_m2 += green_area_m2

        stats_raw.append({
            'district_name': district_name,
            'district_id': None,
            'green_count': green_count,
            'green_area_m2': green_area_m2,
            'district_area_m2': district_area_m2,
            'green_ratio_percent': ratio
        })

    return build_districts_green_stats_response(stats_raw, total_green_area_m2)


def get_districts_green_stats():
    """Возвращает статистику по районам и источник данных"""
    if postgis_enabled():
        return calculate_districts_green_stats_postgis(), 'postgis'
    return calculate_districts_green_stats_geojson(), 'geojson'


@app.route('/')
def index():
    """Главная страница с картой"""
    return render_template('index.html')


@app.route('/districts', methods=['GET'])
def get_districts():
    """
    Эндпоинт для получения списка районов для выпадающего списка
    Возвращает список с id и name каждого района
    """
    try:
        districts = load_districts()
        
        districts_list = []
        for idx, district in enumerate(districts):
            props = district.get('properties', {})
            name = props.get('name', f'Район {idx + 1}')
            district_id = props.get('@id', f'district_{idx}')
            
            districts_list.append({
                'id': district_id,
                'name': name
            })
        
        return jsonify(districts_list)
    except Exception as e:
        return jsonify({
            'error': f'Ошибка при загрузке районов: {str(e)}'
        }), 500


@app.route('/green-areas', methods=['GET'])
def get_green_areas():
    """
    Эндпоинт для получения зелёных зон в формате GeoJSON
    Параметры:
    - district: имя или ID района (опционально) - фильтрует зоны по району
    """
    from flask import request
    
    global green_areas_data
    
    # Загружаем все зелёные зоны в кэш, если ещё не загружены
    if green_areas_data is None:
        priority_file = os.path.join(DATA_DIR, 'parks_spb.geojson')
        
        if not os.path.exists(priority_file):
            return jsonify({
                'error': 'Файл с зелёными зонами не найден'
            }), 404
        
        try:
            load_geodata(priority_file)
        except Exception as e:
            return jsonify({
                'error': f'Ошибка при загрузке данных: {str(e)}'
            }), 500
    
    if not green_areas_data:
        return jsonify({
            'error': 'Зелёные зоны не найдены в данных'
        }), 404
    
    # Получаем параметр района из запроса
    district_param = request.args.get('district', default=None, type=str)
    
    # Если указан район, фильтруем зоны
    if district_param:
        district = get_district_by_name_or_id(district_param)
        if district is None:
            return jsonify({
                'error': f'Район "{district_param}" не найден'
            }), 404
        
        filtered_areas = filter_green_areas_by_district(green_areas_data, district)
        geojson = convert_to_geojson(filtered_areas)
    else:
        # Если район не указан, возвращаем все зоны
        geojson = convert_to_geojson(green_areas_data)
    
    return jsonify(geojson)


@app.route('/buffer', methods=['GET'])
def get_buffer():
    """
    Эндпоинт для построения буфера вокруг зелёных зон
    Параметры:
    - distance: расстояние буфера в метрах (по умолчанию 50)
    - district: имя или ID района (опционально) - фильтрует зоны по району
    """
    from flask import request
    
    global green_areas_data
    
    if green_areas_data is None:
        return jsonify({
            'error': 'Данные не загружены'
        }), 404
    
    # Получаем параметры из запроса
    distance_m = request.args.get('distance', default=50, type=float)
    district_param = request.args.get('district', default=None, type=str)
    
    # Фильтруем зоны по району, если указан
    areas_to_process = green_areas_data
    if district_param:
        district = get_district_by_name_or_id(district_param)
        if district is None:
            return jsonify({
                'error': f'Район "{district_param}" не найден'
            }), 404
        areas_to_process = filter_green_areas_by_district(green_areas_data, district)
    
    if not areas_to_process:
        return jsonify({
            'error': 'Зелёные зоны не найдены для выбранного района'
        }), 404
    
    buffered_features = []
    
    for item in areas_to_process:
        geom = item['geometry']
        
        # Строим буфер с точным преобразованием координат
        # Для точного построения буфера в метрах преобразуем геометрию
        # в метрическую проекцию, строим буфер, затем возвращаем в WGS84
        try:
            # Получаем центр геометрии для определения подходящей проекции
            centroid = geom.centroid
            lon, lat = centroid.x, centroid.y
            
            # Используем UTM проекцию для более точных вычислений
            # Определяем зону UTM (упрощённо для средних широт России)
            utm_zone = int((lon + 180) / 6) + 1
            utm_crs = f'EPSG:326{utm_zone:02d}'  # UTM для северного полушария
            
            # Преобразуем в метрическую проекцию
            project_to_utm = pyproj.Transformer.from_crs(
                'EPSG:4326', utm_crs, always_xy=True
            ).transform
            
            project_to_wgs84 = pyproj.Transformer.from_crs(
                utm_crs, 'EPSG:4326', always_xy=True
            ).transform
            
            # Преобразуем геометрию в UTM
            geom_utm = transform(project_to_utm, geom)
            
            # Строим буфер в метрах
            buffered_geom_utm = geom_utm.buffer(distance_m)
            
            # Преобразуем обратно в WGS84
            buffered_geom = transform(project_to_wgs84, buffered_geom_utm)
            
            buffered_features.append({
                'geometry': buffered_geom,
                'properties': item.get('properties', {})
            })
        except Exception as e:
            # Если ошибка при построении буфера, используем упрощённый метод
            # Преобразуем расстояние из метров в градусы (приблизительно)
            distance_deg = distance_m / 111000
            try:
                buffered_geom = geom.buffer(distance_deg)
                buffered_features.append({
                    'geometry': buffered_geom,
                    'properties': item.get('properties', {})
                })
            except:
                # Если и это не сработало, пропускаем объект
                continue
    
    if not buffered_features:
        return jsonify({
            'error': 'Не удалось построить буферы'
        }), 500
    
    geojson = convert_to_geojson(buffered_features)
    return jsonify(geojson)


@app.route('/stats', methods=['GET'])
def get_stats():
    """
    Эндпоинт для получения статистики по зелёным зонам
    Параметры:
    - district: имя или ID района (опционально) - фильтрует зоны по району
    Возвращает: суммарную площадь, количество объектов
    """
    from flask import request
    
    global green_areas_data
    
    if green_areas_data is None:
        return jsonify({
            'error': 'Данные не загружены'
        }), 404
    
    # Получаем параметр района из запроса
    district_param = request.args.get('district', default=None, type=str)
    
    # Фильтруем зоны по району, если указан
    areas_to_process = green_areas_data
    if district_param:
        district = get_district_by_name_or_id(district_param)
        if district is None:
            return jsonify({
                'error': f'Район "{district_param}" не найден'
            }), 404
        areas_to_process = filter_green_areas_by_district(green_areas_data, district)
    
    if not areas_to_process:
        return jsonify({
            'error': 'Зелёные зоны не найдены для выбранного района'
        }), 404
    
    total_area_m2 = 0
    count = len(areas_to_process)
    
    for item in areas_to_process:
        geom = item['geometry']
        try:
            area = calculate_area_m2(geom)
            total_area_m2 += area
        except Exception as e:
            # Если не удалось вычислить площадь, пропускаем
            continue
    
    # Преобразуем площадь в гектары и квадратные километры
    total_area_ha = total_area_m2 / 10000
    total_area_km2 = total_area_m2 / 1000000
    average_area_m2 = total_area_m2 / count if count > 0 else 0
    average_area_ha = average_area_m2 / 10000
    
    # Определяем название района для отображения
    district_name = "Все районы"
    if district_param:
        district = get_district_by_name_or_id(district_param)
        if district:
            district_name = district.get('properties', {}).get('name', district_param)
    
    stats = {
        'district_name': district_name,
        'count': count,
        'total_area_m2': round(total_area_m2, 2),
        'total_area_ha': round(total_area_ha, 2),
        'total_area_km2': round(total_area_km2, 2),
        'average_area_m2': round(average_area_m2, 2),
        'average_area_ha': round(average_area_ha, 2)
    }
    
    return jsonify(stats)


@app.route('/districts-green-ratio', methods=['GET'])
def get_districts_green_ratio():
    """
    Эндпоинт для получения соотношения зелёных зон по районам
    Возвращает список районов с площадями и долями,
    а также статистику самого зелёного района
    """
    try:
        stats_data, source = get_districts_green_stats()
        response = {
            'source': source,
            'districts': stats_data.get('districts', []),
            'greenest_district': stats_data.get('greenest_district'),
            'total_green_area_m2': stats_data.get('total_green_area_m2'),
            'total_green_area_ha': stats_data.get('total_green_area_ha'),
            'total_green_area_km2': stats_data.get('total_green_area_km2')
        }
        return jsonify(response)
    except Exception as e:
        return jsonify({
            'error': f'Ошибка при расчёте соотношения по районам: {str(e)}'
        }), 500


@app.route('/db/districts', methods=['GET'])
def db_districts():
    """PostGIS: список районов с площадями"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    limit = request.args.get('limit', default=50, type=int)
    limit = max(1, min(limit, 500))

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT d.{district_name} AS district_name,
               ST_Area(ST_Transform(d.{district_geom}, 3857)) AS district_area_m2
        FROM {district_table} d
        ORDER BY district_area_m2 DESC
        LIMIT %s
        """
    ).format(**idents)

    try:
        rows = postgis_select(query, [limit])
        response = []
        for row in rows:
            district_name = row.get('district_name') or 'Без названия'
            area_m2 = row.get('district_area_m2')
            response.append({
                'district_name': district_name,
                **format_area_summary(area_m2, 'district_area')
            })
        return jsonify(response)
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/green-areas', methods=['GET'])
def db_green_areas():
    """PostGIS: список зелёных зон с площадями"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    limit = request.args.get('limit', default=50, type=int)
    limit = max(1, min(limit, 500))
    name_filter = request.args.get('name', default=None, type=str)

    idents = postgis_identifiers()
    where_sql = sql.SQL("")
    params = []
    if name_filter:
        where_sql = sql.SQL("WHERE g.{green_name} ILIKE %s").format(
            green_name=idents['green_name']
        )
        params.append(f"%{name_filter}%")

    params.append(limit)

    query = sql.SQL(
        """
        SELECT COALESCE(g.{green_name}, 'Без названия') AS green_name,
               ST_Area(ST_Transform(g.{green_geom}, 3857)) AS green_area_m2
        FROM {green_table} g
        {where_clause}
        ORDER BY green_area_m2 DESC
        LIMIT %s
        """
    ).format(
        green_name=idents['green_name'],
        green_geom=idents['green_geom'],
        green_table=idents['green_table'],
        where_clause=where_sql
    )

    try:
        rows = postgis_select(query, params)
        response = []
        for row in rows:
            area_m2 = row.get('green_area_m2')
            response.append({
                'green_name': row.get('green_name') or 'Без названия',
                **format_area_summary(area_m2, 'green_area')
            })
        return jsonify(response)
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/districts/green-summary', methods=['GET'])
def db_district_green_summary():
    """PostGIS: статистика зелёных зон по конкретному району"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    district_name = request.args.get('district', default=None, type=str)
    if not district_name:
        return jsonify({'error': 'Укажите параметр district'}), 400

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT d.{district_name} AS district_name,
               COUNT(g.*) AS green_count,
               COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0) AS green_area_m2
        FROM {district_table} d
        LEFT JOIN {green_table} g
          ON ST_Contains(d.{district_geom}, ST_Centroid(g.{green_geom}))
        WHERE d.{district_name} = %s
        GROUP BY d.{district_name}
        """
    ).format(
        district_name=idents['district_name'],
        district_geom=idents['district_geom'],
        green_geom=idents['green_geom'],
        district_table=idents['district_table'],
        green_table=idents['green_table']
    )

    try:
        rows = postgis_select(query, [district_name])
        if not rows:
            return jsonify({'error': f'Район "{district_name}" не найден'}), 404
        row = rows[0]
        return jsonify({
            'district_name': row.get('district_name') or district_name,
            'green_count': int(row.get('green_count') or 0),
            **format_area_summary(row.get('green_area_m2'), 'green_area')
        })
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/districts/green-ratio', methods=['GET'])
def db_districts_green_ratio():
    """PostGIS: соотношение зелёных зон по всем районам"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT
            d.{district_name} AS district_name,
            ST_Area(ST_Transform(d.{district_geom}, 3857)) AS district_area_m2,
            COUNT(g.*) AS green_count,
            COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0) AS green_area_m2,
            CASE
                WHEN ST_Area(ST_Transform(d.{district_geom}, 3857)) > 0
                THEN COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0)
                     / ST_Area(ST_Transform(d.{district_geom}, 3857)) * 100
                ELSE 0
            END AS green_ratio_percent
        FROM {district_table} d
        LEFT JOIN {green_table} g
          ON ST_Contains(d.{district_geom}, ST_Centroid(g.{green_geom}))
        GROUP BY d.{district_name}, d.{district_geom}
        ORDER BY green_ratio_percent DESC
        """
    ).format(
        district_name=idents['district_name'],
        district_geom=idents['district_geom'],
        green_geom=idents['green_geom'],
        district_table=idents['district_table'],
        green_table=idents['green_table']
    )

    try:
        rows = postgis_select(query)
        response = []
        for row in rows:
            response.append({
                'district_name': row.get('district_name') or 'Без названия',
                'green_count': int(row.get('green_count') or 0),
                **format_area_summary(row.get('district_area_m2'), 'district_area'),
                **format_area_summary(row.get('green_area_m2'), 'green_area'),
                'green_ratio_percent': round(float(row.get('green_ratio_percent') or 0), 2)
            })
        return jsonify(response)
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/districts/greenest', methods=['GET'])
def db_greenest_district():
    """PostGIS: самый зелёный район по доле зелени"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT
            d.{district_name} AS district_name,
            ST_Area(ST_Transform(d.{district_geom}, 3857)) AS district_area_m2,
            COUNT(g.*) AS green_count,
            COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0) AS green_area_m2,
            CASE
                WHEN ST_Area(ST_Transform(d.{district_geom}, 3857)) > 0
                THEN COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0)
                     / ST_Area(ST_Transform(d.{district_geom}, 3857)) * 100
                ELSE 0
            END AS green_ratio_percent
        FROM {district_table} d
        LEFT JOIN {green_table} g
          ON ST_Contains(d.{district_geom}, ST_Centroid(g.{green_geom}))
        GROUP BY d.{district_name}, d.{district_geom}
        ORDER BY green_ratio_percent DESC
        LIMIT 1
        """
    ).format(
        district_name=idents['district_name'],
        district_geom=idents['district_geom'],
        green_geom=idents['green_geom'],
        district_table=idents['district_table'],
        green_table=idents['green_table']
    )

    try:
        rows = postgis_select(query)
        if not rows:
            return jsonify({'error': 'Районы не найдены'}), 404
        row = rows[0]
        return jsonify({
            'district_name': row.get('district_name') or 'Без названия',
            'green_count': int(row.get('green_count') or 0),
            **format_area_summary(row.get('district_area_m2'), 'district_area'),
            **format_area_summary(row.get('green_area_m2'), 'green_area'),
            'green_ratio_percent': round(float(row.get('green_ratio_percent') or 0), 2)
        })
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/districts/top', methods=['GET'])
def db_top_districts():
    """PostGIS: топ районов по доле зелени или по площади"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    limit = request.args.get('limit', default=5, type=int)
    limit = max(1, min(limit, 50))
    order_by = request.args.get('by', default='ratio', type=str)

    order_field = 'green_ratio_percent' if order_by == 'ratio' else 'green_area_m2'

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT
            d.{district_name} AS district_name,
            ST_Area(ST_Transform(d.{district_geom}, 3857)) AS district_area_m2,
            COUNT(g.*) AS green_count,
            COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0) AS green_area_m2,
            CASE
                WHEN ST_Area(ST_Transform(d.{district_geom}, 3857)) > 0
                THEN COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0)
                     / ST_Area(ST_Transform(d.{district_geom}, 3857)) * 100
                ELSE 0
            END AS green_ratio_percent
        FROM {district_table} d
        LEFT JOIN {green_table} g
          ON ST_Contains(d.{district_geom}, ST_Centroid(g.{green_geom}))
        GROUP BY d.{district_name}, d.{district_geom}
        ORDER BY {order_field} DESC
        LIMIT %s
        """
    ).format(
        district_name=idents['district_name'],
        district_geom=idents['district_geom'],
        green_geom=idents['green_geom'],
        district_table=idents['district_table'],
        green_table=idents['green_table'],
        order_field=sql.SQL(order_field)
    )

    try:
        rows = postgis_select(query, [limit])
        response = []
        for row in rows:
            response.append({
                'district_name': row.get('district_name') or 'Без названия',
                'green_count': int(row.get('green_count') or 0),
                **format_area_summary(row.get('district_area_m2'), 'district_area'),
                **format_area_summary(row.get('green_area_m2'), 'green_area'),
                'green_ratio_percent': round(float(row.get('green_ratio_percent') or 0), 2)
            })
        return jsonify(response)
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/green-areas/nearest', methods=['GET'])
def db_green_areas_nearest():
    """PostGIS: ближайшая зелёная зона к точке"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    lat = request.args.get('lat', type=float)
    lon = request.args.get('lon', type=float)
    if lat is None or lon is None:
        return jsonify({'error': 'Укажите параметры lat и lon'}), 400

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT COALESCE(g.{green_name}, 'Без названия') AS green_name,
               ST_Distance(
                   ST_Transform(g.{green_geom}, 3857),
                   ST_Transform(ST_SetSRID(ST_Point(%s, %s), 4326), 3857)
               ) AS distance_m
        FROM {green_table} g
        ORDER BY g.{green_geom} <-> ST_SetSRID(ST_Point(%s, %s), 4326)
        LIMIT 1
        """
    ).format(
        green_name=idents['green_name'],
        green_geom=idents['green_geom'],
        green_table=idents['green_table']
    )

    try:
        rows = postgis_select(query, [lon, lat, lon, lat])
        if not rows:
            return jsonify({'error': 'Зелёные зоны не найдены'}), 404
        row = rows[0]
        return jsonify({
            'green_name': row.get('green_name') or 'Без названия',
            'distance_m': round(float(row.get('distance_m') or 0), 2)
        })
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/green-areas/bbox', methods=['GET'])
def db_green_areas_bbox():
    """PostGIS: зелёные зоны внутри bbox"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    min_lon = request.args.get('min_lon', type=float)
    min_lat = request.args.get('min_lat', type=float)
    max_lon = request.args.get('max_lon', type=float)
    max_lat = request.args.get('max_lat', type=float)

    if None in (min_lon, min_lat, max_lon, max_lat):
        return jsonify({'error': 'Укажите параметры min_lon, min_lat, max_lon, max_lat'}), 400
    if min_lon >= max_lon or min_lat >= max_lat:
        return jsonify({'error': 'Некорректный bbox'}), 400

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT COUNT(*) AS green_count,
               COALESCE(SUM(ST_Area(ST_Transform(g.{green_geom}, 3857))), 0) AS green_area_m2
        FROM {green_table} g
        WHERE g.{green_geom} && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
        """
    ).format(
        green_geom=idents['green_geom'],
        green_table=idents['green_table']
    )

    try:
        rows = postgis_select(query, [min_lon, min_lat, max_lon, max_lat])
        row = rows[0] if rows else {}
        return jsonify({
            'green_count': int(row.get('green_count') or 0),
            **format_area_summary(row.get('green_area_m2'), 'green_area')
        })
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/green-areas/buffer-area', methods=['GET'])
def db_green_areas_buffer_area():
    """PostGIS: суммарная площадь буферов вокруг зелёных зон"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    distance = request.args.get('distance', default=50, type=float)
    if distance <= 0:
        return jsonify({'error': 'Параметр distance должен быть > 0'}), 400

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT COUNT(*) AS green_count,
               COALESCE(SUM(ST_Area(ST_Buffer(ST_Transform(g.{green_geom}, 3857), %s))), 0)
                   AS buffer_area_m2
        FROM {green_table} g
        """
    ).format(
        green_geom=idents['green_geom'],
        green_table=idents['green_table']
    )

    try:
        rows = postgis_select(query, [distance])
        row = rows[0] if rows else {}
        return jsonify({
            'green_count': int(row.get('green_count') or 0),
            **format_area_summary(row.get('buffer_area_m2'), 'buffer_area')
        })
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


@app.route('/db/districts/green-intersection', methods=['GET'])
def db_districts_green_intersection():
    """PostGIS: площадь пересечения зелёных зон с районом"""
    if not postgis_enabled():
        return postgis_unavailable_response()

    from flask import request

    district_name = request.args.get('district', default=None, type=str)
    if not district_name:
        return jsonify({'error': 'Укажите параметр district'}), 400

    idents = postgis_identifiers()
    query = sql.SQL(
        """
        SELECT d.{district_name} AS district_name,
               COUNT(g.*) AS green_count,
               COALESCE(SUM(
                   ST_Area(ST_Transform(ST_Intersection(d.{district_geom}, g.{green_geom}), 3857))
               ), 0) AS intersection_area_m2
        FROM {district_table} d
        JOIN {green_table} g
          ON ST_Intersects(d.{district_geom}, g.{green_geom})
        WHERE d.{district_name} = %s
        GROUP BY d.{district_name}
        """
    ).format(
        district_name=idents['district_name'],
        district_geom=idents['district_geom'],
        green_geom=idents['green_geom'],
        district_table=idents['district_table'],
        green_table=idents['green_table']
    )

    try:
        rows = postgis_select(query, [district_name])
        if not rows:
            return jsonify({'error': f'Район "{district_name}" не найден'}), 404
        row = rows[0]
        return jsonify({
            'district_name': row.get('district_name') or district_name,
            'green_count': int(row.get('green_count') or 0),
            **format_area_summary(row.get('intersection_area_m2'), 'intersection_area')
        })
    except Exception as e:
        return jsonify({'error': f'Ошибка PostGIS: {str(e)}'}), 500


def initialize_data():
    """
    Инициализация и кэширование данных при старте приложения
    """
    global green_areas_data, districts_data
    
    print("Загрузка данных в кэш...")

    if POSTGIS_DSN and not POSTGIS_SUPPORT:
        print("  ⚠ POSTGIS_DSN задан, но psycopg2 не установлен")
    if postgis_enabled():
        print("  ✓ PostGIS режим включён")
    
    # Загружаем зелёные зоны
    parks_file = os.path.join(DATA_DIR, 'parks_spb.geojson')
    if os.path.exists(parks_file):
        try:
            load_geodata(parks_file)
            print(f"  ✓ Загружено зелёных зон: {len(green_areas_data)}")
        except Exception as e:
            print(f"  ⚠ Ошибка при загрузке зелёных зон: {e}")
    else:
        print(f"  ⚠ Файл {parks_file} не найден")
    
    # Загружаем районы
    districts_file = os.path.join(DATA_DIR, 'districts_spb.geojson')
    if os.path.exists(districts_file):
        try:
            load_districts()
            print(f"  ✓ Загружено районов: {len(districts_data)}")
        except Exception as e:
            print(f"  ⚠ Ошибка при загрузке районов: {e}")
    else:
        print(f"  ⚠ Файл {districts_file} не найден")


if __name__ == '__main__':
    # Создаём директорию для данных, если её нет
    if not os.path.exists(DATA_DIR):
        os.makedirs(DATA_DIR)
    
    print("=" * 50)
    print("Веб-приложение для анализа зелёных зон города")
    print("=" * 50)
    print(f"\nДанные должны быть размещены в папке: {DATA_DIR}/")
    
    # Инициализируем и кэшируем данные при старте
    initialize_data()
    
    print("\nПоддерживаемые форматы:")
    print("  ✓ GeoJSON (.geojson, .json) - работает всегда")
    if SHAPEFILE_SUPPORT:
        print("  ✓ Shapefile (.shp) - поддерживается")
    else:
        print("  ⚠ Shapefile (.shp) - не поддерживается (требуется GDAL)")
        print("    Для установки GDAL см. файл INSTALL_GDAL.md")
    port = get_server_port()
    print(f"\nЗапуск сервера на http://127.0.0.1:{port}")
    print("=" * 50)
    
    app.run(debug=True, host='0.0.0.0', port=port)
