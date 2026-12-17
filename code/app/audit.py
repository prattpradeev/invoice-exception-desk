"""Read-only evidence tools and a decimal cross-check against AP-POL 4.2."""
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path


def money(value):
    return Decimal(str(value))


def signed_prices(root, vendor, issued):
    if not re.fullmatch(r"V-\d+", vendor):
        raise ValueError("Invalid vendor identifier")
    path = root / "docs" / "vendor_agreements" / (vendor + ".md")
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if "**Status:** Signed by both parties" not in text:
        return {}
    reference = re.search(r"^# Price revision agreement (AGR-\d+)", text)[1]
    prices = {}
    for row in text.splitlines():
        if row.startswith("| IT-"):
            item, _, price, effective = (v.strip() for v in row.strip("|").split("|"))
            start = datetime.strptime(effective, "%d %B %Y").date()
            if issued >= start:
                prices[item] = (money(price.strip("₹").replace(",", "")), reference, start.isoformat())
    return prices


def duplicate_ids(db, inv, issued):
    def normalize(number):
        return re.sub(r"[\s/-]", "", number).casefold()

    candidates = db.execute("""
        SELECT * FROM invoices WHERE vendor_id=? AND total=? AND invoice_id<>?
    """, (inv["vendor_id"], inv["total"], inv["invoice_id"]))
    hits = []
    for other in candidates:
        delta = (issued - date.fromisoformat(other["invoice_date"])).days
        # No ingestion timestamps in this pack. Treat earlier invoices as prior records.
        if delta >= 0 and (delta <= 7 or normalize(other["vendor_invoice_no"]) ==
                           normalize(inv["vendor_invoice_no"])):
            hits.append(other["invoice_id"])
    return hits


def inspect_invoice(invoice_id):
    root = Path(os.getenv("DATA_DIR") or "..").resolve()
    policy = (root / "docs/ap_policy.md").read_text(encoding="utf-8")
    if "**Version:** 4.2" not in policy:
        raise ValueError("AP policy version requires review")
    priority = re.findall(r"`([A-Z_]+)`", policy.split("**7.1")[1].splitlines()[0])
    if len(priority) != 8:
        raise ValueError("Cannot establish AP policy precedence")
    with closing(sqlite3.connect((root / "data/ap.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        inv = db.execute("SELECT * FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
        if inv is None:
            raise ValueError("Invoice not found")
        vendor, po = inv["vendor_id"], inv["po_id"]
        v = db.execute("SELECT * FROM vendors WHERE vendor_id=?", (vendor,)).fetchone()
        if v is None:
            raise ValueError("Missing vendor record")
        issued = date.fromisoformat(inv["invoice_date"])
        duplicates = duplicate_ids(db, inv, issued)
        found = bool(db.execute("SELECT 1 FROM purchase_orders WHERE po_id=?", (po,)).fetchone())
        grns = [r[0] for r in db.execute("SELECT grn_id FROM goods_receipts WHERE po_id=?", (po,))]
        records = db.execute("""
            SELECT i.*, m.gst_rate expected_gst, p.unit_price po_price,
              (SELECT SUM(g.qty_received) FROM grn_lines g
               JOIN goods_receipts r ON r.grn_id=g.grn_id
               WHERE r.po_id=? AND g.po_line_no=i.po_line_no AND g.item_code=i.item_code) received
            FROM invoice_lines i LEFT JOIN items m ON i.item_code=m.item_code
            LEFT JOIN po_lines p ON p.po_id=? AND i.po_line_no=p.line_no AND i.item_code=p.item_code
            WHERE i.invoice_id=? ORDER BY i.line_no
        """, (po, po, invoice_id)).fetchall()
    if not records:
        raise ValueError("Missing invoice lines")

    large = money(inv["total"]) > 500000
    changed = v["bank_account_changed_on"]
    flags = set()
    if duplicates:
        flags.add("DUPLICATE")
    if v["status"].lower() == "blocked":
        flags.add("VENDOR_BLOCKED")
    if changed and large and 0 <= (issued - date.fromisoformat(changed)).days <= 30:
        flags.add("BANK_CHANGE_RISK")
    if not found:
        flags.add("UNKNOWN_PO")
    elif not grns:
        flags.add("MISSING_GRN")

    citations = [invoice_id, vendor, po, *grns, *duplicates]
    prices = signed_prices(root, vendor, issued)
    lines = []
    tax = Decimal(0)
    for r in records:
        item = r["item_code"]
        citations.append(r["line_id"])
        price = money(r["unit_price"])
        expected = money(r["po_price"]) if r["po_price"] is not None else None
        agreement = effective = None
        issues = []
        if found:
            if expected is None:
                raise ValueError("Cannot match purchase order line " + r["line_id"])
            if item in prices:
                expected, agreement, effective = prices[item]
                citations.append(agreement)
            if r["received"] is None:
                issues.append("MISSING_GRN")
            elif r["qty"] > r["received"]:
                issues.append("QTY_SHORT")
            if abs(price - expected) > expected * Decimal("0.02"):
                issues.append("PRICE_VARIANCE")
        tax += money(r["gst_amount"])
        if r["expected_gst"] is None:
            raise ValueError("Missing GST master rate")
        if r["gst_rate"] != r["expected_gst"]:
            issues.append("GST_MISMATCH")
        flags.update(issues)
        lines.append(dict(line_id=r["line_id"], item=item, qty=r["qty"], received=r["received"],
                          price=float(price), expected_price=float(expected) if expected is not None else None,
                          agreement=agreement, effective=effective, gst=r["gst_rate"],
                          expected_gst=r["expected_gst"], issues=issues))
    if abs(tax - money(inv["gst_amount"])) > 1:
        flags.add("GST_MISMATCH")
    reasons = [reason for reason in priority if reason in flags] or ["CLEAN_MATCH"]
    reason = reasons[0]
    decision = "pay" if not flags else "escalate" if reason in priority[:4] else "hold"
    sections = ["3.1", "3.2", "3.3", "3.5", "4.1", "5.1", "5.2", "6.1", "6.2", "7.1", "8.2" if decision == "pay" else "8.1"]
    if any(line["agreement"] for line in lines):
        sections.append("3.4")
    citations.extend(["AP-POL", *("AP-POL §" + s for s in sections)])
    evidence = dict(vendor_id=vendor, vendor_status=v["status"], bank_changed_on=changed,
                    invoice_date=inv["invoice_date"], po_id=po, po_found=found, grns=grns,
                    duplicates=duplicates, lines=lines, gst_total=inv["gst_amount"],
                    line_gst_total=float(tax), policy={"id":"AP-POL 4.2", "priority":priority,
                    "price_tolerance_pct":2, "gst_tolerance_inr":1, "bank_window_days":30,
                    "threshold_inr":500000})
    return dict(decision=decision, reason_code=reason, other_reasons=reasons[1:],
                amount=inv["total"], citations=list(dict.fromkeys(citations)),
                needs_human=large or decision != "pay", evidence=evidence)
