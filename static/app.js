/**
 * JavaScript для работы с картой Leaflet и API
 * Обработка загрузки данных, отображение на карте, построение буферов
 */

// Инициализация карты
const map = L.map('map').setView([59.9343, 30.3351], 12); // Санкт-Петербург по умолчанию

// Добавление слоя OpenStreetMap
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© OpenStreetMap contributors',
    maxZoom: 19
}).addTo(map);

// Глобальные переменные для слоёв
let greenAreasLayer = null;
let bufferLayer = null;

// Базовый URL API
const API_BASE = 'http://127.0.0.1:5000';

/**
 * Отображение сообщения о статусе
 */
function showStatus(message, type = 'info') {
    const statusDiv = document.getElementById('status-message');
    statusDiv.className = `status-message status-${type}`;
    statusDiv.textContent = message;
    statusDiv.style.display = 'block';
    
    // Автоматически скрыть через 5 секунд для информационных сообщений
    if (type === 'info' || type === 'success') {
        setTimeout(() => {
            statusDiv.style.display = 'none';
        }, 5000);
    }
}

/**
 * Загрузка зелёных зон с сервера и отображение на карте
 */
async function loadGreenAreas() {
    try {
        showStatus('Загрузка зелёных зон...', 'info');
        
        const response = await fetch(`${API_BASE}/green-areas`);
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Ошибка при загрузке данных');
        }
        
        const geojson = await response.json();
        
        // Удаляем предыдущий слой, если он есть
        if (greenAreasLayer) {
            map.removeLayer(greenAreasLayer);
        }
        
        // Создаём новый слой с зелёными зонами
        greenAreasLayer = L.geoJSON(geojson, {
            style: {
                color: '#2d8659',
                weight: 2,
                opacity: 0.8,
                fillColor: '#4caf50',
                fillOpacity: 0.4
            },
            onEachFeature: function(feature, layer) {
                // Добавляем всплывающую подсказку при клике
                if (feature.properties) {
                    const props = feature.properties;
                    let popupContent = '<b>Зелёная зона</b><br>';
                    
                    // Добавляем информацию из свойств
                    for (const [key, value] of Object.entries(props)) {
                        if (value !== null && value !== undefined) {
                            popupContent += `${key}: ${value}<br>`;
                        }
                    }
                    
                    layer.bindPopup(popupContent);
                }
            }
        }).addTo(map);
        
        // Автоматически подстраиваем границы карты под загруженные данные
        map.fitBounds(greenAreasLayer.getBounds(), {
            padding: [50, 50]
        });
        
        showStatus(`Загружено объектов: ${geojson.features.length}`, 'success');
        
    } catch (error) {
        console.error('Ошибка при загрузке зелёных зон:', error);
        showStatus(`Ошибка: ${error.message}`, 'error');
    }
}

/**
 * Построение и отображение буфера вокруг зелёных зон
 */
async function showBuffer() {
    try {
        const distance = document.getElementById('buffer-distance').value;
        
        if (!distance || distance <= 0) {
            showStatus('Введите корректное расстояние для буфера', 'error');
            return;
        }
        
        showStatus(`Построение буфера ${distance} м...`, 'info');
        
        const response = await fetch(`${API_BASE}/buffer?distance=${distance}`);
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Ошибка при построении буфера');
        }
        
        const geojson = await response.json();
        
        // Удаляем предыдущий слой буфера, если он есть
        if (bufferLayer) {
            map.removeLayer(bufferLayer);
        }
        
        // Создаём новый слой с буферами
        bufferLayer = L.geoJSON(geojson, {
            style: {
                color: '#2196F3',
                weight: 2,
                opacity: 0.6,
                fillColor: '#64B5F6',
                fillOpacity: 0.3,
                dashArray: '5, 5'
            },
            onEachFeature: function(feature, layer) {
                layer.bindPopup(`Буфер ${distance} м вокруг зелёной зоны`);
            }
        }).addTo(map);
        
        showStatus(`Буфер построен для ${geojson.features.length} объектов`, 'success');
        
    } catch (error) {
        console.error('Ошибка при построении буфера:', error);
        showStatus(`Ошибка: ${error.message}`, 'error');
    }
}

/**
 * Скрытие слоя буфера
 */
function hideBuffer() {
    if (bufferLayer) {
        map.removeLayer(bufferLayer);
        bufferLayer = null;
        showStatus('Буфер скрыт', 'info');
    }
}

/**
 * Очистка карты от всех слоёв
 */
function clearMap() {
    if (greenAreasLayer) {
        map.removeLayer(greenAreasLayer);
        greenAreasLayer = null;
    }
    
    if (bufferLayer) {
        map.removeLayer(bufferLayer);
        bufferLayer = null;
    }
    
    showStatus('Карта очищена', 'info');
    
    // Скрываем статистику
    document.getElementById('stats-panel').style.display = 'none';
}

/**
 * Загрузка и отображение статистики
 */
async function loadStats() {
    try {
        showStatus('Загрузка статистики...', 'info');
        
        const response = await fetch(`${API_BASE}/stats`);
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Ошибка при загрузке статистики');
        }
        
        const stats = await response.json();
        
        // Форматируем числа для отображения
        function formatNumber(num) {
            return new Intl.NumberFormat('ru-RU', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            }).format(num);
        }
        
        // Создаём HTML для статистики
        const statsHTML = `
            <div class="stat-item">
                <span class="stat-label">Количество объектов:</span>
                <span class="stat-value">${stats.count}</span>
            </div>
            <div class="stat-item">
                <span class="stat-label">Общая площадь:</span>
                <span class="stat-value">${formatNumber(stats.total_area_ha)} га</span>
            </div>
            <div class="stat-item">
                <span class="stat-label">Общая площадь:</span>
                <span class="stat-value">${formatNumber(stats.total_area_km2)} км²</span>
            </div>
            <div class="stat-item">
                <span class="stat-label">Средняя площадь:</span>
                <span class="stat-value">${formatNumber(stats.average_area_m2)} м²</span>
            </div>
        `;
        
        document.getElementById('stats-content').innerHTML = statsHTML;
        document.getElementById('stats-panel').style.display = 'block';
        
        showStatus('Статистика загружена', 'success');
        
    } catch (error) {
        console.error('Ошибка при загрузке статистики:', error);
        showStatus(`Ошибка: ${error.message}`, 'error');
    }
}

// Автоматическая загрузка данных при загрузке страницы
window.addEventListener('load', function() {
    // Небольшая задержка для инициализации карты
    setTimeout(() => {
        loadGreenAreas();
    }, 500);
});

