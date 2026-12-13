# Developing

For people who want to run the code, test it or continue the work. Users install the program instead
(see [README.md](README.md)).

## Requirements
- Windows 10 or 11 (64-bit). The installer can only be built on Windows.
- Python 3.14 (python.org). Nothing else for running from source.
- For the installer only: Inno Setup 6 (`winget install --id JRSoftware.InnoSetup -e`).

## Get the code
```powershell
git clone https://github.com/munifhaikal/price-change-explainer.git
```

```powershell
cd price-change-explainer
```

To suggest a change to someone else's copy: fork it on GitHub, clone your fork, work on a branch and open a pull
request.

## Run it from source (PowerShell)
1. Copy the settings template and put your own OpenAI key in it. Never share or commit `.env`.

   ```powershell
   Copy-Item .env.example .env
   ```

   ```powershell
   notepad .env
   ```

   Set `LLM_API_KEY`. Leave `LLM_MODEL=gpt-6-luna` unless your key cannot use it.

2. Create a virtual environment and install the packages.

   ```powershell
   python -m venv .venv
   ```

   ```powershell
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. Point it at the data. In `.env`, set `EXPORTS_DIR` to the folder with the six SAP export files and
   `COMPANY_DIR` to the folder that holds `price_lists\` and `Old Product Bom\`. To use the small sample in the
   repository instead, use the full paths of `sample_data\exports` and `sample_data\company_files`, or leave them
   empty and tick **Use sample data** in the pop-up.

4. Start the web page and open `http://127.0.0.1:8765/` (the window prints the address; it opens the browser
   itself unless you add `--no-browser`).

   ```powershell
   .venv\Scripts\python -m src.app
   ```

   The same steps without the page:

   ```powershell
   .venv\Scripts\python -m src.pipeline --list
   ```

   ```powershell
   .venv\Scripts\python -m src.pipeline --product 200001 --ai
   ```

   Without `--ai` it prints the comparison and the raw remarks only, with no AI call.

## Tests
```powershell
.venv\Scripts\python -m pytest -q
```

The tests never call the AI service: they use a stand-in model (`StubClient` in `src/ai/client.py`), so they cost
nothing and need no key. `tests/test_against_source.py` checks every product's totals against SAP CS03 and the Old
Product Bom sheets and runs whenever `EXPORTS_DIR` and `COMPANY_DIR` are set (full data or the sample); the other
tests run anywhere, including on GitHub.

## Evaluation (calls the AI, costs about US$0.07 for three models)
```powershell
.venv\Scripts\python -m tools.evaluate --truth
```

```powershell
.venv\Scripts\python -m tools.evaluate --models gpt-6-luna gpt-5.6-luna gpt-4.1-mini
```

The first prints the hand-labelled answer key; the second runs the nine questions in
`submission/eval/questions.json`, writes `submission/eval/results.json` and logs every call to `logs/ai_runs.jsonl`
with the tag `evaluation`. A new remark text without a hand label in `submission/eval/remark_labels.csv` stops the
run until you label it.

## Sample data
`sample_data/` is cut from the full course data by a script, never by hand:

```powershell
.venv\Scripts\python sample_data\make_sample.py --exports <full exports folder> --company <full company folder>
```

It keeps 200001, 200004 and 200006 (at most 3 products) with only their items, suppliers, price lists and Old
Product Bom sheets, and refuses the evaluation products 200010 to 200012.

## Build the installer
```powershell
powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Version 1.0.0
```

1. PyInstaller (`installer/PriceChangeExplainer.spec`) bundles Python, the code, the page, the prompts and the
   sample data into `dist\PriceChangeExplainer\`. Never the real data, `.env` or tests.
2. Inno Setup (`installer/setup.iss`) wraps it into `dist\PriceChangeExplainer-Setup-1.0.0.exe`: per-user install,
   Start menu and desktop shortcuts, and an uninstaller that asks "Also remove my data?".

Before publishing, check that the build holds no key (this must print nothing):

```powershell
Get-ChildItem dist\PriceChangeExplainer -Recurse -File | Select-String -Pattern 'sk-[A-Za-z0-9_-]{20,}' -List
```

Test the installer on a clean Windows machine with no Python: install, open, pass the pop-up with **Use sample
data**, and ask about 200001.

**Release:** pushing a tag such as `v1.0.0` runs `.github/workflows/release.yml`, which runs the tests, builds the
installer on a Windows runner and attaches it to the GitHub Release. Version 1.0.0 was released this way;
`installer\build.ps1` builds the same file locally.

## Working rules
- Work on a branch and merge through a pull request that says what changed and how you checked it.
- Commit small. Never commit `.env`, a key, the installer, `build/`, `dist/` or the company's files (`exports/` and
  `company_files/` are ignored; only `sample_data/` is committed).
- The legacy system is never connected to or changed. Only exported files are read.
- Cleaning is code: never edit a source file by hand. Do not hard-code product codes, file names or column
  positions; find them by content.
- Numbers are computed in code. The AI only explains, from the remarks, and its answer is checked.
- Before you push, both of these must print nothing:

  ```powershell
  git ls-files | Select-String -Pattern '(^|/)\.env$'
  ```

  ```powershell
  git grep -n -I -E "sk-[A-Za-z0-9_-]{20,}"
  ```

## Where things live
| To change... | Edit |
| --- | --- |
| The AI instructions | `prompts/explain_vN.md` (add a new version; set `PROMPT_VERSION` in `src/ai/explain.py`) |
| What is sent to the AI | `src/ai/payload.py` |
| How the AI answer is checked, the item verdicts, the fallback | `src/ai/explain.py` |
| The AI provider, timeout, retries | `src/ai/client.py` |
| The default model | `DEFAULT_MODEL` in `src/config.py` (users: Settings, Advanced; developers: `LLM_MODEL`) |
| Which remarks count as reason, vague, blank, suspicious | `src/clean/remarks.py` |
| Number, date, currency and code cleaning | `src/clean/normalize.py` |
| Matching supplier names to SAP vendors | `src/clean/suppliers.py` |
| Reading the SAP reports | `src/ingest/sap.py`, `src/ingest/sap_tables.py` |
| Reading the price lists (column names, layouts, yellow cells) | `src/ingest/price_lists.py`, `src/ingest/excel.py` |
| Reading the Old Product Bom sheets | `src/ingest/old_bom.py` |
| The costing rule (SAP CS03) | `src/costing.py` |
| The comparison and the data flags | `src/compare.py`, `src/link.py` |
| The page | `src/web/static/index.html`, `app.js`, `style.css` |
| The local server, its endpoints and protections | `src/web/server.py` |
| Settings names and where they are stored | `src/config.py`, `.env.example` |
| File types and size limits | `src/safe_files.py` |
| The installer | `installer/` |
| The sample data | `sample_data/make_sample.py` |
| The evaluation | `tools/evaluate.py`, `submission/eval/` |
