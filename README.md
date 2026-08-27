# Django Data Visualization & Analytics Dashboard

A professional portfolio project demonstrating a complete data analyst workflow: **CSV upload → Pandas cleaning & type classification → MySQL bulk database storage → Django REST API aggregates → Interactive Chart.js dashboard → Transaction data management → PDF report export**.

Designed with a premium glassmorphic dark-mode interface, custom theme selector, and responsive layouts. The dashboard is fully dataset-driven, dynamic, and generic—working seamlessly with student marks, transactional shopping sales, employee stats, and other tabular CSV datasets.

---

## Technical Highlights & Key Features

* **Generic CSV Parsing Pipeline**: Automatically detects headers, data volume, and column classifications (numerical, categorical, date, and unique identifier columns).
* **Data Cleaning & Deduplication**: Drops duplicate rows, strips currency symbols/commas, handles empty columns, and imputes null values using numerical medians or categorical placeholders.
* **Bulk Import Performance**: Rapidly imports clean records into MySQL using Django database transactions (`bulk_create`) for optimized bulk inserts.
* **Unified REST API Layer**: Computes real-time statistics, Pearson correlation matrices, dynamic KPIs, time-series distributions, and category counts using Pandas and Django ORM queries.
* **Generic PDF Report Export**: Downloads a customized, professional analytics report using ReportLab containing dataset info, KPI tables, statistics summaries, insights, and trend breakdowns, respecting any active page filters.
* **Interactive Frontend**: Async AJAX page updates, Chart.js visualizations (bar, doughnut, polar area, monthly lines), dynamic filter dropdown generators, search indexers, and KPI counter animations.
* **Custom Theme & Formatting**: Light/Dark theme toggling using local storage, dynamic currency formatting (swap dashboard controls between INR ₹, USD $, EUR €, GBP £), and clean empty states for missing dataset dimensions.

---

## File Structure Overview
```text
data_visualization_dashboard/
├── data_visualization_dashboard/       # Core project configuration settings & routing
├── data_management/                   # App managing file uploads & Pandas cleaning services
│   ├── services.py                    # CSV data cleaning, schema detection & DB sync
│   ├── models.py                      # UploadedDataset & generic DatasetRecord schemas
│   ├── templatetags/custom_tags.py    # Custom reglookup filter resolving dict keys/model fields
│   └── templates/data_management/     # Data Catalog & File Upload layouts
├── analytics/                         # App managing SQL analytics & API views
│   ├── models.py                      # SalesRecord DB model matching sales schema
│   ├── services.py                    # Dynamic KPIs, stats, correlations, & automatic insights
│   ├── urls.py                        # Analytics API routes (dashboard data, PDF export, etc.)
│   └── views.py                       # REST Views executing aggregates & ReportLab PDF builder
├── dashboard/                         # Dashboard UI landing views
│   ├── views.py                       # Server-side pagination, context vars, & views
│   └── templates/dashboard/index.html # Dynamic widgets & records table view
├── templates/                         # Global base.html layout template
├── static/                            # CSS styles, Chart.js scripting, & testing datasets
│   ├── css/style.css                  # CSS custom properties, variables & styles
│   ├── js/dashboard.js                # AJAX selectors, Chart.js widgets, & PDF exporter
│   └── sample_dataset.csv             # Template sales dataset for local testing
├── requirements.txt                   # Dependency list
└── manage.py                          # Django execution CLI
```

---

## Technologies Used
* **Core Framework**: Django 5.x & Django REST Framework (DRF)
* **Data Processing**: Pandas, NumPy
* **Database Driver**: PyMySQL & Cryptography
* **PDF Exporter**: ReportLab
* **Design & Frontend**: Chart.js, FontAwesome 6, Google Fonts (Outfit, Plus Jakarta Sans), Vanilla CSS (glassmorphic styling, responsive layout variables), and Vanilla JavaScript

---

## Operational Workflow

```mermaid
graph TD
    A[Upload CSV File] --> B[Pandas: Load, Clean & Deduplicate]
    B --> C[Classify Column Schemas: Numeric, Category, Date, ID]
    C --> D[Django: bulk_create to MySQL]
    D --> E[Check Sales Schema Match?]
    E -- Yes --> F[Duplicate to optimized SalesRecord table]
    E -- No --> G[Store in generic DatasetRecord JSON field]
    F --> H[Load Dashboard API /analytics/api/dashboard-data/]
    G --> H
    H --> I[JS AJAX: Render dynamic KPIs, Chart.js & insights]
    I --> J[PDF Export: ReportLab compiles stats matching filters]
```

