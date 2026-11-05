"""Generate deterministic synthetic customer, transaction, and dispute records."""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "seed"
ANCHOR_DATE = date(2026, 11, 5)
MERCHANTS = [
    "Aarav Grocery",
    "Metro Transit",
    "Saffron Books",
    "Lotus Pharmacy",
    "CloudNine Telecom",
    "Banyan Cafe",
    "Indigo Market",
    "Riverfront Hotel",
    "Nandi Electronics",
    "Mango Foods",
]


def build_seed_data() -> dict[str, list[dict[str, Any]]]:
    """Build 30 customers, exactly 500 transactions, and varied dispute history."""
    rng = random.Random(20261105)
    customers: list[dict[str, Any]] = []
    transactions: list[dict[str, Any]] = []
    disputes: list[dict[str, Any]] = []

    for customer_number in range(1, 31):
        customer_id = f"CUST-{customer_number:03d}"
        customers.append(
            {
                "customer_id": customer_id,
                "name": f"Customer {customer_number:03d}",
                "kyc_status": "verified",
                "risk_flag": customer_number in {19, 27},
                "account_status": "active",
            }
        )

        count = 17 if customer_number <= 20 else 16
        for item_number in range(count):
            offset = rng.randint(0, 119)
            txn_date = ANCHOR_DATE - timedelta(days=offset)
            base_amount = rng.choice([125, 250, 499, 799, 1200, 2499, 4999, 12000])
            amount = round(base_amount + rng.random(), 2)
            transaction: dict[str, Any] = {
                "transaction_id": f"TXN-{customer_number:03d}-{item_number + 1:03d}",
                "customer_id": customer_id,
                "merchant": rng.choice(MERCHANTS),
                "amount": amount,
                "currency": "INR",
                "txn_date": txn_date.isoformat(),
                "posted_at": datetime.combine(
                    txn_date,
                    datetime.min.time(),
                    tzinfo=timezone.utc,  # noqa: UP017
                ).isoformat(),
                "status": "posted",
                "payment_method": rng.choice(["upi", "debit_card", "credit_card"]),
                "reference": f"REF-{customer_number:03d}-{item_number + 1:03d}",
            }
            transactions.append(transaction)

    # Plant three pairs of same-merchant, same-amount settled debits on one day.
    for customer_number in range(1, 4):
        customer_id = f"CUST-{customer_number:03d}"
        pair = [txn for txn in transactions if txn["customer_id"] == customer_id][:2]
        duplicate_date = (ANCHOR_DATE - timedelta(days=3 + customer_number)).isoformat()
        for txn in pair:
            txn["merchant"] = "Banyan Cafe"
            txn["amount"] = 849.00
            txn["txn_date"] = duplicate_date
            txn["posted_at"] = datetime.combine(
                date.fromisoformat(duplicate_date),
                datetime.min.time(),
                tzinfo=timezone.utc,  # noqa: UP017
            ).isoformat()
            txn["planted_duplicate"] = True

    for customer_number in range(1, 31):
        customer_id = f"CUST-{customer_number:03d}"
        if customer_number == 7:
            ages = [10, 35, 70]
        elif customer_number == 19:
            ages = [8]
        elif customer_number % 4 == 0:
            ages = [45]
        else:
            ages = []
        for index, age in enumerate(ages, start=1):
            disputes.append(
                {
                    "dispute_id": f"DSP-{customer_number:03d}-{index:02d}",
                    "customer_id": customer_id,
                    "transaction_id": None,
                    "dispute_type": "duplicate_charge" if customer_number == 7 else "other",
                    "status": "closed",
                    "created_at": (ANCHOR_DATE - timedelta(days=age)).isoformat(),
                    "amount": 250.0 + index,
                }
            )

    return {"customers": customers, "transactions": transactions, "disputes": disputes}


def write_seed_data(output_dir: Path = DEFAULT_OUTPUT) -> dict[str, int]:
    """Write seed tables as JSON and return their row counts."""
    data = build_seed_data()
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        (output_dir / f"{name}.json").write_text(
            json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return {name: len(rows) for name, rows in data.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    counts = write_seed_data(args.output_dir)
    print(json.dumps({"output_dir": str(args.output_dir), **counts}, sort_keys=True))


if __name__ == "__main__":
    main()
