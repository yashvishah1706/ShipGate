# Real data in ShipGate

What is real, where it came from, what was added, and what may be shared.

| Dataset | What it is | Size | Used for | Licence / sharing |
|---|---|---|---|---|
| **FCC 23-95** Report and Order, SIM swap and port-out fraud (Nov 2023) | The FCC's order, split into its 124 numbered paragraphs | 98 pages | "Ask the rules", the legal basis quoted under every decision | US government work, public domain |
| **47 CFR 64.2010 and 52.37** from the eCFR, in two versions: 2025-06-01 and 2026-11-18 | The rules the order wrote, by paragraph | 52 paragraphs | Same; and a real version change: in 2025 the notification, lock and recordkeeping paragraphs read "[Reserved]", in 2026 they are in force, with compliance by **Dec 17 / Dec 18, 2026** | Public domain |
| **NIST SP 800-63B-4** (2025) and **SP 800-63B** (2017) | Federal identity-checking guidance, current and superseded | 129 + 80 pages | Same, and the second real current/superseded pair | Public domain |
| **FCC Consumer Complaints** (opendata.fcc.gov, 3xyp-aqkj) | Phone complaints under Number Portability, Privacy, Slamming, Cramming | 173,590 rows, 2014 to Dec 10 2026 | Trend and state map: is the problem growing? | Public open data. No complaint text in the dataset |
| **UCI Online Retail II** | Every order from a UK online retailer, Dec 2009 to Dec 2011 | 1,067,371 lines, 40,077 orders, 5,878 customers | Real order traffic streamed through Kafka, Redis and the agent | CC BY 4.0 (Chen, 2019) |
| **IEEE-CIS Fraud Detection** (Kaggle, Vesta) | Card-not-present transactions with fraud labels | 590,540 transactions, 20,663 fraud | Payment-risk model, out-of-time test; real linked groups for the 3D view | Kaggle competition rules: **not redistributed**. Files derived from it are git-ignored and are not in the public deploy |

## What was added, and why

- **Customer accounts, SIM changes, call transcripts and employees are still test data.** No carrier
  publishes account histories (they are protected customer information under 47 U.S.C. 222), so a
  real SIM-swap account dataset does not exist in public.
- **Addresses for the retail orders.** The store's data has none: each named customer ships to one home
  address, a guest order to its own. The address counts as newly added at the customer's first order.
- **Attacks in the retail stream.** 800 attack chains from ShipGate's chain library were placed onto
  real customers at random points of the real timeline. The real orders are assumed honest; the
  source has no fraud labels.
- **The numeric thresholds are ShipGate's own.** The FCC sets baselines, not numbers (FCC 23-95 ¶20-¶22).

## CFPB

The CFPB complaint file was downloaded (19.8 million complaints), but its current bulk export has no
narrative text column, and its categories do not identify SIM swaps. It is not used.

## Rebuilding

```bash
python -m shipgate.real.regdocs          # regulations -> data/real/reg_chunks.jsonl
python -m shipgate.real.complaints       # FCC complaints -> data/real/fcc_complaints_summary.json
python experiments/run_real_orders.py    # needs Kafka + Redis
python -m shipgate.real.payrisk          # needs the IEEE-CIS files you download from Kaggle
python benchmarks/run_reg_retrieval.py
```
The raw files are expected under `/home/claude/realdata/raw` and `/home/claude/realdata/ieee`;
change the paths at the top of each module to wherever you keep them.
