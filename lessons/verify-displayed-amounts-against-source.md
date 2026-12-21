---
{
  "conflicts_with": [],
  "evidence": "In a spending report, all five flagged amounts appeared at 100 times their source values even though the quarterly totals were correct.",
  "id": "verify-displayed-amounts-against-source",
  "kind": "lessons",
  "related_to": [],
  "review_on": "2027-06-22",
  "scope": [
    "currency formatting",
    "monetary amounts",
    "transaction amounts",
    "financial reporting",
    "spending report",
    "expense report",
    "financial dashboard",
    "cents to dollars"
  ],
  "status": "active",
  "summary": "Check displayed amounts against source data. Correct totals can hide unit or rounding errors in individual rows",
  "supersedes": [],
  "versions": []
}
---

Apply when a report, dashboard or invoice formats monetary amounts for display.

Identify the source unit and the intended display unit. Use a known example: 1,234 cents should appear as $12.34 in a dollar-denominated view. Check the rendered text in each distinct view, including flagged rows, not just the underlying data or grand total.

Include a refund and a zero amount. Where conversion or rounding is intentional, calculate the expected value independently using the stated rule.
