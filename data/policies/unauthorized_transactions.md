# Unauthorized card and UPI transactions

### POL-UNAUTH-1.1: Customer reports
Treat a transaction as unauthorized when the account holder states that they did not initiate, approve, or benefit from it. Record when the customer first noticed the transaction and whether the payment instrument remains in their possession.

### POL-UNAUTH-1.2: Immediate account safety
When an instrument or credential may be compromised, block or secure it through the bank's approved channel and advise the customer to change exposed credentials. A refund decision must not delay account protection.

### POL-UNAUTH-2.1: Liability review
Determine the payment rail, report time, customer authentication evidence, and applicable regulatory or network rules before assigning liability. Do not infer authorization solely from a successful OTP or device record.

### POL-UNAUTH-2.2: Provisional credit
Where applicable rules require provisional credit during investigation, issue only the eligible transaction amount and track the investigation separately. Final liability remains subject to the evidence review.

### POL-UNAUTH-3.1: Escalation indicators
Escalate suspected account takeover, credential theft, mule activity, or a customer disputing a transaction authenticated from an unfamiliar device to the fraud team.
