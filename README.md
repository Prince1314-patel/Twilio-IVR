# Healthcare Voice Agent — Appointment Backend

Phone appointment booking, rescheduling and cancellation, powered by
[Sarvam Voice Agents](https://docs.sarvam.ai/voice-agents/overview) (Samvaad).

Sarvam owns the phone number, speech-to-text, the LLM conversation and
text-to-speech. This repository is the **hospital backend**: it holds the
appointment database and the rules, and exposes them to the Sarvam agent as
HTTPS tools.

```
Caller ──► Sarvam number ──► Sarvam agent (STT + LLM + TTS)
                                  │  API tool: HTTPS POST + Bearer token
                                  ▼
                     /api/sarvam/tools/*   (this repo, FastAPI)
                                  ▼
                       appointment rules + PostgreSQL
```

## Tool endpoints

All are `POST /api/sarvam/tools/<name>` with `Authorization: Bearer $SARVAM_TOOL_TOKEN`.
`caller_number` must be mapped to Sarvam's **User Identifier** variable.

| Tool | Purpose |
|---|---|
| `check_availability` | Is a date/time slot free? Suggests alternatives. |
| `available_slots` | Free slots on a date. |
| `book_appointment` | Book for the caller (their phone number is the account key). |
| `my_appointments` | The caller's upcoming appointments. |
| `reschedule_appointment` | Move one of the caller's appointments (ownership checked). |
| `cancel_appointment` | Cancel one of the caller's appointments (ownership checked). |

Setup of the Sarvam side (tool definitions, prompt, phone number):
[`docs/SARVAM_SETUP.md`](docs/SARVAM_SETUP.md).

There are also plain REST routes for appointments and availability
(`/api/appointments`, `/api/availability`); see `/docs` when the server runs.

## Run locally

```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # set DATABASE_URL and SARVAM_TOOL_TOKEN
python -m app.database.init_db
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Generate the token with `openssl rand -hex 32`. If `SARVAM_TOOL_TOKEN` is
empty the tool endpoints refuse every request.

## Tests

```bash
cd backend
DATABASE_URL=sqlite:///./test.db python -m pytest tests/test_sarvam_tools.py
```

The rest of `backend/tests` contains older tests, some of which already fail.

## Layout

- `backend/app/apis/sarvam_tools.py`: Sarvam tool endpoints.
- `backend/app/database/tools/appointment_tools.py`: validated appointment operations.
- `backend/app/database/`: models, sessions, manager.
- `backend/app/services/`: appointment and availability services.
