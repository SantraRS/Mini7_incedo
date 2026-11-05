# Duplicate card and UPI charges

### POL-DUP-1.1: What counts as a duplicate
A duplicate charge is two or more settled debits for the same purchase, merchant, currency, and amount, posted within 24 hours, where the customer received one good or service. A pending authorization and its later settlement are not two settled charges.

### POL-DUP-1.2: Evidence threshold
Confirm that at least two entries are posted (not pending or reversed), and compare merchant, amount, currency, transaction reference, and timestamps. A matching amount alone is not enough to establish duplication.

### POL-DUP-2.1: Eligible duplicate reversal
When the bank records confirm two settled debits for one purchase, reverse the extra debit up to its actual settled amount. Do not refund more than the duplicate debit.

### POL-DUP-2.2: Merchant already refunded
If a matching merchant refund or reversal is already posted, do not issue a second refund. Explain the posted credit and give its posting date.

### POL-DUP-3.1: Disputed duplicate
If one entry is pending, the merchants or amounts differ, or the evidence does not show a single purchase, request the transaction reference or receipt and keep the case open for review.

### POL-DUP-3.2: Processing time
After a duplicate is confirmed, submit the reversal request within five business days. A card-network credit may take up to seven business days to appear; a UPI reversal follows the applicable bank rail timeline.
