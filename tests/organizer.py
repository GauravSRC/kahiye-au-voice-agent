"""Run explicitly after the private import. No customer values printed."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from kahiye.api import app
from kahiye.bank import rupees
from kahiye.db import Config, Customer, Product, Transaction, sessions

from .test_journeys import Browser


def check():
    with sessions()() as db:
        active = db.get(Config, "active").data
        assert active["official"] and active["mode"] == "fixture"
        people = select(Customer).filter_by(dataset=active["dataset"])
        assert len(db.scalars(people).all()) == 100
        owner = db.scalar(people.filter_by(alias="Demo 001"))
        accounts = db.scalars(select(Product).filter_by(owner=owner.id, kind="balance")).all()
        assert len(accounts) > 1
        count = db.scalar(
            select(func.count())
            .select_from(Transaction)
            .join(Product, Transaction.account == Product.id)
            .join(Customer, Product.owner == Customer.id)
            .where(Customer.dataset == active["dataset"])
        )
        assert count == 1742
    with TestClient(app) as client:
        b = Browser(client)
        basic = b.send("Zero balance savings account")
        assert "BSBDA" in basic["speech"][0] and len(basic["citations"]) >= 4
        senior = b.send("Domestic senior FD below 3 crore for one year")
        assert "6.85%" in senior["speech"][0] and "page 2 table 1 row 10" in senior["citations"][0]
        regular = b.send("Domestic regular FD below 3 crore for one year")
        assert "6.35%" in regular["speech"][0]
        assert b.send("lounge access")["citations"]
        assert b.send("personal loan processing fee")["citations"]
        assert "₹199" in b.send("Altura annual fee")["speech"][0]
        assert "₹499" in b.send("Altura plus annual fee")["speech"][0]
        assert b.send("Altura and Zenith annual fees")["route"] == "clarify"
        for topic in ["health insurance", "जीवन बीमा", "3-in-1 account", "mutual fund"]:
            assert b.send(topic)["citations"]
        b.verify()
        assert b.send("my balance")["route"] == "clarify"
        data = b.send("balance " + accounts[0].suffix)
        assert rupees(accounts[0].data["balance"]) in data["speech"][0]
        p = b.send("temporarily block my debit card")["proposal"]
        assert p and "Temporary" in p["summary"]
        b.send(kind="present")
        assert b.send("yes")["result"]["reference"] == p["id"]
        assert b.get("/results/" + p["id"]).json()["state"] == "executed"
        assert b.send("human help")["route"] == "queue"
        b.send(kind="end")
    print(
        "PASS: organizer joins, product eligibility, rates and locators, protected read, simulated change, queue"
    )


if __name__ == "__main__":
    check()
