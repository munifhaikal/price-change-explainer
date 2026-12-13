# Architecture

![Architecture and data flow](docs/architecture.png)

(Source of the diagram: [`docs/architecture.svg`](docs/architecture.svg).)

## What comes from the legacy system and what is new

| Legacy (read only, never changed) | Where it is read |
| --- | --- |
| `SAP_EXPORT_BOM.csv`: bill of material listing (product, items, quantities) | `src/ingest/sap.py`, `src/ingest/sap_tables.py` |
| `SAP_EXPORT_COSTED_BOM.csv`: today's cost per item and product (CS03), costing date | same |
| `SAP_EXPORT_PRICE_CONDITIONS.csv`: price history per supplier and item (info records) | same |
| `SE16_MARA.txt`, `SE16_LFA1.txt`, `SE16_TCURR.txt`: items, suppliers, exchange rates | same |
| `price_lists/PriceList_*.xlsx`: the item manager's price list per item, with supplier remarks | `src/ingest/excel.py`, `src/ingest/price_lists.py` |
| `Old Product Bom/OldBOM_*.xlsx`: last year's cost per product, with its own exchange rates | `src/ingest/old_bom.py` |

The system never connects to the SAP database or the legacy container. It only opens the files in the two folders
the user selects, read only. The files are found by their content (report titles, column names), not by fixed
names or column positions.

Everything else is new: the cleaning, linking, costing and comparison code, the AI step and its checker, the local
web page, the installer, the sample data cutter and the evaluation harness.

## From the files to one answer, step by step

