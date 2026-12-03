# Commission Quote App

A web page where staff enter loan details and get a commission quote, plus a mock of the vendor's Commission Quote API to build against until the real one exists.

```
Browser  --POST /api/quotes-->  quote_app (our backend)  --POST /quotes + api-key-->  vendor_api (mock vendor)
```

- **`quote_app/`** is our application: a FastAPI backend that also serves the web page (plain HTML, CSS and JavaScript, no build step).
- **`vendor_api/`** is the mock vendor, a separate FastAPI service. The two share only the HTTP contract, as they will in production.

## Run it

You need Python 3.11 or later.

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS / Linux: cp .env.example .env
```

Then, in two terminals:

```bash
uvicorn vendor_api.main:app --factory --port 8001    # the mock vendor
uvicorn quote_app.main:app --factory --port 8000     # our app
```

Open <http://127.0.0.1:8000>, enter a loan and press **Generate Quote**.

To see the failure handling, set `VENDOR_FAILURE_RATE=1` in `.env` and restart the vendor, or stop the vendor altogether.

## Run the tests

```bash
pytest
```

29 tests, a few seconds, no servers needed:

- `tests/test_vendor_api.py`: the mock vendor (api key, contract, pricing, random failures).
- `tests/test_vendor_client.py`: our vendor client against a scripted fake vendor (retries, timeouts, errors).
- `tests/test_quote_app.py`: our API (input checks, error messages), and end-to-end tests with our app talking to the real mock in memory.

## The contract

`POST /quotes` with header `api-key: <key>`

```json
request:  { "loanAmount": 250000, "loanTermInMonths": 36, "riskBand": "MEDIUM" }
response: { "quoteId": "26709c85-...", "commissionRate": 0.015, "totalCommission": 3750.0 }
```

The mock returns `401` for a missing or wrong key (checked before anything else), `422` for a request that breaks the contract, and `503` at random (20% of the time by default).

The real pricing is unknown, so the mock makes it up: 1%, 1.5% and 2% for LOW, MEDIUM and HIGH, plus 0.25% for loans over 60 months.

## Design decisions

**The browser never calls the vendor.** The vendor needs an api key, and anything sent to a browser is public. So the page calls our backend, and the backend adds the key.

**One module owns the vendor.** `quote_app/vendor_client.py` holds the key header, the timeout and the retries, and turns every vendor failure into one of two exceptions:

| At the vendor | Exception | What we do | What the user sees |
|---|---|---|---|
| Timeout (5 s), no connection, or `5xx` | `VendorUnavailable` | Retry, up to 3 attempts | Usually nothing. If all 3 fail: "not responding, please try again" (`503`) |
| `4xx` (wrong key, or a request it rejects), or a reply that breaks the contract | `VendorError` | No retry: it would fail again. Logged as an error | "Could not generate a quote, please contact support" (`502`) |

Retrying a POST is safe only because asking for a quote changes nothing at the vendor. If the real vendor stores or charges for quotes, we should send an idempotency key.

**Input is checked three times:** in the browser for quick feedback, in our backend because the browser cannot be trusted, and at the vendor because it is a separate system. Amount: above 0, at most $100,000,000, at most two decimal places. Term: a whole number of months, 1 to 480. Risk band: LOW, MEDIUM or HIGH.

**Errors have one shape:** `{"error": {"message", "fields"}}`, written for the user. Vendor status codes and the key stay in the server log; a test checks they never reach the browser.

**Money is worked out in `Decimal`** and rounded once, to the cent.

**Both apps are built by a `create_app(...)` function** that tests can hand a fake vendor or fixed settings. That lets the tests script failures exactly, with no real network and no waiting.

**Security:** the key is read from `.env` (git-ignored) and never reaches the browser; the vendor compares keys in constant time (`secrets.compare_digest`) and refuses to start without one; the page writes all text with `textContent`, so nothing is run as HTML.

## Assumptions

- Amounts are in Australian dollars.
- Asking for a quote has no side effects at the vendor.
- Users are staff on an internal network, so the app has no login of its own yet.

## With more time

- Staff sign-in and rate limiting on our API.
- A circuit breaker, so a long vendor outage fails fast instead of retrying every request.
- A request ID carried from the browser to the vendor, and metrics for latency, retries and failures.
- Contract tests against the vendor's sandbox once it exists.
- Browser tests (Playwright) for the loading and error states.
- A Dockerfile per service, and CI running the tests on every push.
- The api key from a secrets manager, with rotation.

## How I used AI

I built this with Claude Code (Anthropic's coding assistant).

- **My decisions:** the stack (Python and FastAPI, which I know best, with a page that needs no build step), the scope, and cutting the first version down to something smaller and easier to follow.
- **Generated with Claude:** the first version of both services, the page, the tests and this README.
- **My review:** I read every file, ran the tests and the app, and checked the failure paths (vendor down, wrong key, invalid input).

I take full ownership of the code and am happy to walk through any part of it.
