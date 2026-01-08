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

// Текущий выбранный район
let selectedDistrict = null;

// Базовый URL API
const API_BASE = window.location.origin;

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
 * Форматирование чисел
 */
function formatNumber(num, decimals = 2) {
    return new Intl.NumberFormat('ru-RU', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals
    }).format(num);
}

function formatLargeNumber(num) {
    return new Intl.NumberFormat('ru-RU', {
        minimumFractionDigits: 0,
        maximumFractionDigits: 0
    }).format(num);
}

/**
 * Загрузка списка районов для выпадающего списка
 */
async function loadDistricts() {
    try {
        const response = await fetch(`${API_BASE}/districts`);
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Ошибка при загрузке районов');
        }
        
        const districts = await response.json();
        const select = document.getElementById('district-select');
        
        // Очищаем список (кроме опции "Все районы")
        select.innerHTML = '<option value="">Все районы</option>';
        
        // Заполняем список районов
        districts.forEach(district => {
            const option = document.createElement('option');
            option.value = district.name;
            option.textContent = district.name;
            select.appendChild(option);
        });
        
        // Добавляем обработчик изменения выбора
        select.addEventListener('change', function() {
            selectedDistrict = this.value || null;
            // Автоматически перезагружаем зоны при выборе района
            if (selectedDistrict) {
                loadGreenAreas();
            }
        });
        
    } catch (error) {
        console.error('Ошибка при загрузке районов:', error);
        showStatus(`Ошибка загрузки районов: ${error.message}`, 'error');
    }
}

/**
 * Загрузка зелёных зон с сервера и отображение на карте
 */
async function loadGreenAreas() {
    try {
        const districtParam = selectedDistrict ? `&district=${encodeURIComponent(selectedDistrict)}` : '';
        const statusMsg = selectedDistrict 
            ? `Загрузка зелёных зон для района "${selectedDistrict}"...` 
            : 'Загрузка всех зелёных зон...';
        
        showStatus(statusMsg, 'info');
        
        const url = selectedDistrict 
            ? `${API_BASE}/green-areas?district=${encodeURIComponent(selectedDistrict)}`
            : `${API_BASE}/green-areas`;
        
        const response = await fetch(url);
        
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
        
        const successMsg = selectedDistrict
            ? `Загружено объектов для района "${selectedDistrict}": ${geojson.features.length}`
            : `Загружено объектов: ${geojson.features.length}`;
        showStatus(successMsg, 'success');
        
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
        
        // Формируем URL с параметрами
        let url = `${API_BASE}/buffer?distance=${distance}`;
        if (selectedDistrict) {
            url += `&district=${encodeURIComponent(selectedDistrict)}`;
        }
        
        const statusMsg = selectedDistrict
            ? `Построение буфера ${distance} м для района "${selectedDistrict}"...`
            : `Построение буфера ${distance} м...`;
        showStatus(statusMsg, 'info');
        
        const response = await fetch(url);
        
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
    
    // Сбрасываем выбор района
    const select = document.getElementById('district-select');
    select.value = '';
    selectedDistrict = null;
    
    showStatus('Карта очищена', 'info');
    
    // Скрываем статистику
    document.getElementById('stats-panel').style.display = 'none';
    document.getElementById('districts-ratio-panel').style.display = 'none';
}

/**
 * Загрузка и отображение статистики
 */
async function loadStats() {
    try {
        // Формируем URL с параметрами
        let url = `${API_BASE}/stats`;
        if (selectedDistrict) {
            url += `?district=${encodeURIComponent(selectedDistrict)}`;
        }
        
        const statusMsg = selectedDistrict
            ? `Загрузка статистики для района "${selectedDistrict}"...`
            : 'Загрузка статистики...';
        showStatus(statusMsg, 'info');
        
        const response = await fetch(url);
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Ошибка при загрузке статистики');
        }
        
        const stats = await response.json();
        
        // Создаём HTML для статистики
        const statsHTML = `
            <div class="stat-item">
                <span class="stat-label">Район:</span>
                <span class="stat-value">${stats.district_name || 'Все районы'}</span>
            </div>
            <div class="stat-item">
                <span class="stat-label">Количество зелёных зон:</span>
                <span class="stat-value">${stats.count}</span>
            </div>
            <div class="stat-item">
                <span class="stat-label">Суммарная площадь зелёных зон:</span>
                <span class="stat-value">${formatNumber(stats.total_area_ha)} га (${formatNumber(stats.total_area_km2)} км²)</span>
            </div>
            <div class="stat-item">
                <span class="stat-label">Средняя площадь зоны:</span>
                <span class="stat-value">${formatNumber(stats.average_area_ha)} га (${formatLargeNumber(stats.average_area_m2)} м²)</span>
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

/**
 * Загрузка соотношения зелёных зон по районам
 */
async function loadDistrictRatios() {
    try {
        showStatus('Загрузка соотношения по районам...', 'info');
        
        const response = await fetch(`${API_BASE}/districts-green-ratio`);
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Ошибка при загрузке соотношения');
        }
        
        const data = await response.json();
        const districts = data.districts || [];
        const greenest = data.greenest_district;
        const sourceLabel = data.source === 'postgis' ? 'PostGIS' : 'GeoJSON';
        
        let highlightHTML = `
            <div class="highlight-card">
                <div class="highlight-title">Самый зелёный район</div>
                <div class="highlight-value">Нет данных</div>
            </div>
        `;
        
        if (greenest) {
            highlightHTML = `
                <div class="highlight-card">
                    <div class="highlight-title">Самый зелёный район</div>
                    <div class="highlight-value">${greenest.district_name || 'Без названия'}</div>
                    <div class="highlight-sub">Доля зелёных зон: ${formatNumber(greenest.green_ratio_percent)}%</div>
                    <div class="highlight-sub">Площадь зелёных зон: ${formatNumber(greenest.green_area_ha)} га</div>
                </div>
            `;
        }
        
        let tableHTML = `
            <div class="ratio-table">
                <div class="ratio-row ratio-header">
                    <span>Район</span>
                    <span>Доля, %</span>
                    <span>Площадь, га</span>
                </div>
                <div class="ratio-body">
        `;
        
        if (districts.length === 0) {
            tableHTML += `
                <div class="ratio-empty">Нет данных по районам</div>
            `;
        } else {
            districts.forEach(item => {
                const districtName = item.district_name || 'Без названия';
                tableHTML += `
                    <div class="ratio-row">
                        <span>${districtName}</span>
                        <span>${formatNumber(item.green_ratio_percent)}</span>
                        <span>${formatNumber(item.green_area_ha)}</span>
                    </div>
                `;
            });
        }
        
        tableHTML += `
                </div>
            </div>
            <div class="meta-note">Источник данных: ${sourceLabel}</div>
        `;
        
        document.getElementById('districts-ratio-content').innerHTML = highlightHTML + tableHTML;
        document.getElementById('districts-ratio-panel').style.display = 'block';
        
        showStatus('Соотношение по районам загружено', 'success');
    } catch (error) {
        console.error('Ошибка при загрузке соотношения:', error);
        showStatus(`Ошибка: ${error.message}`, 'error');
    }
}

// Автоматическая загрузка данных при загрузке страницы
window.addEventListener('load', function() {
    // Небольшая задержка для инициализации карты
    setTimeout(() => {
        // Сначала загружаем список районов
        loadDistricts().then(() => {
            // Затем загружаем зелёные зоны (все, без фильтра)
            loadGreenAreas();
        });
    }, 500);
});
