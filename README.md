# SaaS Multi-Tenant Management API

A backend REST API for managing multiple organizations, memberships, roles, permissions, subscriptions, usage records, and audit logs in a shared application environment.

## Overview

The SaaS Multi-Tenant Management API is built with FastAPI and PostgreSQL. It follows a modular, layered architecture and supports multiple organizations with tenant-aware data access.

## Clone Repository

Clone the repository to your local machine:

```bash
git clone https://github.com/MKdir75/saas-multitenant-management-api.git
```

Navigate to the project directory:

```bash
cd saas-multitenant-management-api
```

### Core Features

- Multi-tenant organization management
- User authentication with JWT access and refresh tokens
- Organization memberships and invitations
- Role-Based Access Control (RBAC)
- Role and permission management
- Subscription and plan management
- Usage tracking and records
- Audit logging
- PostgreSQL database integration
- Database migrations with Alembic
- Docker-based development and production environments
- Automated CI with GitHub Actions
- Prepared EC2 self-hosted runner deployment workflow

## Technology Stack

| Category | Technology |
|---|---|
| Language | Python 3.13 |
| API Framework | FastAPI |
| Database | PostgreSQL 17 |
| ORM | SQLAlchemy 2.x |
| Database Driver | asyncpg |
| Migrations | Alembic |
| Validation | Pydantic v2 |
| Authentication | JWT |
| Password Hashing | Argon2 |
| Testing | Pytest, HTTPX |
| Linting | Ruff |
| Containerization | Docker, Docker Compose |
| Reverse Proxy | Nginx |
| CI/CD | GitHub Actions |
| Deployment Target | AWS EC2 |

## Project Architecture

The project uses a modular, layered architecture.

```text
saas-multitenant-management-api/
│
├── .github/
│   └── workflows/
│       ├── ci.yml
│       └── deploy.yml
│
├── alembic/
│   └── versions/
│
├── docker/
│   └── nginx.conf
│
├── src/
│   └── app/
│       ├── api/
│       ├── core/
│       ├── database/
│       ├── middleware/
│       ├── models/
│       ├── modules/
│       ├── repositories/
│       ├── schemas/
│       ├── services/
│       └── main.py
│
├── tests/
│   ├── integration/
│   ├── unit/
│   └── conftest.py
│
├── .dockerignore
├── .env.example
├── .env.prod.example
├── .gitignore
├── alembic.ini
├── Dockerfile
├── Dockerfile.dev
├── docker-compose.yml
├── docker-compose.prod.yml
├── pyproject.toml
├── pytest.ini
├── requirements.txt
├── requirements-prod.txt
└── README.md
```

## Getting Started

### Prerequisites

For local development without Docker:

- Python 3.13
- PostgreSQL 17
- Git

For Docker-based development:

- Docker Desktop
- Docker Compose

## Environment Configuration

The project uses environment variables for application, database, security, and logging configuration.

### Development environment

Create a development environment file:

```powershell
Copy-Item .env.example .env
```

Update `.env` with your local PostgreSQL credentials and a secure secret key.

Important settings:

```env
APP_ENV=development
DEBUG=True

SECRET_KEY=replace_with_a_secure_secret_at_least_32_characters

DATABASE_URL=postgresql+asyncpg://postgres:your_password@localhost:5432/saas_db
```

Do not commit `.env` to Git.

### Production environment

Create the production environment file:

```powershell
Copy-Item .env.prod.example .env.prod
```

Configure production credentials and security settings.

Production should use:

```env
APP_ENV=production
DEBUG=False
```

Use a strong, unique production secret key and database password.

Never commit `.env.prod` or production secrets to the repository.

## Running with Docker

### Development environment

The development Compose configuration uses:

- FastAPI container
- PostgreSQL 17 container
- Source-code bind mounts for live reload
- Persistent PostgreSQL volume

Start the development environment:

```powershell
docker compose up -d --build
```

Check running containers:

```powershell
docker compose ps
```

View API logs:

```powershell
docker compose logs -f api
```

View database logs:

```powershell
docker compose logs -f db
```

Development endpoints:

| Service | URL |
|---|---|
| API | http://localhost:8004 |
| Swagger UI | http://localhost:8004/docs |
| ReDoc | http://localhost:8004/redoc |
| Health Check | http://localhost:8004/api/v1/health/ |
| PostgreSQL | localhost:5437 |

Run database migrations:

