# LibraryDesk — Library Book Issue, Return & Fine Management System

> **A 100% complete, fully functional, professional institutional Library Management System for college libraries.**  
> Designed and engineered for B.Tech Computer Science & Engineering (CSE) academic submission, live demonstration, and institutional deployment.

---

## 1. Project Overview & Objectives

**LibraryDesk** is an enterprise-grade library management application tailored for collegiate institutions. It automates circulation desk workflows, enforces strict academic borrowing limits, dynamically assesses overdue daily fines using financial precision (`Decimal`), manages payment collection receipts, and generates detailed audit reports.

### Key Objectives
- Eliminate manual register errors and physical ledger overhead in college libraries.
- Enforce strict server-side business rules:
  - Maximum 3 active books per student borrower.
  - Strict prevention of duplicate active borrowing of the same title.
  - Real-time stock consistency and safe transaction row-level locking (`SELECT ... FOR UPDATE`).
- Calculate overdue penalty fines dynamically at ₹2.00 per late day with zero floating-point imprecision.
- Provide a responsive user interface adhering to a strict, elegant two-color aesthetic palette: **Vista Blue (`#92ACFF`)** and **Blue Oxford (`#0E0929`)**.

---

## 2. Technology Stack & Principles

- **Application Language**: Pure Python 3 (Python 3.12+).
- **Web Framework**: Flask 3.1 (Application Factory pattern, modular Blueprints).
- **Database Engine**: MySQL Server 8.0+ / 9.0+ (InnoDB Engine, `utf8mb4_unicode_ci`).
- **Database Driver**: `mysql-connector-python` (native transactional connectivity with dictionary cursors).
- **Frontend & Templates**: HTML5 semantic markup rendered server-side via Jinja2.
- **Styling**: Pure custom CSS with CSS Custom Properties / Design Tokens (No Tailwind, no extraneous UI dependencies).
- **Security & Cryptography**: `Werkzeug.security` (scrypt password hashing), session-based state, and CSRF token protection.
- **Testing**: `pytest` 8.0+.
- **Configuration**: `python-dotenv`.

### Pure Server-Side Python Architecture
All business logic, borrowing policy checks, stock validations, and fine calculations are performed strictly on the Python server. Browser JavaScript is limited solely to lightweight interface conveniences (such as mobile drawer toggling, client-side input hints, and password reveal), guaranteeing that no user can bypass business rules or alter database values.

---

## 3. Mandatory Colour Palette & Design System

The application strictly adheres to the institutional two-tone design palette:

| Element | Color Name | HEX Code | Usage |
| :--- | :--- | :--- | :--- |
| **Primary Accent** | **Vista Blue** | `#92ACFF` | Primary buttons, active navigation, focus rings, badges, highlights |
| **Primary Dark** | **Blue Oxford** | `#0E0929` | Sidebar, navigation headers, dark cards, tables, footers, typography |
| **Neutral Canvas** | Soft Slate | `#F8FAFC` | Clean background canvas |
| **Neutral Surface**| Pure White | `#FFFFFF` | Rounded cards, dropdowns, modal layers |
| **Neutral Border** | Cool Grey | `#E2E8F0` | Subtle hairline table dividers and card borders |

---

## 4. Database Design & Schema

The relational schema is implemented in `schema.sql` under the `library_management` database using the **InnoDB** storage engine with foreign key constraints and indexes.

```
+---------------+        1:N        +---------------+        1:N        +-----------------+
|   students    | ----------------> |     loans     | <---------------- |      books      |
+---------------+                   +---------------+                   +-----------------+
| id (PK)       |                   | id (PK)       |                   | id (PK)         |
| student_code  |                   | student_id(FK)|                   | isbn            |
| full_name     |                   | book_id (FK)  |                   | title           |
| email, phone  |                   | issue_date    |                   | author          |
| department    |                   | due_date      |                   | publisher       |
| year_of_study |                   | return_date   |                   | category        |
| is_active     |                   | fine_amount   |                   | total_copies    |
+---------------+                   | status        |                   | available_copies|
                                    +---------------+                   | shelf_location  |
                                            | 1:N                       +-----------------+
                                            v
                                    +-----------------+
                                    |  fine_payments  |
                                    +-----------------+
                                    | id (PK)         |
                                    | loan_id (FK)    |
                                    | amount          |
                                    | payment_date    |
                                    | receipt_number  |
                                    | payment_method  |
                                    +-----------------+
```

