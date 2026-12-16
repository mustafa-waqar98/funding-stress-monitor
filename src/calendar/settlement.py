"""Treasury cash settlement calendar: issues minus maturities, day by day.

Why it matters: when Treasury sells more securities than mature on a day, the
buyers pay with bank deposits that move into the Treasury General Account at the
Fed. Reserves fall one for one, and dealers have to finance the new securities in
repo, which pushes repo rates up. Big coupon settlement days (the 15th and the
last day of the month) coincide with month-ends, which is why they cluster.

What is known at an origin date t (everything here respects that):
  1. Announced auctions (announcement date <= t): exact offering amounts.
     Treasury announces bills 2-5 days before the auction and coupons about a
     week before, so this covers roughly the next 1-2 weeks.
  2. Regular auctions not yet announced: projected by rolling each series
     forward on its usual cadence and size (DECISIONS.md D11):
       - bills (4, 6, 8, 13, 17, 26 weeks): every 7 days; 52-week: every 28 days;
         size = the latest announced size of that tenor
       - coupons: issued in month m if the same series was issued in month m-12;
         on the 15th or at month-end like that issue, rolled to the next business
         day; size = the latest size at the same point of the quarterly cycle
       - cash management bills: not projected (unknowable)
  3. Maturities: every security outstanding at t that matures in the window,
     minus what the Fed's SOMA holds (the Fed rolls its holdings over at auction
     as add-ons, which is not cash from the public). Projected bills that also
     mature inside the window are included.

Amounts are in $bn of face value. Net settlement = public issues - public maturities.
A positive number drains cash from the private sector into the TGA.
"""
import numpy as np
import pandas as pd

from src.calendar.business_days import roll_forward

BILL_TERMS_WEEKLY = ["4-Week", "6-Week", "8-Week", "13-Week", "17-Week", "26-Week"]


def _coupon_years(df):
    """Original term in years for coupons (reopenings report e.g. '9-Year 10-Month')."""
    yrs = (df["maturity_date"] - df["issue_date"]).dt.days / 365.25
    return np.floor(yrs + 0.6).astype(int)


def _as_index(calendar):
    """Accept either a DatetimeIndex of business days or a calendar DataFrame."""
    return calendar if isinstance(calendar, pd.DatetimeIndex) else calendar.index


def series_key(df):
    """A label for each regular auction series."""
    key = pd.Series(index=df.index, dtype=object)
    bills = df["security_type"] == "Bill"
    key[bills] = "Bill " + df.loc[bills, "security_term"].astype(str)
    cpn = ~bills
    kind = np.where(df.loc[cpn, "tips"].astype(bool), "TIPS",
           np.where(df.loc[cpn, "frn"].astype(bool), "FRN", "Nominal"))
    key[cpn] = kind + " " + _coupon_years(df.loc[cpn]).astype(str) + "y"
    cmb = df["cash_management_bill"].astype(bool)
    key[cmb] = "CMB"
    return key


def _public_issue_amount(a, asof):
    """Public cash raised by each auction as known at `asof`.

    If the auction has happened by `asof`, use total accepted minus the SOMA
    add-on; otherwise the announced offering amount (SOMA add-ons come on top
    of the offering, so the offering is the public amount).
    """
    done = (a["auction_date"] <= asof) & a["total_accepted_bn"].notna()
    soma = a["soma_accepted_bn"].fillna(0.0)
    return np.where(done, a["total_accepted_bn"] - soma, a["offering_amt_bn"])


def known_auctions(auctions, asof):
    """Auctions announced on or before `asof`."""
    a = auctions[auctions["announcemt_date"] <= pd.Timestamp(asof)].copy()
    a["series"] = series_key(a)
    a["public_bn"] = _public_issue_amount(a, pd.Timestamp(asof))
    return a