```powershell
docker compose exec api alembic upgrade head
```

Stop development containers:

```powershell
docker compose down
```

This command does not remove the persistent database volume.

## Running without Docker

Activate the virtual environment:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

Configure `.env` and make sure PostgreSQL is running.

Run migrations:

```powershell
alembic upgrade head
```

Start the API:

```powershell
$env:PYTHONPATH = "src"
uvicorn app.main:app --reload
```

If Python cannot find the application package in a local terminal, setting `PYTHONPATH` as shown above allows Python to locate the application inside `src`.

## Production Docker Deployment

The production Compose configuration contains three services:

- API: FastAPI application
- DB: PostgreSQL database
- Nginx: Reverse proxy

Validate the production Compose configuration:

```powershell
docker compose --env-file .env.prod -f docker-compose.prod.yml config --quiet
```

Build and start production services:

```powershell
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
```

Check service status:

```powershell
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
```

View logs:

```powershell
docker compose --env-file .env.prod -f docker-compose.prod.yml logs -f
```

Run database migrations:

```powershell
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm api alembic upgrade head
```

Production services:

| Service | Exposure |
|---|---|
| Nginx | Host port 80 |
| FastAPI | Internal port 8000 |
| PostgreSQL | Internal port 5432 |

The current production Compose setup uses HTTP. Configure HTTPS/TLS and an appropriate domain before exposing authentication or other sensitive traffic publicly.

## Database Migrations

Alembic manages database schema changes.

Create a migration:

```powershell
alembic revision --autogenerate -m "describe your change"
```

Apply migrations:

```powershell
alembic upgrade head
```

Check current migration:

```powershell
alembic current
```

View migration history:

```powershell
alembic history
```

Review autogenerated migration files before applying them.

## Testing

The project uses Pytest and HTTPX for automated testing.

The test configuration uses an isolated PostgreSQL database named:

```text
saas_test_db
```

The test configuration deliberately targets this database rather than the normal application database.

Make sure PostgreSQL is running and the test database exists before executing tests locally.

Run the existing test suite:

```powershell
pytest -v
```

Run unit tests:

```powershell
pytest tests/unit -v
```

Run integration tests:

```powershell
pytest tests/integration -v
```

## Code Quality

Ruff is used for linting.

Run:

```powershell
ruff check src tests
```

## CI/CD Pipeline

The project includes two GitHub Actions workflows.

### Continuous Integration (CI)

File:

```text
.github/workflows/ci.yml
```

The CI workflow is configured to run on pushes and pull requests targeting:

- `main`
- `develop`

It performs:

1. Repository checkout
2. Python 3.13 setup
3. PostgreSQL 17 service startup
4. Dependency installation
5. Ruff lint checks
6. Alembic database migrations
7. Existing Pytest suite execution

CI uses GitHub-hosted Ubuntu runners.

### Continuous Deployment (CD)

File:

```text
.github/workflows/deploy.yml
```

The deployment workflow is prepared for an AWS EC2 self-hosted GitHub Actions runner.

The intended deployment process:

1. Wait for successful CI on `main`.
2. Execute the deployment job on the EC2 self-hosted runner.
3. Synchronize application files.
4. Preserve the server-side `.env.prod`.
5. Validate production Docker Compose configuration.
6. Build the production API image.
7. Apply Alembic migrations.
8. Deploy services using Docker Compose.
9. Verify the production health endpoint.

The runner requires these labels:

```text
self-hosted
linux
x64
saas-prod
```

The EC2 deployment environment must have:

- Docker Engine
- Docker Compose plugin
- GitHub Actions self-hosted runner
- rsync
- Permission to run Docker commands
- Production `.env.prod` file
- Deployment directory:

```text
/opt/saas-multitenant-management-api
```

The CD workflow is prepared but requires an online EC2 self-hosted runner before deployment can execute successfully.

## Security Considerations

- Keep production secrets outside Git.
- Use strong JWT signing keys.
- Do not expose PostgreSQL publicly.
- Use HTTPS/TLS in production.
- Restrict access to the EC2 instance.
- Keep production database backups.
- Review Alembic migrations before deployment.
- Avoid running containers with unnecessary privileges.

## Current Deployment Status

The Docker development and production configurations have been prepared and locally verified.

The GitHub Actions CI/CD workflows have been created. Actual GitHub CI execution and AWS EC2 deployment remain pending repository push and runner setup.

## License

No license has been specified yet.
