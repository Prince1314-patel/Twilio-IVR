# Sarvam voice agent setup

The phone agent runs on Sarvam Voice Agents. It calls this backend over HTTPS
to check slots and to book, reschedule or cancel appointments.

```
Caller -> Sarvam number -> Sarvam agent "Hospital Appointment Line"
                               | API tools (POST, Bearer token)
                               v
          https://hospital-voice-agent-api.vercel.app/api/sarvam/tools/<tool>
                               v
                     FastAPI (Vercel, bom1) -> Neon Postgres
```

## Backend (Vercel)

- Project: `hospital-voice-agent-api`, root directory `backend`, region `bom1`.
- Env vars: `SARVAM_TOOL_TOKEN` (sensitive), `ENVIRONMENT=production`,
  `DATABASE_URL` (set by the Neon integration).
- Tables are created on startup. `postgres://` URLs are accepted.
- Checks: `GET /health` (app) and `GET /health/db` (database, 503 if down).
- Vercel Authentication covers preview deployments only. Production is public,
  and every tool endpoint requires the bearer token (401 without it).
- If a firewall sits in front, allow Sarvam's IPs: `4.213.167.70`, `35.154.84.150`.

## Agent tools

All six are API tools, `POST BASE_URL/api/sarvam/tools/<name>`, 10 s timeout,
response template `{{message}}`.

| Tool | Filled by the agent | Needs caller ID |
|---|---|---|
| `available_slots` | `date` | no |
| `check_availability` | `date`, `time` | no |
| `book_appointment` | `name`, `appointment_type`, `date`, `time`, `notes` | yes |
| `my_appointments` | none | yes |
| `reschedule_appointment` | `appointment_id`, `date`, `time` | yes |
| `cancel_appointment` | `appointment_id`, `reason` | yes |

### Console steps (cannot be done through the MCP server)

For each tool, in the Sarvam console:

1. Auth: **Bearer**, credential **SARVAM_TOOL_TOKEN** (already in the secret store).
2. Body: add `caller_number` = **@User Identifier** and `interaction_id` =
   **@Interaction ID**. Required for the four tools marked "yes" above.

Never map `caller_number` to anything the caller says. Cancel and reschedule
check ownership against it. If it is missing or not a valid number, the backend
answers `CALLER_ID_MISSING` and changes nothing.

## Responses

Always HTTP 200 with `success`, `code` and `message` (the agent speaks
`message`). Only auth failures differ: 401 for a bad token, 503 if the server
has no token configured.

## Pricing (Sarvam docs, ₹, excl. GST)

- Pay as you go ₹3.50 per minute; Pro ₹3.25 (₹9,999/mo minimum); Growth ₹3.15
  (₹49,999); Business ₹3.00 (₹1,99,999).
- 60-second pulses, rounded up. Unanswered or failed calls are free.
- Sarvam telephony ₹0.20 per 30 s; rented number ₹59 per 30 days; simulated
  test run ₹2.
- Pay as you go limits: 4 concurrent calls, 20 call starts per minute.
