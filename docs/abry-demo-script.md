# Abry demo walkthrough

Open http://localhost:3200. Use Reader for the first walkthrough and switch to
Analyst only for reviews and uploads. The dataset is synthetic and contains no
revenue. The last close is November 2026; amounts are USD.

## Suggested questions

1. **What was the operating expense mix in the last 12 months?** December
   2025–November 2026 actual expenses were $611.45M, including $510.80M
   compensation (83.54%), $97.81M other OpEx, and $2.84M non-recurring. Details
   including Paycor cover 92.92% of expense.
2. **What did the November 2026 Other OpEx heat map flag?** 93 flags:
   27 reclassification, 13 real change, 12 timing, 41 needs review.
3. **What was the November mapping workflow match rate, and what needs review?**
   6,569 items: 98.6% matched an approved rule or a ≥90%-confidence proposal;
   94 need review.
4. **How many agencies were flagged in the November compensation workbook?**
   68 of 250 agencies, with 3,649 paid employee IDs across the group.
5. **How does the employee ID crosswalk change the Q3 compensation bridge for
   Kendrick?** Raw portfolio IDs show +$28.00M hires and −$28.12M terminations.
   The full-link supplied reference, not the live bridge, shows +$13.84M and
   −$13.13M. The live bridge starts at +$15.75M and −$15.75M using the supplied
   partial crosswalk. Upload Kendrick's 47 links to reduce its own apparent
   hires from $1.58M to $0.18M and terminations from −$1.51M to −$0.11M.
6. **Why did Adobe move from Supplies to Other Software at Bellamy?** October
   bills of $1,168.43 posted to 6600 and map to 6100 under VR-001. November
   bills of $1,507.32 already posted to 6100. Reclassifying a bill does not
   change its amount; the month-to-month spend is not identical.

## Live moments

- In **Data quality**, find **AG055 RETRO** and click **Suggest mapping with AI**.
  Review the suggested account, confidence, rationale and source. Switch to
  Analyst to approve. This changes the rule version and closes one review.
  In **Lineage**, select `gold.fact_expense_mapped_monthly.rule_id` and
  `mapping_version`; then restore the baseline mapping.
- Ask **How would McAllister's SAL2 producer draws look under current rules?**
  The restatement moves $453,475.00 (January 2024–June 2025) from 5100 Salaries
  & Wages to 5105 Producer Draws. DRAW is the subsequent earnings code.
- In **Data quality**, open the November heat-map review, add a reason, and mark
  the flag resolved. Reopen it; the review history stays and its variance is
  unchanged.
- Upload [Kendrick employee crosswalk](../data/abry/samples/kendrick_employee_crosswalk.csv)
  in **Data quality** and compare live versus raw identifiers. Reset the upload
  afterward. The sample generator is beside the file.

## Reconciliation and limitations

Mapped expense uses a different row grain from reference Gold. The maximum
agency/month/source/account difference is $1.87 and the maximum agency/month
reconciliation difference is $2.78. Workflow and heat map reproduce underlying
items/amounts and use supplied classification evidence. The mapping change log,
historical exceptions and fully linked bridge are labelled synthetic snapshots.
The raw-ID bridge matches supplied bucket dollars, but the live linked bridge
changes only when supplied or uploaded links exist.
