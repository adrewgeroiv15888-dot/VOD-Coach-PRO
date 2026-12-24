"""Cloud-only entitlements. Stripe test mode, no trust in checkout redirects."""

import json
import os
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import HTTPException


def plans():
    common = ["statistics", "2d", "rules"]
    advanced = [*common, "3d", "ai", "episodes", "history", "training"]
    return {
        "free": {
            "features": common,
            "analyses": int(os.getenv("VOD_FREE_LIMIT", "3")),
            "ai": 0,
        },
        "pro": {
            "features": advanced,
            "analyses": int(os.getenv("VOD_PRO_LIMIT", "100")),
            "ai": int(os.getenv("VOD_PRO_AI_LIMIT", "20")),
        },
        "team": {
            "features": [*advanced, "team"],
            "analyses": int(os.getenv("VOD_TEAM_LIMIT", "300")),
            "ai": int(os.getenv("VOD_TEAM_AI_LIMIT", "60")),
        },
    }


def prices():
    return {p: os.getenv("STRIPE_PRICE_" + p.upper()) for p in ("pro", "team")}


def configured():
    return (
        os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_test_")
        and all(v and v.startswith("price_") for v in prices().values())
        and len(set(prices().values())) == 2
        and bool(os.getenv("VOD_BILLING_RETURN"))
    )


def stripe(endpoint, fields, key=None, *, get=False):
    if not configured():
        raise HTTPException(503, "Stripe sandbox not configured")
    headers = {"Authorization": "Bearer " + os.environ["STRIPE_SECRET_KEY"]}
    if key:
        headers["Idempotency-Key"] = key
    body = urlencode(fields)
    url = "https://api.stripe.com/v1/" + endpoint
    req = Request(
        url + "?" + body if get else url,
        headers=headers,
        data=None if get else body.encode(),
    )
    try:
        with urlopen(req, timeout=15) as response:
            result = json.load(response)
            if result.get("livemode"):
                raise HTTPException(502, "Expected test mode")
            return result
    except (URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(502, "Stripe sandbox unavailable") from exc


def resolve(rows):
    by_price = prices()
    for tier in ("team", "pro"):
        for sub in rows:
            if sub.get("livemode") is not False or sub.get("status") not in (
                "active",
                "trialing",
            ):
                continue
            for item in sub["items"]["data"]:
                if by_price[tier] and item["price"]["id"] == by_price[tier]:
                    return tier, sub["status"], bool(sub.get("cancel_at_period_end"))
    return "free", rows[0]["status"] if rows else "none", False


def subscription(db, uid, refresh=False):
    customer = db.execute("SELECT * FROM billing WHERE owner=?", (uid,)).fetchone()
    tier, status, ending = "free", "none", False
    if customer and configured():
        if refresh or time.time() - customer["updated"] > 300:
            rows = stripe(
                "subscriptions",
                {"customer": customer["customer"], "status": "all", "limit": 100},
                get=True,
            )["data"]
            tier, status, ending = resolve(rows)
            db.execute(
                "UPDATE billing SET tier=?,status=?,ending=?,updated=? WHERE owner=?",
                (tier, status, ending, time.time(), uid),
            )
        else:
            tier, status, ending = (
                customer["tier"],
                customer["status"],
                bool(customer["ending"]),
            )
    return {
        "plan": tier,
        "status": status,
        "cancel_at_period_end": ending,
        "sandbox_available": configured(),
        **plans()[tier],
    }


def checkout(db, uid, tier, key):
    if tier not in ("pro", "team", "portal"):
        raise HTTPException(422, "Unknown plan")
    if not configured():
        raise HTTPException(503, "Stripe sandbox not configured")
    row = db.execute("SELECT customer FROM billing WHERE owner=?", (uid,)).fetchone()
    if not row:
        if tier == "portal":
            raise HTTPException(409, "No subscription")
        customer = stripe("customers", {"metadata[account]": uid}, "account-" + uid)[
            "id"
        ]
        db.execute("INSERT INTO billing(owner,customer) VALUES(?,?)", (uid, customer))
        db.commit()
    else:
        customer = row[0]
    back = os.environ["VOD_BILLING_RETURN"]
    if tier == "portal":
        return stripe(
            "billing_portal/sessions", {"customer": customer, "return_url": back}
        )["url"]
    if subscription(db, uid, True)["status"] not in (
        "none",
        "canceled",
        "incomplete_expired",
    ):
        raise HTTPException(409, "Manage existing subscription through portal")
    return stripe(
        "checkout/sessions",
        {
            "mode": "subscription",
            "customer": customer,
            "line_items[0][price]": prices()[tier],
            "line_items[0][quantity]": 1,
            "success_url": back,
            "cancel_url": back,
        },
        uid + "-" + key,
    )["url"]


def cost(tokens_in, tokens_out):
    a, b = os.getenv("VOD_INPUT_PER_MILLION"), os.getenv("VOD_OUTPUT_PER_MILLION")
    if not a or not b or tokens_in is None or tokens_out is None:
        return None
    return (tokens_in * float(a) + tokens_out * float(b)) / 1_000_000
