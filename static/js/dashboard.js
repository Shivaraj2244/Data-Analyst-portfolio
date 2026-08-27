// InsightAnalytics Dashboard Visualization Script

document.addEventListener('DOMContentLoaded', function() {
    const dashboardContainer = document.getElementById('dashboardContentArea');
    if (!dashboardContainer) return; // Exit if not on dashboard page
    
    // Parse settings passed in HTML data attributes
    const datasetId = dashboardContainer.dataset.datasetId;
    if (!datasetId) {
        console.warn('No active dataset found.');
        return;
    }

    // Set global variables for state tracking
    window.activeDatasetId = datasetId;
    window.trendChartInstance = null;
    window.distributionChartInstances = [];

    // Interactive selectors
    const datasetFilterSelect = document.getElementById('datasetFilter');

    // Load initial data
    loadDashboardData(window.activeDatasetId);

    // Attach event listener for dataset catalog selector
    if (datasetFilterSelect) {
        datasetFilterSelect.addEventListener('change', function() {
            const params = new URLSearchParams(window.location.search);
            params.set('dataset_id', this.value);
            // Reset filters and page when switching datasets
            params.delete('page');
            params.delete('search');
            // Clean up custom dynamic filters
            for (const key of Array.from(params.keys())) {
                if (key !== 'dataset_id' && key !== 'currency') {
                    params.delete(key);
                }
            }
            window.location.search = params.toString();
        });
    }

    // Attach event listener for PDF Report Export
    const exportBtn = document.getElementById('exportReportBtn');
    if (exportBtn) {
        exportBtn.addEventListener('click', function() {
            const params = new URLSearchParams(window.location.search);
            if (!params.has('dataset_id') && window.activeDatasetId) {
                params.set('dataset_id', window.activeDatasetId);
            }
            window.location.href = `/analytics/api/export-report/?${params.toString()}`;
        });
    }

    // Async data fetcher
    function loadDashboardData(dsId) {
        let apiUrl = `/analytics/api/dashboard-data/?dataset_id=${dsId}`;
        
        // Append all custom query parameters from the URL directly to the API
        const params = new URLSearchParams(window.location.search);
        params.forEach((value, key) => {
            if (key !== 'dataset_id' && key !== 'page' && key !== 'search' && value !== 'all') {
                apiUrl += `&${encodeURIComponent(key)}=${encodeURIComponent(value)}`;
            }
        });

        // Show loading state
        document.querySelectorAll('.kpi-value').forEach(el => el.style.opacity = '0.5');

        fetch(apiUrl)
            .then(response => {
                if (!response.ok) throw new Error('Network response was not ok');
                return response.json();
            })
            .then(data => {
                // Keep the visible dashboard identity synchronized with the
                // exact dataset returned by the API.
                if (data.dataset) {
                    const subtitle = document.querySelector('.page-subtitle');
                    if (subtitle) {
                        subtitle.innerHTML = `Analyzing dataset: <strong>${data.dataset.filename}</strong>`;
                    }
                    const selector = document.getElementById('datasetFilter');
                    if (selector && String(selector.value) !== String(data.dataset.id)) {
                        selector.value = String(data.dataset.id);
                    }
                }

                // Restore opacity
                document.querySelectorAll('.kpi-value').forEach(el => el.style.opacity = '1');
                
                // Determine if dataset has monetary metric
                const mappings = (data.filters && data.filters.mappings) ? data.filters.mappings : {};
                window.hasMonetaryMetric = !!data.is_currency_applicable;
                
                // Store active mappings globally for reference
                window.activeMappings = mappings;

                // Render filter options dynamically
                renderDynamicFilters(data);
                
                // Render dynamic analytics sections (cards & canvases)
                renderAnalyticsSections(data);
                
                // Update KPI card values
                updateKPICards(data.kpis_list);
                
                // Render Automatic Insights
                renderAutomaticInsights(data.insights);
            })
            .catch(error => {
                console.error('Error fetching dashboard data:', error);
                document.querySelectorAll('.kpi-value').forEach(el => el.style.opacity = '1');
            });
    }

    // Populate Dynamic Filter controls based on schema mappings
    function renderDynamicFilters(data) {
        const container = document.getElementById('dynamicFiltersContainer');
        if (!container) return;
        
        container.innerHTML = ''; // Clear previous elements
        
        const catOptions = (data.filters && data.filters.categorical_options) ? data.filters.categorical_options : {};
        const colTypes = data.column_types || {};
        const catColumns = colTypes.categorical_columns || [];
        
        // A. Currency Selector (conditional on monetary columns existence)
        if (window.hasMonetaryMetric) {
            const group = document.createElement('div');
            group.className = 'filter-group';
            
            const currentCurrency = new URLSearchParams(window.location.search).get('currency') || 'INR';
            
            group.innerHTML = `
                <label for="currencyFilter" class="form-label" style="display:inline; margin-right:8px; font-weight:500; font-size:12px; color:var(--text-secondary);">Currency:</label>
                <select id="currencyFilter" class="filter-select">
                    <option value="INR" ${currentCurrency === 'INR' ? 'selected' : ''}>INR (₹)</option>
                    <option value="USD" ${currentCurrency === 'USD' ? 'selected' : ''}>USD ($)</option>
                    <option value="EUR" ${currentCurrency === 'EUR' ? 'selected' : ''}>EUR (€)</option>
                    <option value="GBP" ${currentCurrency === 'GBP' ? 'selected' : ''}>GBP (£)</option>
                </select>
            `;
            container.appendChild(group);
            
            const select = group.querySelector('#currencyFilter');
            select.addEventListener('change', function() {
                const params = new URLSearchParams(window.location.search);
                params.set('currency', this.value);
                params.delete('page');
                window.location.search = params.toString();
            });
        }
        
        // B. Dynamic Categorical Filters (Limit to first 3 useful categorical columns)
        let filterCount = 0;
        catColumns.forEach((colName) => {
            if (filterCount >= 3) return;
            const options = catOptions[colName] || [];
            if (options.length === 0) return; // Skip empty/meaningless filters
            
            filterCount++;
            const group = document.createElement('div');
            group.className = 'filter-group';
            const filterId = `dynamicFilter-${filterCount}`;
            
            const params = new URLSearchParams(window.location.search);
            const currentVal = params.get(colName) || 'all';
            
            let optionsHtml = `<option value="all">All ${colName}s</option>`;
            options.forEach(opt => {
                optionsHtml += `<option value="${opt}" ${currentVal === opt ? 'selected' : ''}>${opt}</option>`;
            });
            
            group.innerHTML = `
                <select id="${filterId}" class="filter-select" style="min-width:140px;">
                    ${optionsHtml}
                </select>
            `;
            container.appendChild(group);
            
            const select = group.querySelector(`#${filterId}`);
            select.dataset.col = colName;
            select.addEventListener('change', function() {
                handleDynamicFilterChange();
            });
        });
    }

    // Dynamic filters handler updating URL history parameters
    function handleDynamicFilterChange() {
        const params = new URLSearchParams(window.location.search);
        
        // Reset all dynamic categorical filters in URL first
        const selects = document.querySelectorAll('#dynamicFiltersContainer select:not(#currencyFilter)');
        selects.forEach(select => {
            const col = select.dataset.col;
            if (select.value && select.value !== 'all') {
                params.set(col, select.value);
            } else {
                params.delete(col);
            }
        });
        
        params.delete('page');
        window.history.pushState({}, '', `${window.location.pathname}?${params.toString()}`);
        
        loadDashboardData(window.activeDatasetId);
    }

    // Render dynamic analytics sections based on column types in API response
    function renderAnalyticsSections(data) {
        const container = document.getElementById('analyticsSectionsContainer');
        if (!container) return;
        
        // 1. Clean up existing Chart.js instances to avoid memory leaks
        if (window.trendChartInstance) {
            window.trendChartInstance.destroy();
            window.trendChartInstance = null;
        }
        window.distributionChartInstances.forEach(c => {
            if (c) c.destroy();
        });
        window.distributionChartInstances = [];
        window.additionalChartInstances = window.additionalChartInstances || [];
        window.additionalChartInstances.forEach(c => { if (c) c.destroy(); });
        window.additionalChartInstances = [];

        container.innerHTML = ''; // Clear container loading state
        
        const mappings = (data.filters && data.filters.mappings) ? data.filters.mappings : {};
        const colTypes = data.column_types || {};
        
        const hasDate = !!(colTypes.date_columns && colTypes.date_columns.length > 0);
        const hasCat = !!(data.categorical_distributions && Object.keys(data.categorical_distributions).length > 0);
        const hasNum = !!(colTypes.numerical_columns && colTypes.numerical_columns.length > 0);
        const hasCorr = !!(data.correlation_matrix && Object.keys(data.correlation_matrix).length > 0);
        
        const salesLabel = mappings.sales_col || 'Sales';
        const profitLabel = mappings.profit_col || 'Profit';
        
        // If no applicable data exists: show a clean "Not available for this dataset" message
        if (!hasDate && !hasCat && !hasNum && !hasCorr) {
            container.innerHTML = `
                <div class="kpi-card" style="grid-column: 1 / -1; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 40px; text-align: center; color: var(--text-secondary);">
                    <i class="fa-solid fa-circle-exclamation" style="font-size: 48px; color: var(--text-muted); margin-bottom: 16px;"></i>
                    <h3 style="font-family: var(--font-heading); font-size: 18px; font-weight: 600; color: var(--text-primary); margin-bottom: 8px;">Analytics Not Available</h3>
                    <p style="font-size: 13px; max-width: 400px; line-height: 1.5;">Not available for this dataset. Please ensure the dataset contains valid columns for analysis.</p>
                </div>
            `;
            return;
        }

        // 1. Time-Series Analysis Section
        if (hasDate) {
            let trendTitle = "Time-Series Analysis";
            if (mappings.sales_col && mappings.profit_col) {
                trendTitle = `${salesLabel} & ${profitLabel} Monthly Trends`;
            } else if (mappings.sales_col) {
                trendTitle = `${salesLabel} Monthly Trends`;
            }
            
            const card = document.createElement('div');
            card.className = 'chart-card';
            card.innerHTML = `
                <div class="chart-card-header">
                    <h3 class="chart-title"><i class="fa-regular fa-calendar-days" style="margin-right:8px; color:var(--accent-blue);"></i>${trendTitle}</h3>
                    <div class="chart-actions">
                        <button class="chart-btn" onclick="window.location.reload()"><i class="fa-solid fa-rotate-right"></i></button>
                    </div>
                </div>
                <div class="chart-container" style="position: relative; height: 300px;">
                    <canvas id="trendChartCanvas"></canvas>
                </div>
            `;
            container.appendChild(card);
            renderGenericTrendChart(data.monthly_trend, 'trendChartCanvas');
        }

        // 2. Categorical Distribution Section (Limit to first 3 categorical distributions)
        if (hasCat) {
            const chartTypes = ['doughnut', 'bar', 'polarArea'];
            const catKeys = Object.keys(data.categorical_distributions).slice(0, 3);
            
            catKeys.forEach((colName, idx) => {
                const distData = data.categorical_distributions[colName] || [];
                const type = chartTypes[idx % chartTypes.length];
                
                const card = document.createElement('div');
                card.className = 'chart-card';
                
                const canvasId = `distChart-${idx}`;
                card.innerHTML = `
                    <div class="chart-card-header">
                        <h3 class="chart-title"><i class="fa-solid fa-chart-pie" style="margin-right:8px; color:var(--accent-purple);"></i>Distribution by ${colName}</h3>
                    </div>
                    <div class="chart-container" style="position: relative; height: 300px;">
                        <canvas id="${canvasId}"></canvas>
                    </div>
                `;
                container.appendChild(card);
                renderGenericDistributionChart(distData, canvasId, type);
            });
        }

        // 3. Numerical Statistics / Analysis
        if (hasNum && data.numerical_stats && Object.keys(data.numerical_stats).length > 0) {
            const card = document.createElement('div');
            card.className = 'chart-card';
            card.style.gridColumn = 'span 2';
            
            let rowsHtml = '';
            for (const [col, metrics] of Object.entries(data.numerical_stats)) {
                rowsHtml += `
                    <tr style="border-bottom: 1px solid var(--border-color);">
                        <td style="padding: 10px 12px; font-weight: 600; color: var(--text-primary); text-align: left;">${col}</td>
                        <td style="padding: 10px 12px; text-align: right;">${metrics.count}</td>
                        <td style="padding: 10px 12px; text-align: right; color: var(--accent-blue); font-weight: 500;">${formatNumberValue(metrics.mean, col)}</td>
                        <td style="padding: 10px 12px; text-align: right;">${formatNumberValue(metrics.median, col)}</td>
                        <td style="padding: 10px 12px; text-align: right;">${formatNumberValue(metrics.min, col)}</td>
                        <td style="padding: 10px 12px; text-align: right;">${formatNumberValue(metrics.max, col)}</td>
                        <td style="padding: 10px 12px; text-align: right; color: var(--text-muted);">${formatNumberValue(metrics.std, col)}</td>
                    </tr>
                `;
            }
            
            card.innerHTML = `
                <div class="chart-card-header">
                    <h3 class="chart-title"><i class="fa-solid fa-calculator" style="margin-right:8px; color:var(--accent-green);"></i>Numerical Statistics / Numerical Analysis</h3>
                </div>
                <div style="overflow-x: auto; width: 100%;">
                    <table class="data-table" style="width: 100%; border-collapse: collapse; font-size: 13px;">
                        <thead>
                            <tr style="border-bottom: 2px solid var(--border-color); color: var(--text-secondary); background-color: rgba(255,255,255,0.01);">
                                <th style="padding: 10px 12px; text-align: left; font-weight: 600;">Numerical Variable</th>
                                <th style="padding: 10px 12px; text-align: right; font-weight: 600;">Valid N</th>
                                <th style="padding: 10px 12px; text-align: right; font-weight: 600;">Mean</th>
                                <th style="padding: 10px 12px; text-align: right; font-weight: 600;">Median</th>
                                <th style="padding: 10px 12px; text-align: right; font-weight: 600;">Minimum</th>
                                <th style="padding: 10px 12px; text-align: right; font-weight: 600;">Maximum</th>
                                <th style="padding: 10px 12px; text-align: right; font-weight: 600;">Std Dev</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${rowsHtml}
                        </tbody>
                    </table>
                </div>
            `;
            container.appendChild(card);
        }

        // 4. Correlation Analysis (table)
        if (hasCorr) {
            const card = document.createElement('div');
            card.className = 'chart-card';
            card.style.gridColumn = 'span 2';
            
            const cols = Object.keys(data.correlation_matrix);
            
            let headerHtml = `<th style="padding: 10px 12px; text-align: left; font-weight: 600;">Variable</th>`;
            cols.forEach(col => {
                headerHtml += `<th style="padding: 10px 12px; text-align: right; font-weight: 600;">${col}</th>`;
            });
            
            let rowsHtml = '';
            cols.forEach(rowCol => {
                rowsHtml += `<tr style="border-bottom: 1px solid var(--border-color);">`;
                rowsHtml += `<td style="padding: 10px 12px; font-weight: 600; color: var(--text-primary); text-align: left;">${rowCol}</td>`;
                cols.forEach(col => {
                    const val = data.correlation_matrix[rowCol][col];
                    let cellStyle = '';
                    if (val !== undefined && val !== null) {
                        const opacity = Math.min(Math.abs(val) * 0.15, 0.15);
                        if (val > 0.01) {
                            cellStyle = `background-color: rgba(16, 185, 129, ${opacity * 5}); color: var(--accent-green); font-weight: 600;`;
                        } else if (val < -0.01) {
                            cellStyle = `background-color: rgba(239, 68, 68, ${opacity * 5}); color: var(--accent-red); font-weight: 600;`;
                        }
                    }
                    const displayVal = (val !== undefined && val !== null) ? val.toFixed(2) : '-';
                    rowsHtml += `<td style="padding: 10px 12px; text-align: right; ${cellStyle}">${displayVal}</td>`;
                });
                rowsHtml += `</tr>`;
            });
            
            card.innerHTML = `
                <div class="chart-card-header">
                    <h3 class="chart-title"><i class="fa-solid fa-diagram-project" style="margin-right:8px; color:var(--accent-indigo);"></i>Correlation Analysis</h3>
                </div>
                <div style="overflow-x: auto; width: 100%;">
                    <table class="data-table" style="width: 100%; border-collapse: collapse; font-size: 13px;">
                        <thead>
                            <tr style="border-bottom: 2px solid var(--border-color); color: var(--text-secondary); background-color: rgba(255,255,255,0.01);">
                                ${headerHtml}
                            </tr>
                        </thead>
                        <tbody>
                            ${rowsHtml}
                        </tbody>
                    </table>
                </div>
            `;
            container.appendChild(card);
        }

        // 5. Numerical Average Chart
        if (hasNum && data.numerical_stats && Object.keys(data.numerical_stats).length > 0) {
            const card = document.createElement('div');
            card.className = 'chart-card';
            card.style.gridColumn = 'span 2';
            const canvasId = 'numericAverageChart';
            card.innerHTML = `
                <div class="chart-card-header">
                    <h3 class="chart-title"><i class="fa-solid fa-chart-column" style="margin-right:8px; color:var(--accent-blue);"></i>Average by Numerical Variable</h3>
                </div>
                <div class="chart-container" style="position: relative; height: 300px;">
                    <canvas id="${canvasId}"></canvas>
                </div>
            `;
            container.appendChild(card);
            renderNumericalAverageChart(data.numerical_stats, canvasId);
        }

        // 6. Minimum vs Maximum Chart
        if (hasNum && data.numerical_stats && Object.keys(data.numerical_stats).length > 0) {
            const card = document.createElement('div');
            card.className = 'chart-card';
            card.style.gridColumn = 'span 2';
            const canvasId = 'numericRangeChart';
            card.innerHTML = `
                <div class="chart-card-header">
                    <h3 class="chart-title"><i class="fa-solid fa-chart-simple" style="margin-right:8px; color:var(--accent-purple);"></i>Minimum vs Maximum</h3>
                </div>
                <div class="chart-container" style="position: relative; height: 300px;">
                    <canvas id="${canvasId}"></canvas>
                </div>
            `;
            container.appendChild(card);
            renderNumericalRangeChart(data.numerical_stats, canvasId);
        }

        // 7. Strongest Correlations Chart
        if (hasCorr) {
            const pairs = [];
            const cols = Object.keys(data.correlation_matrix);
            cols.forEach((a, i) => {
                cols.slice(i + 1).forEach(b => {
                    const value = data.correlation_matrix[a][b];
                    if (value !== undefined && value !== null && isFinite(value)) {
                        pairs.push({ pair: `${a} ↔ ${b}`, value: Number(value.toFixed(2)) });
                    }
                });
            });
            pairs.sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
            const topPairs = pairs.slice(0, 8);
            if (topPairs.length > 0) {
                const card = document.createElement('div');
                card.className = 'chart-card';
                card.style.gridColumn = 'span 2';
                const canvasId = 'correlationStrengthChart';
                card.innerHTML = `
                    <div class="chart-card-header">
                        <h3 class="chart-title"><i class="fa-solid fa-arrow-trend-up" style="margin-right:8px; color:var(--accent-green);"></i>Strongest Correlations</h3>
                    </div>
                    <div class="chart-container" style="position: relative; height: 300px;">
                        <canvas id="${canvasId}"></canvas>
                    </div>
                `;
                container.appendChild(card);
                renderCorrelationStrengthChart(topPairs, canvasId);
            }
        }
    }

    function renderNumericalAverageChart(stats, canvasId) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const entries = Object.entries(stats).filter(([, m]) => m && m.mean !== null && isFinite(m.mean));
        if (!entries.length) return;
        const ctx = canvas.getContext('2d');
        const chart = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: entries.map(([name]) => name),
                datasets: [{
                    label: 'Average',
                    data: entries.map(([, m]) => m.mean),
                    backgroundColor: '#6366f1',
                    borderRadius: 6,
                    borderWidth: 0
                }]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: { callbacks: { label: c => ` Average: ${formatNumberValue(c.raw, c.label)}` } }
                },
                scales: {
                    x: { grid: { display: false }, ticks: { color: chartDefaults.textColor } },
                    y: { grid: { color: chartDefaults.gridColor }, ticks: { color: chartDefaults.textColor } }
                }
            }
        });
        window.distributionChartInstances.push(chart);
    }

    function renderNumericalRangeChart(stats, canvasId) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const entries = Object.entries(stats).filter(([, m]) => m && isFinite(m.min) && isFinite(m.max));
        if (!entries.length) return;
        const ctx = canvas.getContext('2d');
        const chart = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: entries.map(([name]) => name),
                datasets: [
                    { label: 'Minimum', data: entries.map(([, m]) => m.min), backgroundColor: '#3b82f6', borderRadius: 6 },
                    { label: 'Maximum', data: entries.map(([, m]) => m.max), backgroundColor: '#10b981', borderRadius: 6 }
                ]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: { legend: { position: 'top', labels: { color: chartDefaults.textColor } } },
                scales: {
                    x: { grid: { display: false }, ticks: { color: chartDefaults.textColor } },
                    y: { grid: { color: chartDefaults.gridColor }, ticks: { color: chartDefaults.textColor } }
                }
            }
        });
        window.distributionChartInstances.push(chart);
    }

    function renderCorrelationStrengthChart(pairs, canvasId) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const ctx = canvas.getContext('2d');
        const chart = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: pairs.map(p => p.pair),
                datasets: [{ label: 'Correlation', data: pairs.map(p => p.value), backgroundColor: '#10b981', borderRadius: 6 }]
            },
            options: {
                indexAxis: 'y',
                responsive: true, maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: { callbacks: { label: c => ` Correlation: ${Number(c.raw).toFixed(2)}` } }
                },
                scales: {
                    x: { min: -1, max: 1, grid: { color: chartDefaults.gridColor }, ticks: { color: chartDefaults.textColor } },
                    y: { grid: { display: false }, ticks: { color: chartDefaults.textColor } }
                }
            }
        });
        window.distributionChartInstances.push(chart);
    }

    // Helper to format values in the numerical statistics table
    function formatNumberValue(val, colName) {
        if (val === null || val === undefined || isNaN(val)) return '-';
        const colLower = colName.toString().toLowerCase();
        if (window.hasMonetaryMetric && (colLower.includes('sales') || colLower.includes('profit') || colLower.includes('amount') || colLower.includes('revenue') || colLower.includes('price'))) {
            return formatCurrency(val);
        }
        return val % 1 === 0 ? val.toLocaleString() : val.toFixed(2);
    }

    // Format currency helper (locale-aware)
    function formatCurrency(value) {
        if (value === null || value === undefined || isNaN(value)) {
            return "Unavailable";
        }
        if (!window.hasMonetaryMetric) {
            const isInteger = Number.isInteger(value);
            return isInteger ? Math.round(value).toLocaleString() : parseFloat(value).toFixed(1);
        }
        const currencyEl = document.getElementById('currencyFilter');
        const currency = currencyEl ? currencyEl.value : 'INR';
        
        const localeMap = {
            'INR': 'en-IN',
            'USD': 'en-US',
            'EUR': 'fr-FR',
            'GBP': 'en-GB'
        };
        const locale = localeMap[currency] || 'en-IN';

        return new Intl.NumberFormat(locale, {
            style: 'currency',
            currency: currency,
            maximumFractionDigits: 0
        }).format(value);
    }

    // KPI update helper with animations - dynamically constructs custom KPI cards
    function updateKPICards(kpisList) {
        const grid = document.querySelector('.kpi-grid');
        if (!grid) return;
        
        grid.innerHTML = ''; // clear loading state
        
        if (!kpisList || kpisList.length === 0) {
            grid.innerHTML = `
                <div class="kpi-card" style="justify-content:center; align-items:center; min-height:120px; grid-column: 1 / -1;">
                    <div style="color:var(--text-muted); font-weight:500;">No KPI metrics available for this dataset</div>
                </div>
            `;
            return;
        }
        
        kpisList.forEach((kpi, idx) => {
            const card = document.createElement('div');
            card.className = 'kpi-card';
            card.id = `kpiCard-${idx}`;
            
            const iconBoxClass = `kpi-icon-box ${kpi.icon_class || 'orders'}`;
            const valueId = `kpiValue-${idx}`;
            
            card.innerHTML = `
                <div class="kpi-card-header">
                    <span class="kpi-title" title="${kpi.label}">${kpi.label}</span>
                    <div class="${iconBoxClass}">
                        <i class="${kpi.icon || 'fa-solid fa-hashtag'}"></i>
                    </div>
                </div>
                <div class="kpi-value" id="${valueId}">-</div>
            `;
            grid.appendChild(card);
            
            if (kpi.format === 'currency') {
                animateValue(valueId, kpi.value, true);
            } else if (kpi.format === 'percentage') {
                animateValue(valueId, kpi.value, false, '%');
            } else {
                animateValue(valueId, kpi.value, false);
            }
        });
    }

    function renderAutomaticInsights(insights) {
        const section = document.getElementById('automaticInsightsSection');
        const grid = document.getElementById('automaticInsightsGrid');
        if (!section || !grid) return;
        
        if (!insights || insights.length === 0) {
            section.style.display = 'none';
            grid.innerHTML = '';
            return;
        }
        
        section.style.display = 'block';
        grid.innerHTML = '';
        
        insights.forEach((insight, idx) => {
            const card = document.createElement('div');
            card.className = 'kpi-card';
            
            const icon = getInsightIcon(insight.type);
            const iconClass = getInsightIconClass(insight.type);
            const valueId = `insightValue-${idx}`;
            
            let valueHtml = '';
            if (insight.value !== null && insight.value !== undefined) {
                valueHtml = `<div class="kpi-value" id="${valueId}" style="font-size: 20px; margin-top: 8px; margin-bottom: 0;">-</div>`;
            }
            
            card.innerHTML = `
                <div class="kpi-card-header">
                    <span class="kpi-title" title="${insight.title}">${insight.title}</span>
                    <div class="kpi-icon-box ${iconClass}">
                        <i class="${icon}"></i>
                    </div>
                </div>
                <div class="kpi-meta" style="font-size: 13px; color: var(--text-primary); margin-top: 8px; line-height: 1.5; font-weight: 500;">
                    ${insight.message}
                </div>
                ${valueHtml}
            `;
            grid.appendChild(card);
            
            if (insight.value !== null && insight.value !== undefined) {
                const isMonetary = window.hasMonetaryMetric && insight.message.toLowerCase().includes('average') && 
                                   (insight.message.toLowerCase().includes('sales') || insight.message.toLowerCase().includes('profit'));
                
                if (isMonetary) {
                    animateValue(valueId, insight.value, true);
                } else if (Number.isInteger(insight.value)) {
                    animateValue(valueId, insight.value, false);
                } else {
                    animateValue(valueId, insight.value, false);
                }
            }
        });
    }

    function getInsightIcon(type) {
        switch (type) {
            case 'dataset': return 'fa-solid fa-database';
            case 'numerical': return 'fa-solid fa-calculator';
            case 'categorical': return 'fa-solid fa-chart-pie';
            case 'correlation': return 'fa-solid fa-diagram-project';
            case 'date': return 'fa-regular fa-calendar-days';
            default: return 'fa-solid fa-lightbulb';
        }
    }

    function getInsightIconClass(type) {
        switch (type) {
            case 'dataset': return 'orders'; // orange
            case 'numerical': return 'margin'; // purple
            case 'categorical': return 'sales'; // blue
            case 'correlation': return 'profit'; // green
            case 'date': return 'margin'; // purple
            default: return 'orders';
        }
    }

    function showChartFallback(canvasId, message, iconClass = 'fa-solid fa-chart-pie') {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const container = canvas.parentElement;
        
        // Remove existing fallback messages
        const existingMsg = container.querySelector('.chart-fallback-msg');
        if (existingMsg) existingMsg.remove();
        
        canvas.style.display = 'none';
        const msg = document.createElement('div');
        msg.className = 'chart-fallback-msg';
        msg.style.cssText = 'position:absolute; top:50%; left:50%; transform:translate(-50%,-50%); text-align:center; color:var(--text-secondary); font-size:13px; font-weight:500; width:85%; line-height:1.5;';
        msg.innerHTML = `<i class="${iconClass}" style="font-size:24px; color:var(--text-muted); margin-bottom:8px; display:block;"></i> ${message}`;
        container.appendChild(msg);
    }

    function hideChartFallback(canvasId) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const container = canvas.parentElement;
        const existingMsg = container.querySelector('.chart-fallback-msg');
        if (existingMsg) existingMsg.remove();
        canvas.style.display = 'block';
    }

    function animateValue(id, targetValue, isCurrency, suffix = '') {
        const obj = document.getElementById(id);
        if (!obj) return;
        
        if (targetValue === null || targetValue === undefined || isNaN(targetValue)) {
            obj.innerText = "Unavailable";
            return;
        }

        let start = parseFloat(obj.innerText.replace(/[^0-9.-]+/g, "")) || 0;
        if (isNaN(start)) start = 0;

        const duration = 800; // ms
        const startTime = performance.now();

        function update(currentTime) {
            const elapsedTime = currentTime - startTime;
            const progress = Math.min(elapsedTime / duration, 1);
            
            const easeProgress = progress * (2 - progress);
            const currentValue = start + (targetValue - start) * easeProgress;
            
            if (isCurrency) {
                obj.innerText = formatCurrency(currentValue);
            } else {
                const isDecimal = !Number.isInteger(targetValue) && suffix !== '%';
                if (isDecimal) {
                    obj.innerText = currentValue.toFixed(2) + suffix;
                } else {
                    obj.innerText = Math.round(currentValue).toLocaleString() + suffix;
                }
            }

            if (progress < 1) {
                requestAnimationFrame(update);
            } else {
                if (isCurrency) {
                    obj.innerText = formatCurrency(targetValue);
                } else {
                    const isDecimal = !Number.isInteger(targetValue) && suffix !== '%';
                    if (isDecimal) {
                        obj.innerText = targetValue.toFixed(2) + suffix;
                    } else {
                        obj.innerText = Math.round(targetValue).toLocaleString() + suffix;
                    }
                }
            }
        }
        requestAnimationFrame(update);
    }

    // Chart.js configurations
    const chartDefaults = {
        fontFamily: "'Plus Jakarta Sans', sans-serif",
        textColor: document.body.classList.contains('light-mode') ? '#4b5563' : '#9ca3af',
        gridColor: document.body.classList.contains('light-mode') ? '#e5e7eb' : 'rgba(255, 255, 255, 0.05)'
    };

    // Watch for theme toggles to update chart fonts and gridcolors dynamically
    document.getElementById('themeToggleBtn').addEventListener('click', function() {
        setTimeout(() => {
            const isLight = document.body.classList.contains('light-mode');
            const newTextColor = isLight ? '#4b5563' : '#9ca3af';
            const newGridColor = isLight ? '#e5e7eb' : 'rgba(255, 255, 255, 0.05)';
            
            if (window.trendChartInstance) {
                if (window.trendChartInstance.options.scales) {
                    if (window.trendChartInstance.options.scales.x) {
                        window.trendChartInstance.options.scales.x.grid.color = newGridColor;
                        window.trendChartInstance.options.scales.x.ticks.color = newTextColor;
                    }
                    if (window.trendChartInstance.options.scales.y) {
                        window.trendChartInstance.options.scales.y.grid.color = newGridColor;
                        window.trendChartInstance.options.scales.y.ticks.color = newTextColor;
                    }
                }
                window.trendChartInstance.update();
            }
            
            window.distributionChartInstances.forEach(chart => {
                if (chart) {
                    if (chart.options.scales) {
                        if (chart.options.scales.x) {
                            chart.options.scales.x.grid.color = newGridColor;
                            chart.options.scales.x.ticks.color = newTextColor;
                        }
                        if (chart.options.scales.y) {
                            chart.options.scales.y.grid.color = newGridColor;
                            chart.options.scales.y.ticks.color = newTextColor;
                        }
                        if (chart.options.scales.r) {
                            chart.options.scales.r.grid.color = newGridColor;
                            chart.options.scales.r.ticks.color = newTextColor;
                        }
                    }
                    if (chart.options.plugins && chart.options.plugins.legend) {
                        chart.options.plugins.legend.labels.color = newTextColor;
                    }
                    chart.update();
                }
            });
        }, 100);
    });

    // Helper to render dynamic trend chart
    function renderGenericTrendChart(data, canvasId) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        
        if (!data || data.length === 0) {
            showChartFallback(canvasId, 'Trend analytics unavailable (No date column detected in this dataset)', 'fa-regular fa-calendar-xmark');
            return;
        }
        
        hideChartFallback(canvasId);
        const ctx = canvas.getContext('2d');
        const mappings = window.activeMappings || {};
        
        const labels = data.map(d => {
            const [year, month] = d.month.split('-');
            const date = new Date(year, month - 1);
            return date.toLocaleDateString('en-US', { month: 'short', year: '2-digit' });
        });

        const datasets = [];
        if (mappings.sales_col) {
            datasets.push({
                label: mappings.sales_col,
                data: data.map(d => d.sales),
                borderColor: '#3b82f6',
                backgroundColor: 'rgba(59, 130, 246, 0.1)',
                borderWidth: 3,
                fill: true,
                tension: 0.35,
                pointBackgroundColor: '#3b82f6'
            });
        }
        if (mappings.profit_col) {
            datasets.push({
                label: mappings.profit_col,
                data: data.map(d => d.profit),
                borderColor: '#10b981',
                backgroundColor: 'rgba(16, 185, 129, 0.05)',
                borderWidth: 3,
                fill: true,
                tension: 0.35,
                pointBackgroundColor: '#10b981'
            });
        }
        if (datasets.length === 0) {
            datasets.push({
                label: 'Record Volume',
                data: data.map(d => d.count || 1),
                borderColor: '#6366f1',
                backgroundColor: 'rgba(99, 102, 241, 0.1)',
                borderWidth: 3,
                fill: true,
                tension: 0.35,
                pointBackgroundColor: '#6366f1'
            });
        }

        window.trendChartInstance = new Chart(ctx, {
            type: 'line',
            data: { labels: labels, datasets: datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'top',
                        labels: { boxWidth: 12, font: { family: chartDefaults.fontFamily }, color: chartDefaults.textColor }
                    },
                    tooltip: {
                        mode: 'index',
                        intersect: false,
                        callbacks: {
                            label: function(context) {
                                return ` ${context.dataset.label}: ${window.hasMonetaryMetric ? formatCurrency(context.raw) : context.raw.toLocaleString()}`;
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { color: chartDefaults.textColor, font: { family: chartDefaults.fontFamily } }
                    },
                    y: {
                        grid: { color: chartDefaults.gridColor },
                        ticks: {
                            color: chartDefaults.textColor,
                            font: { family: chartDefaults.fontFamily },
                            callback: function(value) {
                                return window.hasMonetaryMetric ? formatCurrency(value) : value.toLocaleString();
                            }
                        }
                    }
                }
            }
        });
    }

    // Helper to render dynamic categorical distribution chart
    function renderGenericDistributionChart(data, canvasId, type) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        
        if (!data || data.length === 0) {
            showChartFallback(canvasId, 'Distribution breakdown unavailable', 'fa-solid fa-chart-pie');
            return;
        }

        hideChartFallback(canvasId);
        const ctx = canvas.getContext('2d');
        const labels = data.map(d => d.key);
        const values = data.map(d => d.value);
        
        const colors = ['#6366f1', '#a855f7', '#3b82f6', '#f43f5e', '#10b981', '#f59e0b', '#ec4899', '#14b8a6', '#8b5cf6', '#06b6d4'];

        const chartConfig = {
            type: type,
            data: {
                labels: labels,
                datasets: [{
                    data: values,
                    backgroundColor: type === 'bar' ? '#6366f1' : colors.slice(0, labels.length),
                    borderWidth: type === 'bar' ? 0 : 2,
                    borderColor: document.body.classList.contains('light-mode') ? '#ffffff' : '#0e1322',
                    borderRadius: type === 'bar' ? 6 : 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: type !== 'bar',
                        position: 'right',
                        labels: { boxWidth: 12, font: { family: chartDefaults.fontFamily }, color: chartDefaults.textColor }
                    },
                    tooltip: {
                        callbacks: {
                            label: function(context) {
                                return ` Value: ${window.hasMonetaryMetric ? formatCurrency(context.raw) : context.raw.toLocaleString()}`;
                            }
                        }
                    }
                }
            }
        };

        if (type === 'doughnut') {
            chartConfig.options.cutout = '65%';
        }
        
        if (type === 'bar') {
            chartConfig.options.scales = {
                x: {
                    grid: { display: false },
                    ticks: { color: chartDefaults.textColor, font: { family: chartDefaults.fontFamily } }
                },
                y: {
                    grid: { color: chartDefaults.gridColor },
                    ticks: {
                        color: chartDefaults.textColor,
                        font: { family: chartDefaults.fontFamily },
                        callback: function(value) {
                            return window.hasMonetaryMetric ? formatCurrency(value) : value.toLocaleString();
                        }
                    }
                }
            };
        }

        if (type === 'polarArea') {
            chartConfig.options.scales = {
                r: {
                    grid: { color: chartDefaults.gridColor },
                    ticks: { backdropColor: 'transparent', color: chartDefaults.textColor }
                }
            };
        }

        const newChart = new Chart(ctx, chartConfig);
        window.distributionChartInstances.push(newChart);
    }
});