---

## Setup & Local Installation

### Prerequisites
* Python 3.10+
* MySQL Server (ensure your local MySQL instance is running)

### 1. Clone & Set Up Directory
Open your terminal and navigate to the project directory:
```bash
cd "c:\Users\shiva\OneDrive\Desktop\Data Analyst portfolio"
```

### 2. Configure Environment Credentials
Open the `.env` file at the root directory and enter your MySQL server credentials:
```env
DEBUG=True
SECRET_KEY=django-insecure-pn_#@_p6w@h_k1_1m2_456789_data_viz_portfolio_key
DB_NAME=data_analytics_db
DB_USER=root
DB_PASSWORD=YOUR_MYSQL_ROOT_PASSWORD
DB_HOST=127.0.0.1
DB_PORT=3306
ALLOWED_HOSTS=localhost,127.0.0.1
```

### 3. Initialize Database
Create the schema in your MySQL server. You can execute this from your MySQL workbench or command line:
```sql
CREATE DATABASE data_analytics_db;
```

### 4. Create Virtual Environment & Install Packages
Run the following commands inside PowerShell:
```powershell
# Create environment
python -m venv .venv

# Activate environment
.venv\Scripts\Activate.ps1

# Install requirements
pip install -r requirements.txt
```

### 5. Execute Database Migrations
Run the database migrations to set up standard tables:
```powershell
python manage.py migrate
```

### 6. Run the Application
Start the local development server:
```powershell
python manage.py runserver
```
Visit the local dashboard: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)

---

## API Overview

* `GET /analytics/api/dashboard-data/?dataset_id=X`: Primary dashboard aggregate endpoint containing monthly trends, KPI cards, categorical counts, stats, correlations, and automatic insights. Supports active dynamic filtering.
* `GET /analytics/api/export-report/?dataset_id=X`: Generates and streams a downloadable PDF analytics report compiled on ReportLab, respecting active filters.
* `GET /analytics/api/dataset-summary/?dataset_id=X`: Fetches file metadata, counts, headers, and column classifications.
* `GET /analytics/api/kpis/?dataset_id=X`: Computes up to 4 dynamic KPI cards.
* `GET /analytics/api/numerical-stats/?dataset_id=X`: Retrieves variable counts, means, medians, ranges, and standard deviations.
* `GET /analytics/api/categorical-stats/?dataset_id=X`: Collects categories lists, unique counts, top variables, and counts.
* `GET /analytics/api/correlation-matrix/?dataset_id=X`: Returns computed Pearson correlation coefficients.
* `GET /analytics/api/time-series/?dataset_id=X`: Computes monthly record volume and financial trend figures.
* `GET /analytics/api/insights/?dataset_id=X`: Lists automatically generated textual summary alerts.

---

## Example Datasets & Verification

1. **Transaction & Sales Dataset** (e.g. `customer_shopping_behavior.csv` or `sample_dataset.csv`):
   - **Detection**: Standard fields (`Sales`, `Profit`, `Quantity`, `Discount`, `Region`, `Category`) are auto-mapped.
   - **Features**: Activates currency selectors and formats (swap dynamically between ₹, $, €, £), displays correlation matrices, colors profit variables dynamically (green if positive, red if negative), and renders time-series lines.
2. **Student Marks Dataset** (e.g. `student_marks_analytics.csv`):
   - **Detection**: Fields (`Student ID`, `Name`, `Math`, `Physics`, `Chemistry`, `Total`) are classified.
   - **Features**: Deactivates all currency selectors and symbols. Average grade KPI cards, grade statistics, and categorical distributions render automatically. Shows clean fallback empty state message for time-series analysis (since there is no date column).

---

## Running Unit Tests
Execute the tests locally to ensure routing, data cleaning, mathematical aggregates, and PDF downloads operate cleanly without failures:
```powershell
python manage.py test
```
The test suite contains **19 unit tests** covering views, form uploads, file validations, currency fallback checks, DRF APIs, automatic insights, and ReportLab PDF downloads.
