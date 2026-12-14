"""Normalize organizer input without importing names or phone numbers."""

import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256

from openpyxl import load_workbook

from .db import Customer, Product, Transaction


def digest(*parts):
    return sha256("\0".join(map(str, parts)).encode()).hexdigest()


def money(value):
    if value is None:
        return None
    amount = Decimal(str(value)) * 100
    if amount != int(amount):
        raise ValueError("fractional paise")
    return int(amount)


def day(value):
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()[:10]
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError("ambiguous date")


def identifier(value):
    if value is None or isinstance(value, float):
        raise ValueError("missing or lossy identifier")
    return str(value).strip()


def workbook(path, dataset):
    book = load_workbook(path, data_only=True)
    raw = load_workbook(path)
    counts = Counter()
    issues = []
    for sheet in raw:
        for row in sheet:
            for cell in row:
                if cell.data_type == "f" and book[sheet.title][cell.coordinate].value is None:
                    issues.append(f"{sheet.title}!{cell.coordinate} uncached formula")
    if issues:
        raise ValueError(issues)
    dictionary = list(book["Data Dictionary"].values)

    def rows(sheet):
        values = book[sheet].values
        headers = [str(v).strip().lower() for v in next(values)]
        for i, row in enumerate(values, 2):
            if any(x is not None for x in row):
                yield i, dict(zip(headers, row, strict=True)), f"{path.name} / {sheet} / row {i}"

    mapping = {
        r["account type"]: (r["debit card"], src) for _, r, src in rows("Acct Debit card Mapping")
    }
    customers, products, entries = [], [], []
    accounts = {}
    for i, r, src in rows("Customer_Master"):
        customer = digest(dataset, identifier(r["cif id"]))
        customers.append(
            Customer(id=customer, dataset=dataset, alias=f"Demo {i - 1:03}", source=src)
        )

        def add(kind, suffix, key, **data):
            for name, v in data.items():
                if v is None:
                    issues.append(f"{src}: missing {kind}.{name}")
            product = Product(
                id=digest(customer, kind, key),
                owner=customer,
                source=src,
                kind=kind,
                suffix=suffix,
                data=data,
            )
            products.append(product)
            counts[kind] += 1
            return product.id

        try:
            for n in range(1, 4):
                number = r[f"savings acct {n}"]
                variant = r[f"savings acct {n} type"]
                balance = r[f"balance {n}"]
                if number is None and variant is None and balance is None:
                    continue
                number = identifier(number)
                if number in accounts:
                    raise ValueError("ambiguous account")
                card, locator = mapping.get(variant, (None, None))
                accounts[number] = add(
                    "balance",
                    number[-4:],
                    number,
                    variant=variant,
                    balance=money(balance),
                    card=card,
                    mapping=locator,
                    slot=n,
                )
            if any(
                r[k] is not None for k in ("fd balance", "fd interest rate", "fd maturity date")
            ):
                rate = r["fd interest rate"]
                if rate is not None and not re.fullmatch(r"\d+(\.\d+)?%", str(rate)):
                    raise ValueError("expected percentage")
                add(
                    "fd",
                    "",
                    "aggregate",
                    balance=money(r["fd balance"]),
                    rate=rate,
                    maturity=day(r["fd maturity date"]),
                )
            if any(
                r[k] is not None
                for k in ("loan balance", "emi amount", "emi due date", "emis paid", "emis left")
            ):
                add(
                    "loan",
                    "",
                    "aggregate",
                    balance=money(r["loan balance"]),
                    emi=money(r["emi amount"]),
                    paid=r["emis paid"],
                    left=r["emis left"],
                    due=day(r["emi due date"]),
                )
            for kind in ["debit", "credit"]:
                digits = r[kind + " card last4"]
                fields = (
                    ["ecom", "pos", "atm"]
                    if kind == "debit"
                    else [
                        "credit card type",
                        "cc outstanding",
                        "cc limit",
                        "cc due date",
                        "cc bill date",
                    ]
                )
                if digits is None and all(r[k] is None for k in fields):
                    continue
                suffix = identifier(digits).zfill(4)
                if not re.fullmatch(r"\d{4}", suffix):
                    raise ValueError("invalid suffix")
                if kind == "debit":
                    data = {k.upper(): r[k] for k in fields}
                    if any(x not in ["Enabled", "Disabled", None] for x in data.values()):
                        raise ValueError("invalid channel state")
                else:
                    data = dict(
                        variant=r["credit card type"],
                        balance=money(r["cc outstanding"]),
                        limit=money(r["cc limit"]),
                        due=day(r["cc due date"]),
                        bill=day(r["cc bill date"]),
                    )
                add(kind, suffix, "slot1", **data)
        except (ValueError, KeyError, ArithmeticError) as exc:
            raise ValueError(f"{src}: {exc}") from exc
    for i, r, src in rows("Last_5_Transactions"):
        account = accounts.get(identifier(r["account no"]))
        if not account:
            issues.append(f"{src}: orphan account")
            continue
        try:
            if any(
                r[k] is None for k in ["txn date", "txn type", "txn description", "amount"]
            ) or r["txn type"] not in ("Credit", "Debit"):
                raise ValueError("missing or invalid transaction field")
            entries.append(
                Transaction(
                    id=digest(dataset, "txn", i),
                    account=account,
                    day=day(r["txn date"]),
                    direction=r["txn type"],
                    description=r["txn description"],
                    paise=money(r["amount"]),
                    row=i,
                    source=src,
                )
            )
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"{src}: {exc}") from exc
    if any("orphan" in issue for issue in issues):
        raise ValueError(issues)
    return (
        customers,
        products,
        entries,
        dict(
            counts,
            customers=len(customers),
            transactions=len(entries),
            dictionary_rows=len(dictionary),
            issues=issues,
        ),
    )


def fixture(dataset):
    customers, products, entries = [], [], []
    for i in [1, 2]:
        owner = digest(dataset, i)
        source = f"Independent fixture / profile {i}"
        customers.append(Customer(id=owner, alias=f"Demo {i:03}", dataset=dataset, source=source))
        for kind, suffix, data in [
            (
                "balance",
                "4512",
                dict(balance=2845075 * i, variant="Salary", slot=1, card="Demo Classic"),
            ),
            ("balance", "4521", dict(balance=650000, variant="Basic", slot=2, card="Demo Basic")),
            ("fd", "", dict(balance=8000000, rate="6.10%", maturity="2027-09-23")),
            ("loan", "", dict(balance=12000000, emi=850000, due="2027-01-01", paid=5, left=15)),
            ("debit", "0091", dict(ECOM="Enabled", ATM="Enabled", POS="Disabled")),
            (
                "credit",
                "6712",
                dict(
                    balance=375000,
                    limit=8000000,
                    due="2027-01-04",
                    bill="2026-12-15",
                    variant="Demo Gold",
                ),
            ),
        ]:
            key = digest(owner, kind, suffix)
            products.append(
                Product(id=key, owner=owner, kind=kind, suffix=suffix, data=data, source=source)
            )
            if suffix == "4512":
                for n in [3, 6, 2, 5, 4, 1]:
                    entries.append(
                        Transaction(
                            id=digest(key, n),
                            account=key,
                            day=f"2026-12-0{n}",
                            direction="Debit" if n > 1 else "Credit",
                            description="UPI groceries" if n > 1 else "Salary",
                            paise=n * 10000,
                            row=n,
                            source=source + f" / entry {n}",
                        )
                    )
    return customers, products, entries, dict(customers=2, transactions=12, issues=[])
