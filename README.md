# Price Change Explainer

A Windows tool for procurement that explains why a product's material cost changed since last year: which items
went up or down, how much each one contributes, and what reason each supplier gave, with every reason traced back
to the file, sheet and row it came from.

- Author: Munif Haikal

## Quick start (Windows, one step)

1. Download **`PriceChangeExplainer-Setup-<version>.exe`** from the [latest release](https://github.com/munifhaikal/price-change-explainer/releases/latest) and run it. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**.
2. Open **Price Change Explainer** from the Start menu. Paste your own OpenAI API key, press **Test key**, tick **Use sample data**, and press **Save and start**.
3. Choose a product and press **Explain the change**.

Nothing else is needed: no Python, Docker or administrator rights. More detail: [Install and use](#install-and-use-user-copy).

## Which scenario fits you?
This is **Scenario 1**: the company does not change how it works. Suppliers keep emailing prices and the item
manager keeps the Excel price lists, and this tool finds the reasons behind a price change.
If your company is **ready to adopt a new supplier price submission system**, go to
[Price change explainer extended](https://github.com/munifhaikal/price-change-explainer-extended) (Scenario 2).

## Problem
When a product costs more than last year, distributors and customers ask why. Procurement answers today by hand:
download the new BOM from SAP, compare it with last year's cost in the `Old Product Bom` sheets, find the items
whose price changed, then open the item manager's Excel price list for each of those items and read this year's
supplier remarks. For a product of 15 to 20 items that is over an hour of work for one question, the answer is
hard to check, and it is easy to miss a supplier or quote a reason that was never written down.

"Fast" means: pick the product, and within a minute see the items that changed, their share of the change, and
the suppliers' own words for each, with sources, so the answer can be passed on or checked.

The legacy system cannot be changed: SAP is display-only, and the tool uses only its exported files.

## What it does

**Built and working**
- Reads the SAP exports (BOM, costed BOM, price conditions, SE16 tables) and the company's Excel files (price lists
  in four layouts, Old Product Bom sheets) as they are, with all their quirks. Cleaning is code; no file is edited
  by hand.
- Recomputes today's cost with SAP's own costing rule and last year's from the Old Product Bom sheets. Both match
  the source totals exactly for all 12 products.
- Compares item by item, links every changed item to its suppliers and their 2026 remarks, and splits each
  supplier's change into price and exchange rate.
- Flags messy data instead of hiding it: price list vs SAP conflicts, suppliers not in SAP, no reply yet, vague
  or blank remarks, remarks marked "?", remarks that contradict the price direction.
- An AI explanation (OpenAI, `gpt-6-luna` by default) grouped by theme. Every reason quotes the supplier's words
  and is checked by code against the data before it is shown. Blank and vague remarks give "no reason recorded".
- Shows the 2027 quotes as the likely next change.
- Local web page, first-run pop-up, Windows installer (built by GitHub Actions for each version tag), sample
  data, evaluation harness, run log.

**Designed only**
- The process changes in the improvement plan below.

## Install and use (user copy)
1. **Download** `PriceChangeExplainer-Setup-<version>.exe` from the [Releases page](https://github.com/munifhaikal/price-change-explainer/releases).
2. **Run it.** The installer is not code-signed, so Windows may show "Windows protected your PC": click
   **More info**, then **Run anyway**. Click Next and Finish. No administrator rights, Python or anything else is
   needed.
3. **Open the system** from the Start menu or the desktop icon. A small window opens (keep it open; closing it
   stops the system) and your browser shows the page.
4. **First time only:** paste your OpenAI API key and press **Test key**. Then choose the folder with the SAP export
   files and the folder with the company's Excel files (**Browse...**), or tick **Use sample data**. Press
   **Save and start**.

   ![First-run pop-up](docs/setup-popup.png)

5. **Use it:** choose a product and press **Explain the change**. Click an item to see each supplier, its price
   steps and remarks, and the source of each.

**Try the sample first:** it holds 200001 RICE COOKER 1.8L, 200004 AIR FRYER 4L and 200006 STANDING FAN 16IN.
Ask about **200001** first: it shows explained, partly explained and unexplained items and a price list that
disagrees with SAP.

**Your key, your cost:** the key is your own and OpenAI charges your account, about **US$0.0024 per question**
(see [cost estimate](submission/cost_estimate.md)). It is stored only on your computer, in
`%APPDATA%\PriceChangeExplainer\settings.json`; the page never shows it in full.

**Where your data lives:** the tool only reads the two folders you choose and never changes them. It writes only
its settings and a log of AI calls in `%APPDATA%\PriceChangeExplainer\`. To change the key or the folders, press
**Settings**.

**Uninstall:** Windows Settings, Apps, "Price Change Explainer", Uninstall. It asks "Also remove my data?"
(default No, so a reinstall keeps your settings).

### Troubleshooting
| Problem | What to do |
| --- | --- |
| The page does not open | Look at the small window: it prints the address (for example `http://127.0.0.1:8765/`). Paste it into your browser. If the window closed, start the system again. |
| Port in use | Nothing to do: the system takes the next free port (8766, 8767, ...) and opens the browser there. |
| Key rejected | Press Settings and paste the key again; check it at platform.openai.com (revoked keys or no credit are rejected). If the message says your key has no access to the model, choose another model under Advanced. |
| Folder not accepted | The pop-up says what it found. The SAP folder needs the six export files (`SAP_EXPORT_*.csv`, `SE16_*.txt`); the company folder needs the `.xlsx` price lists and Old Product Bom sheets (subfolders are fine). |
| The AI is slow or down | After 45 s the page shows the comparison and the raw supplier remarks with their sources, marked "AI not used". |

## Demo video

https://github.com/user-attachments/assets/013874d7-cf41-4c3e-8931-f6a5476c6f4d

## Architecture
![Architecture](docs/architecture.png)

Details, both layouts (from source and installed), and the protection points: [ARCHITECTURE.md](ARCHITECTURE.md).

## Run from source (developers)
Full steps are in [DEVELOPING.md](DEVELOPING.md). In short:

1. Prerequisites: Windows, Python 3.14.
2. Install: `python -m venv .venv`, then `.venv\Scripts\python -m pip install -r requirements.txt`.
3. Settings: copy `.env.example` to `.env` and fill in your own key.
4. Data: point `EXPORTS_DIR` at the folder with the six SAP export files and `COMPANY_DIR` at the folder with
   `price_lists/` and `Old Product Bom/`, or use `sample_data/exports` and `sample_data/company_files`.
5. Start: `.venv\Scripts\python -m src.app`, then open `http://127.0.0.1:8765/`.

## Example
Question: why did **200001 RICE COOKER 1.8L** go up? (gpt-6-luna, 2026-12-05)

The computed part: material cost 58.0214 MYR (31.12.2025) → 61.6005 MYR (01.12.2026), **+3.5791 MYR (+6.2%)**,
matching SAP CS03 and the Old Product Bom sheet.

The AI part, by theme (each id is a checked remark):
- **Labour and wages**: R51, R53, R14, ... e.g. "labour cost", "Worker wages up"
- **Raw materials**: R57, R58, R59, ... e.g. "stainless steel nickel price higher", "Aluminium price increase"
- **Duty and tariff**: R55, R56, R17, ... e.g. "tariff - US trade tension", "DUTY UP, SHARED 50/50"
- **Discounts** (on decreases): R43, R88, ... e.g. "Competitive pricing", "Volume discount"

Per item, for example:

| Item | Verdict | Reasons and sources |
| --- | --- | --- |
| 100018 AIR FRYER BASKET | explained | R51 "labour cost" (Bintang Supplies), R55 "tariff - US trade tension" (Dongguan Hengtai), R56 "DUTY UP, SHARED 50/50" (Texas Polymer), ... each from `PriceList_100018_AIR_FRYER_BASKET.xlsx`, sheet `prices`, rows 18 to 27. Warning: the price list says USD 2.64 for Dongguan Hengtai, SAP says USD 2.46 |
| 100009 INNER POT STAINLESS 304 | partly explained | R14 "Worker wages up" (Harmoni, sheet `PRICE LIST`, row 17), R18 "New import tariff / duty" (Ningbo Sunrise, row 21), ...; Kilat Manufacturing's change has a blank remark, and "supplier said cost up" is vague, so neither counts as a reason |

## Time saved
One "why did this product's price change?" question for **200010 INDUCTION COOKER 2000W** (15 items, 14 changed,
38 supplier price rows, 14 price lists to open).

| Step | Before (minutes) | After (minutes) |
| --- | --- | --- |
| 1. Download the new BOM / cost from SAP | 5 | 5 (the same SAP export, saved to the export folder; can be shared by many questions) |
| 2. Compare with last year's Old Product Bom sheet | 15 | 0.3 (tool loads the files: 17 s measured) |
| 3. Find the items that changed, up or down, and their share | 10 | 0 (computed, 0.2 s measured) |
| 4. Open each changed item's price list and read the 2026 remarks (14 × 3 min) | 42 | 0.3 (AI answer: 17 s measured average) |
| 5. Write the answer with sources | 10 | 5 (read and check the answer on the page) |
| **Total** | **82** | **10.6** |

**Time saved: about 71 minutes per question (87%).** Assumptions: one product of 15 items with 14 changed; the
person knows where the files are; about 3 minutes per price list to find the supplier rows for 2026 and copy the
remark. "After" machine times were measured on my PC (load 16.7 s for the full data, compare 0.2 s, AI 16.6 s
average over 18 questions in `logs/`); the 5 minutes to read and check the answer is my estimate. The "before"
minutes are my estimate of the manual steps described in the brief.

## Cost estimate
`gpt-6-luna`, about 8,200 tokens in and 3,200 out per question (from 18 logged questions), at US$0.10 / US$0.50 per
million tokens (developers.openai.com/api/docs/pricing, read 2026-12-05): **US$0.0024 per question**, about
**US$0.21 a month** at 20 questions a week. Details: [submission/cost_estimate.md](submission/cost_estimate.md).

## Evaluation
Nine questions on three products kept unseen while building (200010, 200011, 200012), including blank and vague
remarks, several suppliers, a price conflict and a planted prompt injection, scored against an answer key I
labelled by hand. Three models compared:

| | gpt-6-luna (chosen) | gpt-5.6-luna | gpt-4.1-mini |
| --- | --- | --- | --- |
| Correct reasons found | 106 / 106 | 106 / 106 | 104 / 106 |
| Made up (model's answer → shown after checks) | 0 → 0 | 0 → 0 | 3 → 0 |
| Seconds per question | 17.0 | 19.3 | 26.1 |
| Cost per question | US$0.0024 | US$0.0050 | US$0.0067 |

Every error is explained in [submission/evaluation.md](submission/evaluation.md). The evaluation led to three
fixes: item verdicts are now set by code, instruction-like remarks can never count as reasons, and a key without
access to a model gets a clear message.

## Security
- **Key:** only in `.env` (gitignored) or `settings.json` in the user's own data folder; never in the code, the
  repository, the installer, the log or the browser (the page sees `****` plus the last four characters).
- **Prompt injection:** supplier remarks are data; remarks that read like instructions are labelled `suspicious`
  by code and can never be a reason; every cited reason is checked against the file; tested in the evaluation.
- **Files:** only `.csv`, `.txt`, `.xlsx`, at most 20 MB, formulas never run, the legacy folders are only read.
- **Local server:** 127.0.0.1 only, Host header check, a per-start token on every request that changes something,
  64 KB request limit, content security policy, supplier text always shown as text.
- **Data sent to the AI:** only the changed items of the chosen product; no file names or supplier addresses.

## Assumptions, risks and limits
- The answer is only as good as the remarks the item manager wrote. The tool reports what was written; it cannot
  know the real reason behind a blank or vague remark.
- Today's cost follows the costing rule reproduced from SAP's export (average of the suppliers' latest valid quotes
  on the costing date, SAP's exchange rate and rounding). If the company changes that rule, `src/costing.py`
  must change too; the CS03 check on the page will show a mismatch.
- Supplier names are matched to SAP vendors by name; a supplier missing from SAP is flagged, not guessed.
- The AI can still word a theme or comment badly. Its reasons are checked, but its free text is not.

**When not to trust the answer**
- The page shows a **price conflict** or a **cost mismatch** for an item: the price list and SAP disagree, so the
  remarks may not cover the whole change. Check with the item manager.
- An item is **partly explained** or **no reason recorded**: the rest of the change has no written reason.
- A remark is marked **"?"** or **contradicts** the price direction.
- The **checks line** under the totals does not say "match" for SAP CS03 and the Old Product Bom.
- The answer says **AI not used**: you are reading raw remarks, not a summary.

## Improvement plan
**Weaknesses of this prototype.** It depends on remarks typed freely into Excel; about a third of the 2026 price
steps on the unseen products have a blank, dash or vague remark, so the honest answer is often "no reason
recorded". The price lists and SAP disagree on some prices, and nothing stops that from happening. The tool runs on
one PC per user, with no shared history of questions and answers.

**How the company could capture reasons properly (without a new system).**
1. *First (1 to 2 weeks, almost no cost):* a short list of reason codes (raw material, labour, duty/tariff,
   freight, exchange rate, discount, other) as a drop-down column in each price list, next to the free-text
   remark; "other" requires text. The tool already groups by these themes, so it would read the code directly.
2. *Second (a few days):* a monthly check run by this tool that lists every 2026 price step with a blank or vague
   remark and every price list vs SAP conflict, sent to the item manager to fix while the email from the supplier
   is still at hand.
3. *Third:* ask suppliers to state the reason in their price email (a template line); the item manager copies it.
4. *Later:* if the company is ready to change how prices come in, move to a supplier submission page where the
   reason is required (Scenario 2).

**Who has to change:** mainly the item manager (one extra drop-down per price change, and the monthly fix list);
suppliers only for step 3; procurement only learns where to find the answers. **Risks:** the item manager sees it as
extra work (keep it to one column and show the time it saves procurement); reason codes chosen carelessly (keep
"other" with text, review the monthly list); the price lists drifting from SAP (the monthly check makes this
visible). **Cost:** staff time only for steps 1 to 3; the AI cost stays near US$1 a month.

## AI assistance
I used AI tools to assist my work on this project. I used Claude to help with planning, tracking progress and writing documentation. I used Antigravity as a coding assistant during development. I then used Claude again to help review the full flow and suggest fixes and improvements.

## License
MIT. See [LICENSE](LICENSE).
