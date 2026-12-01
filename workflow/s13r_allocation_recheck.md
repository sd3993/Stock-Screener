# S13R: allocation recheck checklist (deep tier, run per `/workflow/recheck.md`)

Work file: `<run>/allocation/main.json` (recheck 1) or `recheck<N-1>.json`; your output: `recheck<N>.json`. Read `/workflow/s13_allocation.md` first.

1. **Holdings:** quantities and average costs against `<run>/holdings.csv`, which S13 wrote (from Kite, else the saved copy).
2. **Inputs:** each company's CAGR, bear multiple, buy-below price, red reasons, evidence quality and bent rules against the List, Watchlist and Data tabs; status, visible-until date, stage and marker states against `runs/companies/<SYM>/thesis.json` and `<run>/marker_check.csv`.
3. **Rules:** run `python -I scripts/sheet_write.py allocation --check --file <your output file>` once your file is written; it checks the arithmetic (weights, values, trim lines, the 2-stocks-per-sector limit and the sector line, the bent-rule, emerging and government caps, the stated caps, holdings decided, trims above their line, Full exits with their urgency): fix every BREACH. Judge what the script can't: each NOTE's logged reason, each row's government flag, sizes below target, swap candidates (the position size and count rule, the bent-rule tier and the allocation and rebalancing rule), and exits and trims (the exit rules: none rests on a weak quarter, a price move or a high valuation alone).
4. **Contrary evidence** for each Hold, Add and Buy: red reasons on the List tab or broken markers that the decision didn't weigh; for each Trim or Exit, evidence that the thesis is intact (the miss temporary or marginal).
5. **Math:** buy-below prices (target weights, values and trim lines are the check's).