### Table Specifications
1. **`users`**: Secure staff accounts with scrypt hashed passwords and role designations (`administrator`, `librarian`).
2. **`students`**: Registered student records with unique roll numbers (`student_code`), contact details, and department.
3. **`books`**: Physical catalog titles with unique ISBN, classification category, shelf coordinates, and strictly tracked `total_copies` vs `available_copies`.
4. **`loans`**: Circulation ledger storing historical and active borrowing instances, issue dates, due dates, return dates, and final assessed fines.
5. **`fine_payments`**: Audit table recording individual payments made against overdue loans, timestamped with unique receipt numbers (`REC-YYYYMMDD-loan_id-xxxxxx`).

---

## 5. Core Business Rules & Formulas

### Rule 1: Maximum Three Active Books
A student cannot hold more than 3 active, unreturned books at any given time.
- Checked using transactional row locking on `students` and active count aggregation.
- Rejects issue requests immediately if active loans $\ge 3$.

### Rule 2: Duplicate Title Borrowing Prevention
A student cannot borrow another copy of the same book title while they already hold an active, unreturned copy.
- Distinct students may borrow different physical copies of the same book simultaneously.

### Rule 3: Physical Availability & Concurrency Locking
- A book can only be issued if `available_copies > 0`.
- Decremented by 1 atomically during issue inside a transaction.
- Incremented by 1 atomically during return inside a transaction (`LEAST(total_copies, available_copies + 1)`).
- Never allows available copies to drop below zero.

### Rule 4: Default Borrowing Period
- Default loan duration is **14 calendar days** (configurable in `.env` via `DEFAULT_LOAN_DAYS`).
$$\text{Due Date} = \text{Issue Date} + 14 \text{ days}$$

### Rule 5 & 6: Fine Calculation & Live Estimation
Fines are charged at **₹2.00 per day** overdue:
$$\text{Overdue Days} = \max(0, \text{Effective Date} - \text{Due Date})$$
$$\text{Fine Amount (₹)} = \text{Overdue Days} \times ₹2.00$$

- **Active Loans**: Live estimated fine is computed in real time against `CURRENT_DATE()` for display on dashboards and tables, without writing speculative daily rows to the database.
- **Completed Return**: The actual return date is captured, the final fine is assessed and permanently recorded into `loans.fine_amount`, and inventory copies are restored in a single atomic transaction.

#### Calculation Examples:
- Returned on or before due date: $\text{Overdue Days} = 0 \implies \text{Fine} = ₹0.00$.
- Returned 1 day late: $1 \times ₹2.00 = ₹2.00$.
- Returned 5 days late: $5 \times ₹2.00 = ₹10.00$.
- Returned 10 days late: $10 \times ₹2.00 = ₹20.00$.

### Rule 7: Fine Payments & Balance Tracking
$$\text{Outstanding Balance} = \text{Assessed Fine} - \sum \text{Successful Payments}$$
- Supports full and partial settlement.
- Validates that payment amount $> ₹0.00$ and $\le \text{Outstanding Balance}$.
- Generates a unique, non-duplicable receipt number and provides a printable institutional receipt.

---

## 6. Project Architecture & Directory Layout

