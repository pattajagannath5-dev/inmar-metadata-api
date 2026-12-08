# Inmar Retail Metadata & SKU REST API

Django + Django REST Framework + PostgreSQL service implementing a 4-level hierarchical retail metadata API (`Location -> Department -> Category -> SubCategory`) and a resilient SKU matching/search API.

## Architecture Highlights

- **Strict Relational Metadata Tree:** `Location`, `Department`, `Category`, and `SubCategory` use foreign keys with case-insensitive `UniqueConstraint`s per parent scope and `on_delete=models.PROTECT`.
- **Safe `DELETE` Protection:** Attempting to `DELETE` a metadata node that still has child records (or SKUs referencing a `SubCategory`) returns `409 Conflict`.
- **Uniform Error Envelope & Production Logging:** Centralized DRF exception handler formats all API errors (`400`, `404`, `409`, `500`) consistently under `{"error": {"code", "status_code", "message", "details"}}` with structured `stdout` logging (`LOG_LEVEL`).
- **Pagination:** List and SKU search endpoints return paginated responses (`page`, `page_size` up to `100`, default `25`).
- **Resilient SKU Ingestion & Search (`TaxonomyResolver`):**
  - Trims whitespace (e.g., `SKU 18`) and normalizes the known location typo `Permiter` -> `Perimeter` (`mapping_status = NORMALIZED`).
  - Preserves unmapped rows (`SKUs 4, 6, 9, 13, 17`) with `subcategory = NULL`, `mapping_status = UNMAPPED`, and `raw_metadata` intact rather than dropping rows or inventing invalid taxonomy nodes.
  - Queries match across both canonical linked taxonomy and unmapped raw fields, so `(Perimeter, Bakery, Bakery Bread, Bagels)` returns **SKUs 1 & 14**.

## Quick Start

### 1. Start PostgreSQL via Docker Compose
```powershell
docker compose up -d
```

### 2. Activate Virtual Environment & Run Migrations
```powershell
.\.venv\Scripts\Activate.ps1
python manage.py migrate
```

### 3. Seed Meta-Data and SKU Data
```powershell
python manage.py seed_data
```

### 4. Run Tests
```powershell
python manage.py test
```

### 5. Run the Server & Open Swagger UI
```powershell
python manage.py runserver
```
Open: `http://127.0.0.1:8000/api/docs/`

## Key Endpoints

### Nested Meta-Data CRUD (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`)
- `/api/v1/location/`
- `/api/v1/location/{location_id}/`
- `/api/v1/location/{location_id}/department/`
- `/api/v1/location/{location_id}/department/{department_id}/`
- `/api/v1/location/{location_id}/department/{department_id}/category/`
- `/api/v1/location/{location_id}/department/{department_id}/category/{category_id}/`
- `/api/v1/location/{location_id}/department/{department_id}/category/{category_id}/subcategory/`
- `/api/v1/location/{location_id}/department/{department_id}/category/{category_id}/subcategory/{subcategory_id}/`

### SKU Search & CRUD
- `GET /api/v1/sku/?location=Perimeter&department=Bakery&category=Bakery%20Bread&subcategory=Bagels`
- `POST /api/v1/sku/search/` with JSON body:
  ```json
  {
    "location": "Perimeter",
    "department": "Bakery",
    "category": "Bakery Bread",
    "subcategory": "Bagels"
  }
  ```
- `GET /api/v1/sku/?mapping_status=UNMAPPED` (data quality audit)
- `POST /api/v1/sku/`, `GET/PUT/PATCH/DELETE /api/v1/sku/{sku}/`
- `GET /health/` (service & PostgreSQL connectivity health check)

## Deploy to Render (Blueprint)

This repo includes [render.yaml](render.yaml) and [build.sh](build.sh) for one-click Blueprint deployment with managed PostgreSQL:

1. Commit and push this repository to GitHub/GitLab.
2. In the Render Dashboard, choose **New +** -> **Blueprint** and select your repository.
3. Render provisions:
   - **`inmar-metadata-db`**: Managed PostgreSQL database
   - **`inmar-metadata-api`**: Python Web Service running `gunicorn config.wsgi:application`
4. During deploy, `bash build.sh` automatically runs `collectstatic`, `migrate`, and `seed_data`, and Render verifies readiness at `/health/`.
5. Once live, open `https://<your-service>.onrender.com/api/docs/` for Swagger UI.

