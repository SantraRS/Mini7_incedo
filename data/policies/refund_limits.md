# Refund limits and approval authority

### POL-LIMIT-1.1: Maximum refund
A refund must not exceed the verified settled transaction amount, less any posted merchant refund, reversal, or prior bank credit for the same transaction.

### POL-LIMIT-1.2: Currency
Refund in the original transaction currency. For INR transactions, record amounts in rupees and paise; do not convert a disputed amount using an estimated exchange rate.

### POL-LIMIT-2.1: Human approval threshold
Any proposed refund greater than ₹10,000 requires human approval before a refund request is sent.

### POL-LIMIT-2.2: Risk and repeat disputes
A customer risk flag or more than two disputes in the prior 90 days requires human approval regardless of amount.

### POL-LIMIT-2.3: Uncertain evidence
Human approval is required when eligibility is uncertain, policies conflict, no relevant policy is found, or a required bank tool fails after retries.

### POL-LIMIT-3.1: No automatic fee waiver beyond authority
The fee courtesy limit is governed by POL-FEE-2.1 and POL-FEE-2.2. Refund authority cannot be used to bypass a fee-specific approval limit.
