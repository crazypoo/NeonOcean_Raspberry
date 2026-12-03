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