def project_regular_issues(known, asof, end, calendar):
    """Roll regular series forward beyond the last announced issue, up to `end`."""
    asof, end = pd.Timestamp(asof), pd.Timestamp(end)
    calendar = _as_index(calendar)
    out = []
    hist = known[known["issue_date"] <= asof + pd.Timedelta(days=21)]
    for series, g in known.groupby("series"):
        if series == "CMB":
            continue
        g = g.sort_values("issue_date")
        last = g.iloc[-1]
        # Skip series that stopped being issued (no issue in the last 13 months).
        if last["issue_date"] < asof - pd.DateOffset(months=13):
            continue
        if series.startswith("Bill"):
            recent = g.tail(8)
            diffs = recent["issue_date"].diff().dt.days.dropna()
            if diffs.empty:
                continue
            cadence = int(diffs.mode().iloc[0])
            term_days = int(round((last["maturity_date"] - last["issue_date"]).days / 7.0)) * 7
            # Step from the latest issue on the series' usual weekday, so a
            # holiday roll (e.g. Thursday -> Friday) does not shift later dates.
            usual_wd = recent["issue_date"].dt.dayofweek.mode().iloc[0]
            anchor_rows = recent[recent["issue_date"].dt.dayofweek == usual_wd]
            anchor = anchor_rows["issue_date"].iloc[-1] if len(anchor_rows) else last["issue_date"]
            nxt = anchor + pd.Timedelta(days=cadence)
            while nxt <= end:
                d = roll_forward(nxt, calendar)
                if d is None or d > end:
                    break
                if d > last["issue_date"]:
                    out.append({"series": series, "issue_date": d, "public_bn": last["public_bn"],
                                "maturity_date": nxt + pd.Timedelta(days=term_days), "projected": True})
                nxt = nxt + pd.Timedelta(days=cadence)
        else:
            # Coupon series: an issue in month m for each issue in month m-12.
            # An issue on the 1st-3rd is a month-end issue rolled past a weekend,
            # so it counts for the previous month ("nominal month").
            g = g.copy()
            early = g["issue_date"].dt.day <= 3
            g["nominal"] = np.where(early, (g["issue_date"] - pd.Timedelta(days=4)).dt.to_period("M"),
                                    g["issue_date"].dt.to_period("M"))
            g["month_end_type"] = early | (g["issue_date"].dt.day >= 20)
            month = last["issue_date"].to_period("M")
            while month.start_time <= end:
                for _, p in g[g["nominal"] == month - 12].iterrows():
                    if p["month_end_type"]:
                        base = month.end_time.normalize()
                    else:
                        base = month.start_time + pd.Timedelta(days=14)
                    d = roll_forward(base, calendar)
                    if d is None or not (asof < d <= end) or d <= last["issue_date"]:
                        continue
                    # size: latest issue at the same point of the quarterly cycle
                    same_cycle = g[(g["nominal"].apply(lambda x: x.month) % 3) == (month.month % 3)]
                    size = (same_cycle if len(same_cycle) else g).iloc[-1]["public_bn"]
                    years = int(series.split()[-1].rstrip("y"))
                    out.append({"series": series, "issue_date": d, "public_bn": size,
                                "maturity_date": d + pd.DateOffset(years=years), "projected": True})
                month = month + 1
    return pd.DataFrame(out, columns=["series", "issue_date", "public_bn", "maturity_date", "projected"])


def outstanding_public(auctions, soma, asof, mspd=None):
    """Public holdings by CUSIP at `asof`: amount outstanding minus SOMA holdings.

    Outstanding comes from the latest Monthly Statement of the Public Debt
    released by `asof` (exact, net of buybacks), plus auctions issued after that
    month-end, plus announced auctions not yet issued. Without an MSPD it falls
    back to summing all auctions of each CUSIP (ignores buybacks).
    soma: DataFrame with cusip and par_value_bn (latest snapshot on or before asof).
    """
    asof = pd.Timestamp(asof)
    base_date = None
    if mspd is not None and len(mspd):
        avail = mspd[mspd["release_date"] <= asof]
        if len(avail):
            base_date = avail["record_date"].max()
            snap = avail[avail["record_date"] == base_date]
            tot = snap.set_index("cusip")[["outstanding_bn", "maturity_date"]].rename(
                columns={"outstanding_bn": "total_bn"})
            tot["security_type"] = np.where(snap["security_class"].str.startswith("Bills").values,
                                            "Bill", "Coupon")
    if base_date is None:
        issued = auctions[auctions["issue_date"] <= asof]
        tot = issued.groupby("cusip").agg(total_bn=("total_accepted_bn", "sum"),
                                          maturity_date=("maturity_date", "first"),
                                          security_type=("security_type", "first"))
        later = auctions.iloc[0:0]
    else:
        later = auctions[(auctions["issue_date"] > base_date) & (auctions["issue_date"] <= asof)]
    # Issued since the MSPD date (amount known) and announced but not yet issued.
    pending = auctions[(auctions["issue_date"] > asof) & (auctions["announcemt_date"] <= asof)]
    add = pd.concat([
        later.assign(amt=later["total_accepted_bn"]),
        pending.assign(amt=pending["offering_amt_bn"] + pending["soma_accepted_bn"].fillna(0.0)),
    ])
    if len(add):
        add = add.groupby("cusip").agg(add_bn=("amt", "sum"), maturity_date=("maturity_date", "first"),
                                       security_type=("security_type", "first"))
        tot = tot.combine_first(add[["maturity_date", "security_type"]])
        tot["total_bn"] = tot["total_bn"].fillna(0.0) + add["add_bn"].reindex(tot.index).fillna(0.0)
    tot["security_type"] = tot["security_type"].replace({"Note": "Coupon", "Bond": "Coupon"})
    s = soma.set_index("cusip")["par_value_bn"] if soma is not None and len(soma) else pd.Series(dtype=float)
    tot["soma_bn"] = s.reindex(tot.index).fillna(0.0)
    tot["public_bn"] = (tot["total_bn"] - tot["soma_bn"]).clip(lower=0.0)
    return tot


