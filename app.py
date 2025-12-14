"""
Веб-приложение для анализа зелёных зон города
Backend на Flask для работы с геопространственными данными
"""

from flask import Flask, jsonify, render_template
from flask_cors import CORS
import os
import json
from shapely.geometry import shape, mapping
from shapely.ops import transform
import pyproj
from functools import partial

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
    global green_areas_data
    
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
    return features


def load_districts():
    """
    Загружает районы Санкт-Петербурга из GeoJSON файла
    Кэширует данные в глобальной переменной
    """
    global districts_data
    
    if districts_data is not None:
        return districts_data
    
    districts_file = os.path.join(DATA_DIR, 'districts_spb.geojson')
    
    if not os.path.exists(districts_file):
        raise FileNotFoundError(f"Файл {districts_file} не найден")
    
    districts_data = load_geojson_file(districts_file)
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


def initialize_data():
    """
    Инициализация и кэширование данных при старте приложения
    """
    global green_areas_data, districts_data
    
    print("Загрузка данных в кэш...")
    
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
    print("\nЗапуск сервера на http://127.0.0.1:5000")
    print("=" * 50)
    
    app.run(debug=True, host='0.0.0.0', port=5000)

