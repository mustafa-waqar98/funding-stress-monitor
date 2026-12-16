"""The Fed balance sheet identity: where reserves come from.

Assets = Liabilities + Capital. Reserves are one liability, so

    reserves = total assets
               - currency in circulation (Federal Reserve notes)
               - Treasury General Account (TGA)
               - reverse repos (ON RRP with money funds/GSEs + foreign official RRP)
               - other deposits (GSEs, FMUs, foreign official deposits)
               - other liabilities and capital

Every dollar that moves into the TGA, the ON RRP, or currency comes out of
reserves, unless the Fed's assets grow at the same time. That is the whole game:
  - Treasury settles a $50bn net bill issue: buyers pay from bank deposits, the
    cash lands in the TGA, reserves fall by $50bn.
  - A money fund moves $50bn from the ON RRP into those bills: ON RRP falls
    $50bn and the TGA rises $50bn, so reserves are unchanged. This is why the
    ON RRP was a shock absorber from 2022 to 2025 and is not any more: it is
    now close to zero.
  - The Fed buys $10bn of bills (reserve management purchases): assets +$10bn,
    reserves +$10bn.
"""
import pandas as pd

# Liability items used in the decomposition (H.4.1 Wednesday levels, $bn).
FACTORS = {
    "currency": "fed_notes_wed_bn",
    "tga": "tga_wed_bn",
    "rrp_total": "rrp_wed_bn",
    "other_deposits": "other_deposits_wed_bn",
}


def decompose(weekly):
    """Reserves as assets minus the other liabilities, with a residual 'other'.

    Returns a DataFrame with assets, each factor, other_net (other liabilities,
    foreign deposits and capital, computed as the residual), reserves, and the
    reconstruction check reserves_check = assets - sum(factors) - other_net.
    """
    w = weekly.copy()
    out = pd.DataFrame(index=w.index)
    out["assets"] = w["total_assets_wed_bn"]
    for name, col in FACTORS.items():
        out[name] = w[col]
    out["reserves"] = w["reserves_wed_bn"]
    factor_sum = out[list(FACTORS)].sum(axis=1)
    # Everything else: foreign official deposits, other liabilities, capital,
    # Treasury cash holdings, minus miscellaneous assets. Small and slow-moving.
    out["other_net"] = out["assets"] - factor_sum - out["reserves"]
    out["reserves_check"] = out["assets"] - factor_sum - out["other_net"]
    return out


def reserves_from_factors(assets, currency, tga, rrp_total, other_deposits, other_net):
    """Reserves implied by the identity (all $bn)."""
    return assets - currency - tga - rrp_total - other_deposits - other_net


def change_attribution(decomp, start, end):
    """Split the change in reserves between two dates into its drivers ($bn).

    A positive number means that driver added reserves. Liabilities enter with a
    minus sign: a TGA increase of $100bn shows up as -100.
    """
    a = decomp.loc[pd.Timestamp(start)]
    b = decomp.loc[pd.Timestamp(end)]
    out = {"fed_assets": b["assets"] - a["assets"]}
    for name in list(FACTORS) + ["other_net"]:
        out[name] = -(b[name] - a[name])
    out["reserves"] = b["reserves"] - a["reserves"]
    out["sum_of_drivers"] = sum(v for k, v in out.items() if k not in ("reserves", "sum_of_drivers"))
    return pd.Series(out)
