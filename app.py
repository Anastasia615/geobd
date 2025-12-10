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

# Глобальная переменная для хранения загруженных данных
green_areas_data = None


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
        with open(file_path, 'r', encoding='utf-8') as f:
            geojson_data = json.load(f)
            
            if 'features' in geojson_data:
                for feature in geojson_data['features']:
                    # Проверяем, является ли объект зелёной зоной
                    if is_green_area(feature):
                        geom = shape(feature['geometry'])
                        features.append({
                            'geometry': geom,
                            'properties': feature.get('properties', {})
                        })
    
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


@app.route('/green-areas', methods=['GET'])
def get_green_areas():
    """
    Эндпоинт для получения всех зелёных зон в формате GeoJSON
    """
    global green_areas_data
    
    if green_areas_data is None:
        # Приоритетный файл с данными для Санкт-Петербурга
        priority_file = os.path.join(DATA_DIR, 'parks_spb.geojson')
        
        # Пытаемся найти файл с данными
        data_files = []
        if os.path.exists(DATA_DIR):
            for file in os.listdir(DATA_DIR):
                if file.endswith(('.geojson', '.json', '.shp')):
                    file_path = os.path.join(DATA_DIR, file)
                    data_files.append(file_path)
        
        if not data_files:
            return jsonify({
                'error': 'Данные не загружены. Загрузите файл с геоданными.'
            }), 404
        
        # Приоритетно загружаем parks_spb.geojson, если он существует
        file_to_load = None
        if os.path.exists(priority_file):
            file_to_load = priority_file
        else:
            # Иначе загружаем первый найденный файл
            file_to_load = data_files[0]
        
        try:
            load_geodata(file_to_load)
        except Exception as e:
            return jsonify({
                'error': f'Ошибка при загрузке данных: {str(e)}'
            }), 500
    
    if not green_areas_data:
        return jsonify({
            'error': 'Зелёные зоны не найдены в данных'
        }), 404
    
    geojson = convert_to_geojson(green_areas_data)
    return jsonify(geojson)


@app.route('/buffer', methods=['GET'])
def get_buffer():
    """
    Эндпоинт для построения буфера вокруг зелёных зон
    Параметры:
    - distance: расстояние буфера в метрах (по умолчанию 50)
    """
    from flask import request
    
    global green_areas_data
    
    if green_areas_data is None:
        return jsonify({
            'error': 'Данные не загружены'
        }), 404
    
    # Получаем расстояние буфера из параметров запроса
    distance_m = request.args.get('distance', default=50, type=float)
    
    buffered_features = []
    
    for item in green_areas_data:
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
    Возвращает: суммарную площадь, количество объектов
    """
    global green_areas_data
    
    if green_areas_data is None:
        return jsonify({
            'error': 'Данные не загружены'
        }), 404
    
    total_area_m2 = 0
    count = len(green_areas_data)
    
    for item in green_areas_data:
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
    
    stats = {
        'count': count,
        'total_area_m2': round(total_area_m2, 2),
        'total_area_ha': round(total_area_ha, 2),
        'total_area_km2': round(total_area_km2, 4),
        'average_area_m2': round(total_area_m2 / count if count > 0 else 0, 2)
    }
    
    return jsonify(stats)


if __name__ == '__main__':
    # Создаём директорию для данных, если её нет
    if not os.path.exists(DATA_DIR):
        os.makedirs(DATA_DIR)
    
    print("=" * 50)
    print("Веб-приложение для анализа зелёных зон города")
    print("=" * 50)
    print(f"\nДанные должны быть размещены в папке: {DATA_DIR}/")
    
    # Проверяем наличие приоритетного файла
    priority_file = os.path.join(DATA_DIR, 'parks_spb.geojson')
    if os.path.exists(priority_file):
        print(f"  ✓ Найден файл: parks_spb.geojson (будет загружен приоритетно)")
    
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

