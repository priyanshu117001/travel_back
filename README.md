# Travel Planner - Backend (FastAPI + MongoDB)

This repository is a scaffold for the Travel Planner backend using:
- FastAPI (provides automatic OpenAPI / Swagger UI)
- MongoDB via `motor` (async driver)
- JWT-based authentication using `python-jose`
- Password hashing via `passlib`

## Structure
```
/app
  /routers
    auth.py
    circles.py
    trips.py
    agent.py
  db.py
  schemas.py
  main.py
requirements.txt
.env.example
README.md
```

## Quickstart (development)
1. Copy `.env.example` to `.env` and update values.
2. Create a Python virtualenv and install dependencies:
   ```
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Run a local MongoDB (or use Atlas) and ensure `MONGODB_URI` points to it.
4. Start the app:
   ```
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
5. Visit Swagger UI: `http://localhost:8000/docs`

## Notes & Next Steps
- This scaffold implements auth (signup/login) with JWT and basic routers for circles, trips, and agent job creation.
- The agent endpoint only enqueues a job document in MongoDB (status `queued`). Later, we will add worker code to process jobs, call external adapters, and update the job result.
- WebSocket chat skeleton is present in `main.py` (ConnectionManager) for single-process use. For multi-instance deployments, integrate Redis pub/sub.

If you want me to proceed, I'll:
- Implement worker skeleton for agent jobs.
- Add comprehensive tests and sample Postman/OpenAPI examples.
- Expand chat message persistence and pagination.

You asked for full file contents whenever I rewrite — all files generated here are complete and ready to be extended.