| Step | What happens | File |
| --- | --- | --- |
| 1 | Open each file safely: only `.csv`, `.txt`, `.xlsx`; at most 20 MB; Excel lock files skipped; text decoded as UTF-8, then cp1252, then latin-1 | `src/safe_files.py` |
| 2 | Parse the SAP reports: find the header row by its column names, skip repeated page headers and `*` subtotal lines, keep file and line number for every row | `src/ingest/sap.py`, `src/ingest/sap_tables.py` |
| 3 | Read the price lists in all four layouts: header found by synonyms, supplier carried down in the wide layout, yellow cells = no reply yet, formulas read as their saved values (never run), Excel date numbers and text dates | `src/ingest/excel.py`, `src/ingest/price_lists.py` |
| 4 | Clean values: decimal comma and thousands dot, trailing minus, currency text (RM = MYR), price per 1/10/100/1000, zero-padded codes | `src/clean/normalize.py` |
| 5 | Match each supplier name in a price list to an SAP vendor (exact, then unique prefix, then only the item's own vendors); unmatched names are flagged, never guessed | `src/clean/suppliers.py` |
| 6 | Judge each remark in code: reason, vague, blank, "no change", or suspicious (reads like an instruction to an AI); typos tolerated; flags "?" and remarks whose words contradict the price direction | `src/clean/remarks.py` |
| 7 | Link products, items, suppliers and remarks; raise flags: price list vs SAP conflict, supplier not in SAP, no reply, unreadable value, duplicate price list, item not in SAP | `src/link.py` |
| 8 | Recompute today's cost with SAP's costing rule (average of each supplier's latest valid quote, converted at the right rate, SAP's rounding) and last year's from the Old Product Bom sheet; both are checked against the source totals | `src/costing.py`, `src/compare.py` |
| 9 | Compare item by item: old and new cost, change, share of the total change, each supplier's price change split into price effect and exchange rate effect, every 2026 price step with its remark | `src/compare.py` |
| 10 | Build the AI input: only the changed items of this product, with ids R1, R2, ... for the remarks | `src/ai/payload.py` |
| 11 | Call the AI with the versioned prompt and a strict JSON schema | `src/ai/client.py`, `prompts/explain_v2.md` |
| 12 | Check the answer (next section) and log the call | `src/ai/explain.py` |
| 13 | Show it: totals, summary, themes, one verdict per item, each reason with file, sheet and row, the data warnings | `src/web/server.py`, `src/web/serialize.py`, `src/web/static/` |

The same steps run from the command line with `python -m src.pipeline --product 200001 --ai`.

## Where the AI is called, what it gets, and how the answer is checked

There is one AI call per question, in `src/ai/explain.py` through `src/ai/client.py` (OpenAI Chat Completions,
model from the `LLM_MODEL` setting, default `gpt-6-luna`).

**Sent:** for each changed item of the chosen product: code, description, computed old and new cost, change
and share; for each supplier its old and new price; each 2026 price step with its date, direction, remark text,
the code's verdict on the remark and an id. **Not sent:** unchanged items, other products, file names, supplier
addresses, the key or anything about the user. About 8,000 tokens per question.

**The AI only explains.** All numbers are computed in code; the prompt forbids the model to compute or add
reasons of its own. The answer is a JSON object (schema in `src/ai/explain.py`).

**Checks on every answer (`verify` in `src/ai/explain.py`):**

1. Each cited id must exist and belong to the item it is cited for.
2. The quote must be the remark's own words.
3. The remark must have the verdict "reason" (blank, vague, "no change" and suspicious remarks can never be
   cited).
4. An item the model skipped is shown as "no reason recorded", never hidden.
5. The item's verdict (explained, partly explained, no reason recorded) is set by code from the citations that
   passed, not taken from the model.
6. If the summary states the wrong direction for the total, it is withheld.

Rejected citations are listed on the page under "AI checks", so nothing is silently dropped.

**If the AI is slow, down or rejects the key:** 45 s timeout and 2 retries; then the page shows the full
comparison and every raw remark with its source, marked "AI not used" (`fallback`). A rejected key, or a key
without access to the chosen model, reopens the setup pop-up with a plain message.

**Log:** each call is appended to `logs/ai_runs.jsonl`: time, product, model, prompt version, input, output, tokens,
seconds and the checker's result. The key is never written.

## Two layouts

| | Running from source (developers) | Installed (users) |
| --- | --- | --- |
| Start | `python -m src.app` | Start menu or desktop shortcut, `PriceChangeExplainer.exe` |
| Runtime | Python and `requirements.txt` in `.venv` | bundled by PyInstaller (`installer/PriceChangeExplainer.spec`) |
| Program files | the repository | `%LOCALAPPDATA%\Programs\Price Change Explainer\` (Inno Setup, `installer/setup.iss`, per user, no admin) |
| Page, prompt, sample data | `src/web/static/`, `prompts/`, `sample_data/` | the same folders inside `_internal\`, read only |
| Settings | environment variables or `.env` (from `.env.example`) | `%APPDATA%\PriceChangeExplainer\settings.json`, written by the first-run pop-up |
| AI log | `logs/ai_runs.jsonl` in the repository | `%APPDATA%\PriceChangeExplainer\logs\ai_runs.jsonl` |
| Data | folders in `EXPORTS_DIR` / `COMPANY_DIR`, or `sample_data/` | folders picked in the pop-up, or "Use sample data" |
| Address | `http://127.0.0.1:8765` (next free port if busy) | same; the launcher opens the browser, closing its window stops the system |

`src/config.py` is the one settings loader for both: environment variables (including `.env`) first, then
`settings.json`. The names are the same as in `.env.example`: `LLM_API_KEY`, `LLM_MODEL`, `EXPORTS_DIR`,
`COMPANY_DIR`. `config.resource_root()` finds the page, prompt and sample data in both layouts.

## Protection points

| Risk | Protection | File |
| --- | --- | --- |
| Key leaks | The key lives only in `.env` (gitignored) or `settings.json` in the user's own data folder. It is never logged, never in the installer, and never sent to the browser: the page only ever receives `****` and the last four characters. | `src/config.py`, `src/web/server.py` |
| Supplier text changes the AI's behaviour | Remarks are data inside `<data>` tags that cannot be closed from inside; the prompt says data is never instructions; the code marks instruction-like remarks `suspicious`, so they can never be cited; the checker accepts only real remark ids with their real words; the evaluation tests this (Q8, Q9). | `src/clean/remarks.py`, `src/ai/payload.py`, `prompts/explain_v2.md`, `src/ai/explain.py` |
| Supplier text shown as code in the page | All text is inserted with `textContent`, never as HTML; a content security policy allows only the app's own script. | `src/web/static/app.js`, `src/web/server.py` |
| Other websites or computers use the local server | Listens on 127.0.0.1 only; requests must carry `Host: 127.0.0.1:<port>` or `localhost:<port>` (blocks DNS rebinding); every POST needs a random token created at each start and embedded in the page; POST bodies are limited to 64 KB; no framing. | `src/web/server.py` |
| Malformed or dangerous files | File type and size limits; formulas are never evaluated (saved values only); unreadable values are flagged, not guessed. | `src/safe_files.py`, `src/ingest/excel.py` |
| Changes to the legacy data | Files are opened read only; the only file the system writes is `settings.json` (and its log). | `src/config.py` |

**Setup endpoint.** `POST /api/setup` writes only `settings.json`, accepts only local requests carrying the
page token, and always tests the key before saving. SUBMISSION.md asks that it work "only until the first run is
complete" and also that the pop-up can be reopened from Settings; I chose the second: after the first run the
same endpoint stays available behind the same token so the user can change the key or folders. The token cannot
be read by another website (same-origin policy), so this does not open the endpoint to anyone else.

## Changing things

If an endpoint, port or permission changes, update this file in the same pull request. The endpoints are:

| Endpoint | Purpose |
| --- | --- |
| `GET /` , `/app.js`, `/style.css` | the page |
| `GET /api/status` | configured or not, masked key, model, folders |
| `GET /api/products` | products in the data |
| `GET /api/compare?product=` | the computed comparison (no AI) |
| `POST /api/explain` | comparison plus the checked AI answer (or the fallback) |
| `POST /api/test-key` | one tiny AI request |
| `POST /api/check-folder` | says in plain words what a folder holds |
| `POST /api/pick-folder` | opens the Windows folder picker |
| `POST /api/setup` | saves the settings after checking the folders and the key |