```
library_management_system/
│
├── app.py                   # Flask Application Factory, context processors & error handlers
├── config.py                # Configuration loader with .env bindings & test configs
├── requirements.txt         # Production & testing Python dependencies
├── .env.example             # Safe template of environment variables
├── .env                     # Local environment settings (DB host, port, secrets)
├── .gitignore               # Ignores venv, bytecode, credentials, and temporary caches
├── README.md                # Comprehensive project documentation
├── schema.sql               # MySQL InnoDB DDL schema script
├── run.py                   # Development server execution script
├── create_admin.py          # Secure CLI tool to create initial administrator
├── seed_data.py             # Seed script populating realistic sample students & books
│
├── database/
│   ├── __init__.py          # Database package exports
│   └── connection.py        # Connection factory, cursor context managers, transactions
│
├── models/
│   ├── __init__.py          # Model exports
│   ├── user_model.py        # User entity & serialization
│   ├── student_model.py     # Student entity & serialization
│   ├── book_model.py        # Book entity & serialization
│   └── loan_model.py        # Loan and FinePayment domain models
│
├── services/
│   ├── __init__.py          # Service layer exports
│   ├── auth_service.py      # Password hashing, validation, session management
│   ├── student_service.py   # Student CRUD, validation, borrowing profile metrics
│   ├── book_service.py      # Book catalogue CRUD, filters, inventory checks
│   ├── loan_service.py      # Issue & return transactions with row locking
│   └── fine_service.py      # Financial fine math, Decimal precision, receipts
│
├── routes/
│   ├── __init__.py          # Blueprint registrations
│   ├── auth_routes.py       # Login and logout workflows
│   ├── dashboard_routes.py  # Live institutional statistics dashboard
│   ├── student_routes.py    # Student management, profile views, registration
│   ├── book_routes.py       # Catalogue management, search, category filters
│   ├── loan_routes.py       # Issue desk, return workflow, loan history, fine payments
│   └── report_routes.py     # 8 institutional reports, print layouts & safe CSV export
│
├── utils/
│   ├── __init__.py          # Utility exports
│   └── security.py          # Login required decorator and CSRF token validator
│
├── templates/
│   ├── base.html            # Main HTML layout with Inter font and responsive sidebar
│   ├── login.html           # Professional login interface
│   ├── dashboard.html       # Real-time statistics, quick action shortcuts, overdue alerts
│   ├── students/            # Student management views (index, add, edit, view)
│   ├── books/               # Book catalogue views (index, add, edit, view)
│   ├── loans/               # Circulation views (issue, return, history)
│   ├── fines/               # Fine management views (index, pay, receipt)
│   ├── reports/             # Reports index and interactive dynamic report table
│   ├── errors/              # 403, 404, 500 error pages
│   └── components/          # Reusable Jinja2 components (navbar, sidebar, flash, pagination)
│
├── static/
│   └── css/
│       ├── style.css        # Design tokens, variables, typography, and base styles
│       ├── components.css   # Cards, tables, badges, buttons, receipts
│       └── responsive.css   # Responsive layout rules and media queries
│
└── tests/
    ├── __init__.py          # Test suite package
    ├── test_fines.py        # Fine calculation math, Decimal precision & rate tests
    ├── test_loan_rules.py   # Business rule limits (max 3, duplicates, stock, returns)
    ├── test_validations.py  # Server-side input validation tests
    └── test_auth.py         # Password hashing & route protection tests
```

---

## 7. Installation & Setup Guide (Windows PowerShell)

Follow these steps to set up and run LibraryDesk on Windows using Visual Studio Code and PowerShell:

### Step 1: Clone or Open Project in VS Code
Open the project root folder in Visual Studio Code:
```powershell
cd "c:\Users\hemanth33\OneDrive\Desktop\Library Management System"
```

### Step 2: Create and Activate Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Step 3: Install Required Dependencies
```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Step 4: Configure Database and Import Schema
Verify that MySQL is running on port 3306. Import the schema using MySQL CLI or PowerShell:
```powershell
Get-Content schema.sql -Raw | & "C:\Program Files\MySQL\MySQL Server 9.6\bin\mysql.exe" -u root
```

### Step 5: Configure Environment Variables
Copy `.env.example` to `.env` and verify database credentials:
```powershell
Copy-Item .env.example .env
```
Ensure `.env` contains your MySQL settings:
```ini
SECRET_KEY=b91a7e2c9438d821ea8f76395dcfae9187cb234b67e891234
FLASK_ENV=development
FLASK_DEBUG=1
PORT=5000

DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=
DB_NAME=library_management

MAX_ACTIVE_BOOKS=3
DEFAULT_LOAN_DAYS=14
FINE_RATE_PER_DAY=2.00
```

### Step 6: Run Safe Database Migrations & Seed Department Catalogue
Apply idempotent schema migrations (preserves all existing records) and seed 400+ engineering books across 8 departments (`CSE`, `AI/DS`, `ECE`, `EEE`, `MECH`, `CIVIL`, `CHEM`, `IT`):
```powershell
.\.venv\Scripts\python.exe -m database.migrations
.\.venv\Scripts\python.exe -m database.seed_department_books
```

### Step 7: Create Administrator Account
Run the secure administrator creation utility:
```powershell
.\.venv\Scripts\python.exe create_admin.py --username admin --name "Chief Librarian" --password admin123
```

### Step 8 (Optional): Seed Sample Institutional Data
Populate realistic sample students and circulation records:
```powershell
.\.venv\Scripts\python.exe seed_data.py
```

### Step 9: Start the Local Web Server
Launch the Flask application:
```powershell
.\.venv\Scripts\python.exe run.py
```
Open your browser and navigate to:
**`http://127.0.0.1:5000/`**

