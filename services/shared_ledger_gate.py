"""Validate the persisted native calibration receipt; never activate six pools.

Matches the tolerance equations in core/ecobalance.gd:six_pool_gate.
This checks the committed receipt and its ledger-derived tolerances, not
a fresh engine execution or an attestation of scientific model validity.
"""
import math

COMPONENTS=("digest","gut","mineral","stock","detritus","five")
BODY_ERRORS=("bodyResidual","transferMismatch","unclassifiedGrowth","unclassifiedShrinkage","unclassifiedDeath")

def finite(value):
    if type(value) not in (int,float) or not -1e15<=value<=1e15 or not math.isfinite(value):
        raise ValueError("shared ledger nonfinite or out of bounds")
    return float(value)

def nonnegative(value):
    n=finite(value)
    if n<0: raise ValueError("shared ledger negative counter")
    return n

def same(a,b):
    if not math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-8):
        raise ValueError("shared ledger receipt mismatch")

def require_calibration(balance):
    try:
        g=balance["sixPoolGate"]
        m=balance["materialLedger"];r=balance["resourceLedger"];b=balance["bodyShadow"]
        if g["mode"]!="parallel_calibration" or g["passed"] is not True:
            raise ValueError("shared ledger calibration not passed")
        opening,current=nonnegative(g["opening"]),nonnegative(g["current"])
        incoming,outgoing=finite(g["input"]),finite(g["output"])
        tolerance=max(.005,max(abs(incoming),abs(outgoing))*1e-8)
        same(finite(g["tolerance"]),tolerance)
        if min(incoming,outgoing)<-tolerance:
            raise ValueError("shared ledger negative flux")
        residual=finite(g["residual"])
        same(residual,current-(opening+incoming-outgoing))
        if abs(residual)>tolerance: raise ValueError("shared ledger six-pool residual")
        body_in=sum(nonnegative(b[k]) for k in ("founders","births","growth","immigration"))
        body_out=sum(nonnegative(b[k]) for k in ("shrinkage","deaths","removals","emigration"))
        body_tol=max(.002,max(body_in,body_out)*1e-8)
        same(finite(g["bodyTolerance"]),body_tol)
        body_res=nonnegative(balance["bodyShadowCurrent"])-(nonnegative(b["opening"])+body_in-body_out)
        same(finite(g["bodyResidual"]),body_res)
        same(nonnegative(g["explicitDeathExport"]),nonnegative(b["explicitDeathExport"]))
        for k in BODY_ERRORS:
            if abs(finite(g[k]))>min(body_tol,tolerance):
                raise ValueError("shared ledger body residual")
        limits={k:max(.002,nonnegative(m[k+"In"])*1e-8) for k in ("digest","gut","mineral")}
        pool_tol=max(limits.values())
        same(finite(g["poolTolerance"]),pool_tol)
        limits.update(stock=max(.001,nonnegative(r["stockAdded"])*1e-8),
                      detritus=max(.001,nonnegative(r["detritusAdded"])*1e-8),
                      five=max(.005,nonnegative(m["externalInput"])*1e-8))
        checks=g["poolChecks"]
        if set(checks)!=set(COMPONENTS): raise ValueError("shared ledger component schema")
        for k in COMPONENTS:
            row=checks[k]
            if set(row)!={"residual","tolerance"}: raise ValueError("shared ledger component schema")
            same(finite(row["tolerance"]),limits[k])
            if abs(finite(row["residual"]))>min(limits[k],tolerance):
                raise ValueError("shared ledger component residual")
        same(nonnegative(g["poolMaxResidual"]),max(abs(finite(checks[k]["residual"])) for k in ("digest","gut","mineral")))
        for field,key in (("stockResidual","stock"),("detritusResidual","detritus"),("fiveResidual","five")):
            same(finite(g[field]),finite(checks[key]["residual"]))
    except (KeyError,TypeError,AttributeError,OverflowError) as exc:
        raise ValueError("shared ledger calibration evidence missing or invalid") from exc
    return "five-parallel-six-calibration"


