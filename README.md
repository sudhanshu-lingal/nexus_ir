# NEXUS IR
Incident response with memory: report, recall, review, approve, resolve, learn.

## Run
`docker compose up --build`, then open http://localhost:8000. Stop: `docker compose down`. Logs: `docker compose logs -f`.
Reset data with the button in the app. Tests: `pip install -r requirements.txt && pytest`.

## Memory
SQLite plus TF-IDF keyword similarity always works. Copy `.env.example` to `.env` and set the Hindsight values to add semantic recall (`retain` on saved post-mortems, `recall` on investigation).

```mermaid
flowchart LR
  Report-->Recall-->Recommend-->Approve-->Simulate-->Postmortem-->Memory-->Recall
```

## Limits
No authentication, so keep it local. Actions are simulated and data is synthetic. No LLM analysis.