---

## 8. Automated Test Suite Execution

Execute the complete automated unit, security, QR, mobile pairing, notification, email, analytics, recommendation, digital library, activity log, and integration test suite using `pytest`:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

The test suite covers:
- **`tests/test_auth.py`**: Password hashing (`scrypt`), hash verification, and unauthenticated route redirects.
- **`tests/test_rbac_student_auth.py`**: Student self-registration, duplicate rejection, student login, and strict staff vs. student RBAC enforcement (`403` isolation).
- **`tests/test_student_portal.py`**: Student profile updates, magic-byte validated photo uploads, and per-student dashboard isolation.
- **`tests/test_reservations.py`**: Advance reservations, FIFO waiting queue, return-to-queue allocation, cancellation, and 48-hour expiry handling.
- **`tests/test_catalogue_and_covers.py`**: 50+ genuine titles per department (8 departments), idempotent seeding, and book cover/fallback resolution.
- **`tests/test_qr_management.py`**: Physical `book_copies` QR generation, idempotency, camera/manual lookup, copy-level issue/return, LOST/DAMAGED stock sync, and borrower privacy.
- **`tests/test_mobile_connect_and_ux.py`**: Secure QR "Connect My Phone" pairing, single-use & expiry rules, cross-account 403 isolation, device revocation, simplified student/staff navigation, and Vista Blue / Blue Oxford palette restoration.
- **`tests/test_notifications_and_email.py`**: Student Notification Centre privacy, read/unread state, deduplicated SMTP delivery, preferences, and non-blocking failure handling.
- **`tests/test_analytics_and_recommendations.py`**: Real-data SQL aggregations with filters and history/fallback book recommendations.
- **`tests/test_digital_library_and_logs.py`**: Strict PDF validation (`%PDF-`), storage outside `static/`, authorized streaming/downloads, and secret-redacted immutable admin activity logs.
- **`tests/test_overview_and_animations.py`** & **`tests/test_home_page.py`**: Public landing page, animated workflows, and brand-clean UI verification.
- **`tests/test_production_and_ui.py`**: `/health` endpoint, HTTP security headers, `ProductionConfig` hardening, SQL-safe sorting, payment pagination, and route rendering for all roles.
- **`tests/test_fines.py`**, **`tests/test_loan_rules.py`**, **`tests/test_validations.py`**: Core borrowing rules, fine math, and input validations.

---

## 9. Production Deployment Guide (Public HTTPS URL)

LibraryDesk is production-ready with **Gunicorn** (`Procfile`), **Render Blueprint** (`render.yaml`), `ProxyFix` HTTPS support, MySQL connection pooling (`DB_POOL_SIZE`), and a `/health` readiness endpoint.

### Step 1: Provision Managed MySQL Database
1. Create a managed MySQL 8.0+ database (e.g., **Aiven for MySQL**, **DigitalOcean Managed MySQL**, **AWS RDS**, or **Railway MySQL**).
2. Note the host, port, database name (`library_management`), username, and password.

### Step 2: Safely Migrate Schema & Transfer Existing Records
> **Never reset or overwrite your local database.** Export only from local and import into the hosted MySQL server:
```powershell
# 1. Export your local database safely (read-only dump)
mysqldump -h localhost -u root -p --single-transaction --routines --triggers library_management > library_backup.sql

# 2. Import into your hosted MySQL database
mysql -h <HOSTED_DB_HOST> -P <HOSTED_DB_PORT> -u <HOSTED_DB_USER> -p <HOSTED_DB_NAME> < library_backup.sql
```
Alternatively, point `.env` or your shell variables to the hosted DB and run idempotent migrations:
```powershell
.\.venv\Scripts\python.exe -m database.migrations
.\.venv\Scripts\python.exe -m database.seed_department_books
```

### Step 3: Push Code to GitHub (Never Commit `.env`)
Verify `.gitignore` excludes `.env`, `.venv/`, and `__pycache__/`, then push the repository to GitHub.

