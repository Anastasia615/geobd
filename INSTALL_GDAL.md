# Установка GDAL на Windows (опционально)

GDAL требуется только для работы с файлами Shapefile. Если вы используете только GeoJSON, GDAL не нужен.

## Способ 1: Использование conda (рекомендуется)

Если у вас установлен Anaconda или Miniconda:

```bash
conda install -c conda-forge gdal fiona
```

## Способ 2: Предкомпилированные wheel-файлы

1. Определите версию Python:
   ```bash
   python --version
   ```

2. Определите архитектуру (обычно `win_amd64` для 64-bit):
   ```bash
   python -c "import platform; print(platform.machine())"
   ```

3. Скачайте соответствующий wheel-файл с:
   https://www.lfd.uci.edu/~gohlke/pythonlibs/#gdal

4. Установите:
   ```bash
   pip install путь_к_файлу/GDAL-3.7.3-cp312-cp312-win_amd64.whl
   pip install fiona
   ```

## Способ 3: OSGeo4W

1. Скачайте и установите OSGeo4W с https://trac.osgeo.org/osgeo4w/

2. Добавьте пути в переменную окружения PATH:
   - `C:\OSGeo4W\bin`
   - `C:\OSGeo4W\apps\gdal\python`

3. Установите через pip:
   ```bash
   pip install gdal fiona
   ```

## Способ 4: Использовать только GeoJSON (без GDAL)

Если у вас возникают проблемы с установкой GDAL, просто используйте формат GeoJSON для ваших данных. Приложение полностью работает без GDAL, если используются только GeoJSON файлы.

## Проверка установки

После установки проверьте:

```bash
python -c "import gdal; print('GDAL установлен успешно')"
python -c "import fiona; print('Fiona установлена успешно')"
```


