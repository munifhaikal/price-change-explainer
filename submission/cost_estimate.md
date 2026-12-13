# Cost estimate

| | |
| --- | --- |
| Model | `gpt-6-luna` (OpenAI), reasoning effort "low" |
| Run date | 2026-12-05 |
| Questions in the run log | 44 records in `logs/ai_runs.jsonl`; **18 successful gpt-6-luna questions** (3 during development, 15 in the evaluation), plus 1 gpt-6-luna answer that was not valid JSON (fixed afterwards), 10 gpt-5.6-luna, 10 gpt-4.1-mini and 5 gpt-6.1-terra calls refused for lack of access |
| Price | US$0.10 per 1M input tokens, US$0.50 per 1M output tokens (cached input US$0.01) |
| Pricing page | https://developers.openai.com/api/docs/pricing, standard tier, short context, read on 2026-12-05 |

## Tokens per question (from the log)

| | Average | Range |
| --- | --- | --- |
| Input tokens | 8,205 | 7,209 to 8,996 |
| Output tokens (includes the model's hidden reasoning) | 3,196 | 2,289 to 4,136 |
| Time | 16.6 s | |

Input is about 8,000 tokens because only the product's changed items are sent: for each one, the suppliers,
the year's price changes and their remarks. Unchanged items, file names, supplier addresses and other products
are not sent.

## Cost

One question = 8,205 × 0.10 / 1,000,000 + 3,196 × 0.50 / 1,000,000 = US$0.00082 + US$0.00160 =
**US$0.0024 (about 0.01 RM)**.

Check against the log: the 18 successful gpt-6-luna questions cost US$0.0435 in total by the same prices, which is
US$0.0024 each. The estimate equals the log average, well within 20%. I did not count the cached-input discount,
so the real bill can only be lower.

## Per month

The volume depends on how often someone asks "why did this product's price change?":

- Questions come in bursts after each price round: suppliers send new prices at the end of the year and sometimes
  mid-year, and distributors and customers then ask why. With 12 finished products, if each is asked about by
  about 4 distributors per month in a busy month, plus procurement's own checks (about 2 per product), that is
  12 × 6 = 72, so about **20 questions a week, 87 a month: US$0.21 a month**.
- A larger catalogue (about 50 products) or a busy price round at 400 questions a month costs **US$0.97 a month**.

The AI cost is negligible next to the staff time saved (README, Time saved). The page loads the files once
(about 17 s for the full data) and each question then takes about 17 s, so one person's computer handles one
question at a time comfortably. The system runs on each user's own PC with their own key, so more users mean
more installations, not more load on a shared server. The service's rate limits are far above this use.

## If the AI fails or is slow

The call has a 45 s timeout and 2 retries. On failure, the page still shows the full comparison and every raw
supplier remark with its file, sheet and row, marked as "AI not used" (`fallback` in `src/ai/explain.py`). A
rejected key reopens the setup pop-up.