def net_settlement(auctions, soma, asof, end, calendar, mspd=None):
    """Daily public issues, maturities and net settlement for (asof, end].

    Returns a DataFrame indexed by business day with columns
    bills_issue, coupon_issue, bills_mat, coupon_mat, net (face value),
    bills_discount, net_cash (cash basis, what moves the TGA), projected_share.
    """
    asof, end = pd.Timestamp(asof), pd.Timestamp(end)
    calendar = _as_index(calendar)
    known = known_auctions(auctions, asof)
    ann = known[(known["issue_date"] > asof) & (known["issue_date"] <= end)].copy()
    ann["projected"] = False
    # Projections start after the last announced issue of each series.
    proj = project_regular_issues(known, asof, end, calendar)
    issues = pd.concat([ann[["series", "issue_date", "public_bn", "maturity_date", "projected"]], proj],
                       ignore_index=True)
    issues["is_bill"] = issues["series"].str.startswith("Bill") | (issues["series"] == "CMB")
    # Bills are sold at a discount and repaid at face value, so the cash raised
    # is face * (1 - rate * days / 360). Use the latest known 13-week discount rate.
    r13 = known[(known["series"] == "Bill 13-Week") & known["high_discnt_rate"].notna()]
    disc_rate = r13.sort_values("auction_date")["high_discnt_rate"].iloc[-1] / 100 if len(r13) else 0.0
    term = (issues["maturity_date"] - issues["issue_date"]).dt.days
    issues["discount_bn"] = np.where(issues["is_bill"], issues["public_bn"] * disc_rate * term / 360, 0.0)

    out_pub = outstanding_public(auctions[auctions["announcemt_date"] <= asof], soma, asof, mspd)
    mat = out_pub[(out_pub["maturity_date"] > asof) & (out_pub["maturity_date"] <= end)].copy()
    mat["is_bill"] = mat["security_type"] == "Bill"
    # Securities maturing on a non-business day are paid the next business day.
    mat["pay_date"] = [roll_forward(d, calendar) for d in mat["maturity_date"]]
    # Projected bills that mature inside the window.
    pm = proj[proj["series"].str.startswith("Bill") & (proj["maturity_date"] <= end)].copy()
    pm["pay_date"] = [roll_forward(d, calendar) for d in pm["maturity_date"]]

    days = calendar[(calendar > asof) & (calendar <= end)]
    df = pd.DataFrame(0.0, index=days, columns=["bills_issue", "coupon_issue", "bills_mat", "coupon_mat"])
    for col, sub, date_col in (("bills_issue", issues[issues["is_bill"]], "issue_date"),
                               ("coupon_issue", issues[~issues["is_bill"]], "issue_date")):
        s = sub.groupby(date_col)["public_bn"].sum()
        df[col] = s.reindex(days).fillna(0.0)
    s = mat[mat["is_bill"]].groupby("pay_date")["public_bn"].sum().add(
        pm.groupby("pay_date")["public_bn"].sum(), fill_value=0.0)
    df["bills_mat"] = s.reindex(days).fillna(0.0)
    df["coupon_mat"] = mat[~mat["is_bill"]].groupby("pay_date")["public_bn"].sum().reindex(days).fillna(0.0)
    df["net"] = df["bills_issue"] + df["coupon_issue"] - df["bills_mat"] - df["coupon_mat"]
    # Cash basis (what hits the TGA): net minus the discount on bills issued.
    df["bills_discount"] = issues.groupby("issue_date")["discount_bn"].sum().reindex(days).fillna(0.0)
    df["net_cash"] = df["net"] - df["bills_discount"]
    proj_amt = proj.groupby("issue_date")["public_bn"].sum().reindex(days).fillna(0.0)
    gross = (df["bills_issue"] + df["coupon_issue"]).replace(0, np.nan)
    df["projected_share"] = (proj_amt / gross).fillna(0.0)
    df["bill_day"] = (df["bills_issue"] > 0).astype(int)
    df.index.name = "date"
    # Last issue date covered by announced auctions; projections drive after it.
    df.attrs["announced_until"] = ann["issue_date"].max() if len(ann) else asof
    return df