def require_inventory(data):
    """Recompute the actual saved five/six-pool arithmetic at admission.

    The six-pool model remains a diagnostic; this is not an engine switch.
    A previously passed receipt is insufficient if inventory changed.
    """
    from .world_migration import validate_body_index
    try:
        balance=data["balance"]
        require_calibration(balance)
        g=balance["sixPoolGate"];m=balance["materialLedger"]
        r=balance["resourceLedger"];b=balance["bodyShadow"]
        index=validate_body_index(data)
        if index is None: raise ValueError("shared ledger structural index missing")
        body=sum(nonnegative(v) for v in index.values())
        rows=data["world"]["creatures"];eco=data["ecology"]
        stocks=balance["stocks"]
        if set(stocks)!={"phyto","zoo","krill","seaweed","forage","benthos"}:
            raise ValueError("shared ledger stock inventory")
        if any(not 0<=nonnegative(v)<=1000 for v in stocks.values()):
            raise ValueError("shared ledger stock capacity")
        nutrients=nonnegative(eco["nutrients"])
        if nutrients>100: raise ValueError("shared ledger mineral capacity")
        amounts={"digest":sum(nonnegative(c.get("digest_mass",0)) for c in rows),
                 "gut":sum(nonnegative(c.get("gut_waste",0)) for c in rows),
                 "mineral":nutrients/.014,
                 "stock":sum(float(stocks[k]) for k in ("phyto","zoo","krill","seaweed","forage","benthos")),
                 "detritus":sum(nonnegative(row["amount"]) for row in eco["detritus"])}
        five_total=sum(amounts.values())
        amounts["five"]=five_total
        expected={k:nonnegative(m[k+"Opening"])+nonnegative(m[k+"In"])-nonnegative(m[k+"Out"])
                  for k in ("digest","gut","mineral")}
        expected["stock"]=nonnegative(r["stockOpening"])+nonnegative(r["stockAdded"])-nonnegative(r["stockRemoved"])
        expected["detritus"]=nonnegative(r["detritusOpening"])+nonnegative(r["detritusAdded"])-sum(nonnegative(r[k]) for k in ("detritusScavenged","detritusMineralized","detritusOverflow"))-nonnegative(r.get("detritusExported",0))
        expected["five"]=nonnegative(m["totalOpening"])+nonnegative(m["externalInput"])-nonnegative(m["externalOutput"])
        for k in COMPONENTS:
            actual_res=amounts[k]-expected[k]
            receipt=g["poolChecks"][k]
            if abs(actual_res)>min(receipt["tolerance"],g["tolerance"]):
                raise ValueError("shared ledger inventory residual "+k)
            same(actual_res,finite(receipt["residual"]))
        # Same external-boundary equations as six_pool_gate in ecobalance.gd;
        # never include the unclassified growth/shrink/death residual as flux.
        growth=nonnegative(b["births"])+nonnegative(b["growth"])-sum(nonnegative(b[k]) for k in ("digestFunding","parentTransfer","unfundedBirth"))
        shrink=nonnegative(b["shrinkage"])-nonnegative(b["parentTransfer"])-nonnegative(b["recycledShrinkage"])
        death=nonnegative(b["deaths"])-nonnegative(b["predationTransfer"])-nonnegative(b["carcassTransfer"])-nonnegative(b["explicitDeathExport"])
        transfer=nonnegative(m["bodyInput"])-sum(nonnegative(b[k]) for k in ("predationTransfer","carcassTransfer","recycledShrinkage"))
        for key,actual in (("unclassifiedGrowth",growth),("unclassifiedShrinkage",shrink),("unclassifiedDeath",death),("transferMismatch",transfer)):
            same(actual,finite(g[key]))
            if abs(actual)>min(g["bodyTolerance"],g["tolerance"]):
                raise ValueError("shared ledger unclassified inventory flux")
        incoming=nonnegative(m["externalInput"])-sum(nonnegative(b[k]) for k in ("predationTransfer","carcassTransfer","recycledShrinkage"))+sum(nonnegative(b[k]) for k in ("founders","immigration","unfundedBirth"))
        outgoing=nonnegative(m["externalOutput"])-nonnegative(b["digestFunding"])+sum(nonnegative(b[k]) for k in ("removals","emigration","explicitDeathExport"))
        for key,actual in (("opening",nonnegative(m["totalOpening"])+nonnegative(b["opening"])),("input",incoming),("output",outgoing),("current",five_total+body)):
            same(actual,finite(g[key]))
        residual=five_total+body-(nonnegative(m["totalOpening"])+nonnegative(b["opening"])+incoming-outgoing)
        same(residual,finite(g["residual"]))
        if abs(residual)>g["tolerance"]:
            raise ValueError("shared ledger six-pool inventory residual")
    except (KeyError,TypeError,AttributeError,OverflowError) as exc:
        raise ValueError("shared ledger inventory evidence missing or invalid") from exc
    return "five-parallel-six-calibration"
