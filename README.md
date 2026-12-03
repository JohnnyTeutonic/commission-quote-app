# Commission Quote App

A small web application that takes loan details and shows a commission quote, with a mock of the third-party vendor Commission Quote API to build against until the real one is available.

```
Browser  ──POST /api/quotes──▶  quote_app (backend)  ──POST /quotes + api-key──▶  vendor_api (mock vendor)
 form, loading, errors           validates input, holds the key,                    checks the key, prices the quote,
                                 times out, retries, maps errors                    fails at random
```

There are two separate services, as there will be in production:

- **`quote_app/`** is our application: a FastAPI backend that also serves the static front end (plain HTML, CSS and JavaScript; no build step).
- **`vendor_api/`** is the mock vendor: a second FastAPI service. `quote_app` imports nothing from it; they share only the HTTP contract.

## Run it

You need Python 3.11 or later.

**1. Install**

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

**2. Configure**

```bash
# Windows:
copy .env.example .env
# macOS / Linux:
cp .env.example .env
```

The defaults in `.env.example` work for local use. Both services read `VENDOR_API_KEY` from `.env`, and both refuse to start without it.

**3. Start the mock vendor API** (terminal 1)

```bash
uvicorn vendor_api.main:app --factory --port 8001
```

**4. Start the web application** (terminal 2)

```bash
uvicorn quote_app.main:app --factory --port 8000
```

**5. Open** <http://127.0.0.1:8000>, enter a loan and press **Generate Quote**.

To see the failure handling, set `VENDOR_FAILURE_RATE=1` in `.env` and restart the vendor: every quote now fails and the page shows the error state. Stop the vendor altogether to see the "unavailable" path.

## Run the tests

```bash
pytest
```

61 tests, about ten seconds, no network and no running servers needed.

| File | What it covers |
|---|---|
| `tests/test_vendor_api.py` | The mock vendor: api-key enforcement, the contract, pricing and rounding, simulated failures |
| `tests/test_vendor_client.py` | Our vendor client: the api-key header, retry and back-off, timeouts, each error translation, responses that break the contract |
| `tests/test_quote_app.py` | Our API: input validation, error responses that leak nothing, and end-to-end tests with the real client talking to the real mock in memory |

## The contract

`POST /quotes` with header `api-key: <key>`

```json
// request
{ "loanAmount": 250000, "loanTermInMonths": 36, "riskBand": "MEDIUM" }

// response
{ "quoteId": "26709c85-…", "commissionRate": 0.015, "totalCommission": 3750.0 }
```

| Mock vendor response | When |
|---|---|
| `401` | The `api-key` header is missing or wrong. Checked before the payload, so an unauthenticated caller learns nothing about the contract. |
| `422` | The payload does not match the contract. |
| `503` | Simulated outage, at random. `VENDOR_FAILURE_RATE` sets the probability (default 0.2). |

The real pricing rules are unknown, so the mock uses placeholders (`vendor_api/pricing.py`): 1.0%, 1.5% and 2.0% for LOW, MEDIUM and HIGH, plus 0.25% for terms over 60 months.

## Design decisions

**The browser never calls the vendor.** The vendor API is secured with a key, and anything shipped to a browser is public. So the front end calls our own backend, and the backend adds the key. This also gives one place for validation, timeouts, retries and logging.

**One module owns the vendor integration.** `quote_app/vendor_client.py` holds everything about talking to the vendor and turns every failure into one of five exceptions. The route handler is three lines. When the real API arrives, changes should stay inside that module and `.env`.

**Failures are handled by kind:**

| What happens at the vendor | What we do | What the user sees |
|---|---|---|
| Timeout, connection error or `5xx` | Retry, up to 3 attempts, pausing 0.2 s then 0.4 s | Usually nothing. If every attempt fails: "took too long" (`504`) or "temporarily unavailable" (`502`), with an invitation to try again |
| `401` / `403` (our key is wrong) | No retry. Logged as an error: this is our configuration fault | "We could not generate a quote. Please contact support." (`502`) |
| Other `4xx` | No retry: the same request would fail again | Same generic message (`502`) |
| `200` with a body that breaks the contract | No retry. Logged as an error | Same generic message (`502`) |

Retrying a `POST` is only safe because generating a quote changes nothing at the vendor. If the real API stores quotes or charges per call, the client should send an idempotency key.

**Input is validated three times, for three reasons.** In the browser, for instant feedback. In our backend, because the browser cannot be trusted. At the vendor, because it is a separate system. The limits: amount above 0 and at most $100,000,000 with at most two decimal places; term a whole number from 1 to 480 months; risk band one of the three values.

**Every error has one shape:** `{"error": {"code", "message", "fields"?}}`. The message is written for the user. Vendor status codes, response bodies and the key stay in the server log; a test asserts they never reach the browser.

**Money is calculated in `Decimal`** and rounded once, half-up, to the cent. The contract shows JSON numbers, so amounts are numbers on the wire. If the real vendor allows it, decimal strings or integer cents would be safer.

**Both apps are built by a `create_app(...)` factory** that accepts its settings, its random source and its vendor client. That is what lets the tests script failures exactly, with no monkey-patching and no sleeping.

**Security, in short:**

- The key lives in the environment, never in code or the repository (`.env` is git-ignored), and never reaches the browser.
- The vendor compares keys in constant time (`secrets.compare_digest`).
- The front end writes all dynamic text with `textContent`, so nothing from the user or the server is interpreted as HTML.
- Unknown fields are rejected, and interactive API docs are switched off.

## Assumptions

- Amounts are in Australian dollars.
- Generating a quote has no side effects at the vendor (see the note on retries).
- The real vendor will signal bad credentials with `401`/`403` and outages with `5xx`.
- The users are staff on an internal network. The app has no login of its own; see below.

## With more time

- **User authentication and authorisation** for our own API (staff single sign-on), plus rate limiting. Today anyone who can reach the app can request quotes.
- **A circuit breaker** in the vendor client, so a long vendor outage fails fast and stops queueing retries.
- **Structured logs and metrics**, with a request ID passed from the browser through to the vendor: quote latency, retry counts and failure rates by kind.
- **Contract tests** run against the vendor's sandbox once it exists, to catch drift between the mock and the real API.
- **Browser tests** (Playwright) for the loading and error states, and a JavaScript unit test for the form validation.
- **Packaging:** a Dockerfile per service, a compose file, and CI running lint and tests on every push.
- **Secrets from a managed store** (for example AWS Secrets Manager or Azure Key Vault), with key rotation.
- **Random added latency** in the mock, to exercise the timeout path over real HTTP as well as in tests.

## How I used AI

I built this with Claude Code (Anthropic's coding assistant), working as I do day to day.

- **My decisions:** the stack (Python and FastAPI, which I know best, with a front end that needs no build step), and the scope.
- **Generated with Claude:** the first version of both services, the front end, the tests and this README, including the split into a backend that holds the key and a separate mock vendor.
- **My review:** I read every file, ran the tests and the app, and checked the behaviour against the brief, including the failure paths (vendor down, wrong key, invalid input).

I take full ownership of the code and am happy to walk through any part of it and extend it in the pairing session.
