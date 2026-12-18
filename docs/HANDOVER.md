# Assignment 2 handover (deadline in a few hours)

## What exists already
- **Full report draft:** `docs/assignment2/report.md` (~7,300 words). It covers every section of the brief (problem, architecture, deployment, workload, economics, feasibility, lifecycle, risks, conclusion), with references and appendices A–E.
- **All 7 figures** are written in Mermaid inside report.md. They render automatically; you don't have to draw anything.
- **Every number has been checked.** `scripts/a2_audit.py` recomputes 154 figures from our results files, and all 154 match the text.
- **Do NOT commit any of these files to GitHub.** They are deliberately kept out of git.

## What you need to do, in order (~3–4 h)

### 1. Make the PDF (about 45 min). Do this first so we have something to submit.
1. Open the repo folder in VS Code.
2. Install the extension **"Markdown PDF"** (by yzane). It renders Mermaid diagrams.
3. Open `docs/assignment2/report.md` → right-click in the editor → **Markdown PDF: Export (pdf)**.
4. Open the PDF and check that all 7 figures appear as diagrams, not code.
   - If a figure shows as code: paste that ```mermaid block into https://mermaid.live, export it as PNG, and insert the image in its place.
   - Fallback: paste the rendered preview into Word or Google Docs and export to PDF from there.
5. Save this version as `report_v1.pdf`. It is our safety submission.

### 2. Cut to 10–15 pages (about 1.5 h). This is the biggest job.
The draft will be roughly 18–20 pages. Cut in this order:
- **Move detailed tables to the appendices** and leave a one-line summary plus "see Appendix X" in their place:
  - the per-regime tables in §4;
  - the vendor scenario table in §5;
  - the sensitivity tables.
- **Shorten repeated explanations.** The policy names (P0–P3) are explained more than once; keep the first explanation only.
- **Keep untouched:** the Executive Summary, every figure, the key-numbers table, §5 headline results, and §7 lifecycle.
- The appendices do **not** count toward the page limit; keep them after the references.
- **Do not change any number.** If you rephrase a sentence, copy the figures exactly as they are.

### 3. Final checks (about 30 min)
- Cover page: names and student IDs are correct, course SE-315, Track A.
- Figures are numbered 1–7 and each one is mentioned in the text.
- References [1]–[24] are listed and every one is cited somewhere.
- **Do not mix the official results with the experimental ones:**
  - P3 (official) = 26.2% saving, 68.4%, 99.978%, recovery 58–60 min;
  - P3+ v2 = 31.3%, 6–8 min, "exploratory".
- Export the final PDF and submit it.

### 4. Skip if out of time
- Reviewing the cost assumptions (staff $2,500/month, server prices). The draft already labels them as assumptions.
- Prettier figure colours.
- Re-checking AWS prices. They were checked on 29 Nov 2026.

## Key facts to know for the viva
- **Problem:** cloud "spot" servers are 60–90% cheaper but can be taken away with a 2-minute warning.
- **Our solution:** a Kubernetes controller that mixes cheap spot and safe on-demand servers. It keeps enough on-demand capacity to survive losing the spot ones.
- **Results:** 26.2% cheaper than all on-demand. 0 of 3,000 requests dropped during server drains. All 1,000 of 1,000 decisions replayed identically. $0 spent on AWS (everything was simulated).
- **Economics, honestly stated:**
  - The all-in saving for a customer is only 7.3% ($317/month).
  - Owning servers is cheaper in the base case.
  - Our original price (20% of savings, at least $49) only breaks even at 56 customers.
  - The recommended price is $99 + 15% of the savings, about $204 per customer. It breaks even at 32 customers.
  - The provider gains because spot sells idle capacity.
- **Lifecycle (§7):** how we update the controller safely, and how a customer leaves. On failure the controller stops making changes instead of risking a mistake (it "fails static").
