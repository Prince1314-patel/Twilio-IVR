# Setting up the Sarvam voice agent

Agents, tools and phone numbers are configured on the Sarvam platform
(dashboard, or the Sarvam Voice Agents MCP server at
`https://mcp.sarvam.ai/voice-agents`). This repo only needs to be reachable.

## 1. Deploy the backend

- Public HTTPS URL (called `BASE_URL` below).
- Set `SARVAM_TOOL_TOKEN` (`openssl rand -hex 32`) and `DATABASE_URL`.
- If it sits behind a firewall, allow Sarvam's IPs: `4.213.167.70`, `35.154.84.150`.

## 2. Create the API tools

In the agent's Tools, add one **API tool** per row. Method `POST`, URL
`BASE_URL/api/sarvam/tools/<name>`, auth **Bearer** with `SARVAM_TOOL_TOKEN`
(entered through Sarvam's secure secret input, never typed into the tool).
In the JSON body, type `@` to insert variables:
`caller_number` = **User Identifier**, `interaction_id` = **Interaction ID**.
Everything else is filled by the agent. Set **Max wait** to about 10 s.
Response template for every tool: `{{message}}`.

| Name | Body fields filled by the agent |
|---|---|
| `check_availability` | `date` (YYYY-MM-DD), `time` (HH:MM:SS) |
| `available_slots` | `date` |
| `book_appointment` | `name`, `appointment_type` (regular / emergency / followup), `date`, `time`, `notes` (symptoms, in English) |
| `my_appointments` | none |
| `reschedule_appointment` | `appointment_id`, `date`, `time` |
| `cancel_appointment` | `appointment_id`, `reason` |

Responses are always HTTP 200 with `success`, `code` and `message`. Only a bad or
missing token returns 401 (or 503 if the token is not configured).

Never map `caller_number` to anything the caller can say out loud: the
cancel/reschedule ownership check depends on it being the real caller ID.

## 3. Prompt (starting point)

> You are the appointment assistant for <Hospital>. Greet the caller, then help
> them book, reschedule or cancel an appointment. Hours are 09:00–17:00 in
> 30-minute slots. Say "let me check that" before calling a tool. Always call
> `check_availability` before `book_appointment`. Before cancelling or
> rescheduling, call `my_appointments`, confirm which appointment, then act.
> Read back date, time and appointment ID before finishing. For emergencies,
> tell the caller to go to the nearest emergency room.

## 4. Phone number and test

Deploy → Phone Numbers: rent a number from Sarvam or bring your own telephony,
then create an **Inbound** deployment for the agent. Test in the "test agent"
panel before calling the number.

## Pricing (from Sarvam's docs, ₹, excl. GST)

- Pay as you go ₹3.50 per minute (no minimum); Pro ₹3.25 (₹9,999/mo minimum);
  Growth ₹3.15 (₹49,999); Business ₹3.00 (₹1,99,999).
- Billed in 60-second pulses, rounded up. Unanswered/failed calls are free.
- Sarvam telephony ₹0.20 per 30 s; rented number ₹59 per 30 days; simulated
  test run ₹2. Bringing your own provider: no Sarvam telephony charge.
- Pay as you go limits: 4 concurrent calls, 20 call starts per minute.