### Step 4: Deploy to Render (or Railway / Heroku)
1. In **Render**, click **New + -> Blueprint** (or **Web Service**) and connect your GitHub repository (`render.yaml` is pre-configured).
2. Configure the following **Environment Variables** in Render:
   - `FLASK_ENV=production`
   - `FLASK_DEBUG=0`
   - `SESSION_COOKIE_SECURE=1`
   - `SECRET_KEY=<generate-strong-random-hex>`
   - `PUBLIC_BASE_URL=https://<your-service>.onrender.com` (used for mobile QR pairing URLs)
   - `PAIRING_TOKEN_SECONDS=180`
   - `DB_HOST=<hosted-mysql-host>`
   - `DB_PORT=<hosted-mysql-port>`
   - `DB_USER=<hosted-mysql-user>`
   - `DB_PASSWORD=<hosted-mysql-password>`
   - `DB_NAME=library_management`
   - `DB_POOL_SIZE=8`
   - `DIGITAL_UPLOAD_ROOT=/var/data/protected_pdfs` (mount persistent disk outside `static/` for Digital Library PDFs)
   - `MAIL_ENABLED=1`, `SMTP_HOST`, `SMTP_PORT=587`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS=1`, `MAIL_FROM_EMAIL`, `MAIL_FROM_NAME` (optional SMTP email alerts)
3. Deploy the service. Render runs:
   - Build: `pip install -r requirements.txt`
   - Start: `sh -c "python -m database.migrations && gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60 app:app"`
4. Verify the deployment by visiting:
   - `https://<your-service>.onrender.com/health` → expects `{"status": "ok", "database": "connected"}`
   - `https://<your-service>.onrender.com/login` → opens the live HTTPS LibraryDesk portal.

---

## 10. Security & Error Handling

- **Credential Safety**: Plaintext passwords are never stored. Passwords are cryptographically salted and hashed using `scrypt`.
- **SQL Injection Prevention**: All queries across models and services use strictly parameterized queries (`%s` placeholders) and allowlisted sort columns.
- **Role-Based Access Control**: Staff routes enforce `@staff_required`; student routes enforce `@student_required` and strict `student_id` session scoping.
- **CSRF & HTTP Security Headers**: Global CSRF validation on all state-modifying requests plus `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy` (`camera=(self)` for QR scan), `HttpOnly` / `SameSite=Lax` / `Secure` session cookies, and 20 MB `MAX_CONTENT_LENGTH`.
- **QR Mobile Pairing Security**: Short-lived, single-use, SHA-256 hashed pairing tokens strictly bound to the generating account, requiring normal mobile login, explicit user confirmation, sliding-window rate limiting, and revocable connected device records.
- **Secure File Uploads**: Profile and cover uploads validate file extension, size limit, and image magic bytes (`PNG`, `JPEG`, `WEBP`).
- **Formula Injection Safeguards**: CSV exports sanitize cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r`.

---

## 10. College Demonstration Checklist

| Requirement | Implementation Module | Status |
| :--- | :--- | :--- |
| **Pure Python Stack** | Flask, Jinja2, Python 3, MySQL Connector | Complete |
| **Vista Blue & Blue Oxford** | `style.css`, `components.css`, `responsive.css` | Complete |
| **Max 3 Active Books** | `services/loan_service.py` (Rule 1) | Tested & Verified |
| **Duplicate Issue Prevention**| `services/loan_service.py` (Rule 2) | Tested & Verified |
| **Stock Consistency** | `services/loan_service.py` (Rule 3) | Tested & Verified |
| **14-Day Borrowing Period** | `services/fine_service.py` (Rule 4) | Tested & Verified |
| **₹2/Day Fine Formula** | `services/fine_service.py` (Rule 5 & 6) | Tested & Verified |
| **Fine Payments & Receipts** | `services/fine_service.py` (Rule 7) | Tested & Verified |
| **8 Institutional Reports** | `routes/report_routes.py` (Rule 8.I) | Tested & Verified |
| **Printable Receipts** | `templates/fines/receipt.html` (`@media print`) | Tested & Verified |
| **Automated pytest Suite** | `tests/` (all 4 test modules) | 100% Pass |

---

## 11. Authors & License
- **Project**: LibraryDesk — Library Book Issue, Return & Fine Management System
- **Intended Audience**: Department of Computer Science & Engineering, College Academic Evaluation
- **License**: Educational MIT License
