# Policy-Aware RAG Framework for Government Scheme Eligibility Verification

Deterministic tri-state policy rule engine (`ELIGIBLE`, `INELIGIBLE`, `INSUFFICIENT_INFORMATION`, `MANUAL_REVIEW`) backed by versioned JSON rules and cited policy sources.

## Setup

### 1. Create and activate a virtual environment

**Linux / macOS:**

```bash
python3 -m venv .venv && source .venv/bin/activate
```

**Windows PowerShell:**

```powershell
py -3.11 -m venv .venv ; .venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation, run once as current user:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 2. Install dependencies and run tests

```bash
pip install -e backend[dev] ; python scripts/dev.py test
```

For optional ML dependencies (`torch`, `sentence-transformers`):

```bash
pip install -e backend[ml]
```

### 3. Environment & database (when running services)

Copy `.env.example` to `.env` (or run `python scripts/dev.py setup`) and start Postgres + pgvector via Docker:

```bash
docker compose up -d
```

## Dev commands

```bash
python scripts/dev.py setup
python scripts/dev.py test
python scripts/dev.py lint
python scripts/dev.py run
```
