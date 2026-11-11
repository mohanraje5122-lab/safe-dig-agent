# SafeDig Agent

Agentic document intake, validation and upload for SafeDig utility plans.

| Part | Folder | Default address |
| --- | --- | --- |
| API and built UI | `backend/app/api`, `frontend/` | http://localhost:8010 |
| Agent worker and MCP servers | `backend/app/orchestrator`, `agents`, `mcp_servers` | background process |
| Demo client (test receiver) | `demo_client/` | http://localhost:8100 |

## First-time setup

Needs Python 3.11, Node 20 or later, and PostgreSQL. Run these from the project root.

```powershell
# 1. Database (use your own postgres password)
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -c "CREATE DATABASE safedig_agent"

# 2. Backend
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python scripts\setup_env.py --database-url "postgresql://postgres:YOUR_PASSWORD@localhost:5432/safedig_agent"
.venv\Scripts\python scripts\migrate.py      # prints the first admin password once

# 3. Frontend
cd ..\frontend
npm install
npm run build
```

Back up `backend/.env`. Its `APP_MASTER_KEY` decrypts every stored credential.

## Running

Open three terminals.

```powershell
# API and UI: http://localhost:8010
cd backend;  .venv\Scripts\python -m uvicorn app.api.main:app --port 8010

# Agent worker
cd backend;  .venv\Scripts\python -m app.orchestrator.worker

# Demo client: http://localhost:8100   (run from the project root)
backend\.venv\Scripts\python -m uvicorn demo_client.app:app --port 8100
```

For UI development, run `npm run dev` in `frontend/` and open http://localhost:5173.

## Quick test

1. Sign in and set a new password.
2. Admin > Email & Paths > Folders > Add path, pointing at an empty folder.
3. Admin > Integration > Endpoint URL `http://localhost:8100/api/safedig/upload` > Save.
4. Admin > AI Settings > enter the Azure OpenAI endpoint and key > Save and test.
5. Copy PDFs into the folder, named `OrderNo_DocumentName_UserId.pdf`, for example `5003659058_Gas_ADMIN.pdf`.
6. Open Order Summary, confirm the answers, and press Upload. The demo client shows what arrived.

## Where documents are stored

Documents are stored as `Year/Month/Day/OrderNo`, for example `2026/11/09/5003659058`, using the date they were received.

Email documents: each attachment is processed on its own, and its order number comes only from Scheme/Reference inside that PDF. It waits in `Year/Month/Day/NoOrder` until the number is read. If the PDF has none, it stays there and fails validation until a user assigns an order number and user from the Dashboard (Needs Order Number).

Folder documents: order number, document type and UserId come only from the file name, `OrderNo_DocumentName_UserId.pdf`.

| Location | Root |
| --- | --- |
| Our store | `backend/storage/documents` |
| Client, Path upload | The receiver path set in Admin > Integration |
| Client, Base64 upload | The client saves the file. Each document carries `storageFolder` in the JSON. |

## Tests

```powershell
cd backend
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest tests -q
```
