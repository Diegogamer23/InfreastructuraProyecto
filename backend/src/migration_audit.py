"""Value-level migration checks. Reports contain counts, never row data."""
from datetime import date, datetime
from decimal import Decimal

KEYS = {"cards": "cardId", "budgets": "budgetKey", "transactions": "transactionId"}
NUMBERS = {"amount", "tax", "limitAmount", "currentBalance", "creditLimit", "cutoffDay", "paymentDueDay"}
FIELDS = {
    "cards": set("userId cardId name issuer type active currentBalance creditLimit cutoffDay paymentDueDay createdAt updatedAt".split()),
    "budgets": set("userId budgetKey month category limitAmount updatedAt".split()),
    "transactions": set("userId transactionId type status amount tax category description date paymentMethod createdAt cardId budgetKey plannedDate executedAt receiptId receiptType receiptFileName".split()),
}


def canonical(row):
    result = {}
    for key, value in row.items():
        if value is None:
            continue
        if key in NUMBERS:
            value = Decimal(str(value))
        elif isinstance(value, (date, datetime)):
            value = value.isoformat()
        result[key] = value
    return result


def normalize_source(source, timestamp):
    """Make legacy defaults explicit before copying and comparing all fields.

    Unknown fields, truncation, precision loss, and altered supplied values fail
    verification instead of silently declaring the migration successful.
    """
    normalized = {name: [] for name in KEYS}
    for name, rows in source.items():
        for row in rows:
            if set(row) - FIELDS[name]:
                raise ValueError("Unsupported source fields; migration requires review.")
            item = canonical(row)
            if name == "cards":
                defaults = {"type": "credit", "active": True, "currentBalance": Decimal(0),
                            "name": "Tarjeta", "issuer": "Sin emisor", "createdAt": timestamp, "updatedAt": timestamp}
            elif name == "budgets":
                defaults = {"updatedAt": timestamp}
            else:
                defaults = {"type": "expense", "status": "actual", "paymentMethod": "cash",
                            "category": "otros", "description": ""}
            for key, value in defaults.items():
                item.setdefault(key, value)
            normalized[name].append(item)
    budgets = {(b["userId"], b["month"], b["category"].strip().lower()): b["budgetKey"] for b in normalized["budgets"]}
    for item in normalized["transactions"]:
        item.pop("budgetKey", None)
        if item["type"] == "expense" and item.get("date"):
            budget = budgets.get((item["userId"], str(item["date"])[:7], item["category"].strip().lower()))
            if budget is not None:
                item["budgetKey"] = budget
    return normalized


def compare_rows(source, target):
    report = {"verified": True, "sourceCounts": {}, "targetCounts": {}, "keyMismatches": {}, "valueMismatches": {}}
    for name, key in KEYS.items():
        expected = {(r["userId"], r[key]): canonical(r) for r in source[name]}
        actual = {(r["userId"], r[key]): canonical(r) for r in target[name]}
        missing, extra = expected.keys() - actual.keys(), actual.keys() - expected.keys()
        changed = sum(expected[k] != actual[k] for k in expected.keys() & actual.keys())
        duplicates = len(expected) != len(source[name]) or len(actual) != len(target[name])
        report["sourceCounts"][name] = len(source[name])
        report["targetCounts"][name] = len(target[name])
        report["keyMismatches"][name] = {"missing": len(missing), "extra": len(extra)}
        report["valueMismatches"][name] = changed
        report["verified"] &= not (missing or extra or changed or duplicates)
    return report
