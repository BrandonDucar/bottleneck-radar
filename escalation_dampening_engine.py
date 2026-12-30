"""
Escalation Dampening Engine (EDE) - SPEC V1 Section 2A (Standalone Policy Module).
Decoupled fire-in / escalation-out interface: never tangled into Radar adapters.
Enforces firing contracts, consequence-weighted ranking, Pillar 26 zeta damping,
capped alert budgets + receipted digests, signed FP receipts, and muted-mode gating.
Pure Python standard library only ($0.00, zero external mutations).
"""

import hashlib
import json
import math
from typing import Dict, List, Optional, Tuple


SCHEMA_VERSION = "dreamnet.escalation-dampening-engine.v1"
PRICE_CONFIG = {
    "currency": "USD",
    "unit_price": None,
    "pricing_status": "UNPRICED_OWNER_RATIFICATION_REQUIRED",
}


def _assert_finite(val: object, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
        raise ValueError(f"NON_FINITE_OR_BOOL:{name}")
    return float(val)


def compute_weighted_percentiles(
    items: List[Tuple[float, float]],
    percentiles: Tuple[float, ...] = (0.50, 0.90, 0.99),
) -> Dict[str, Optional[float]]:
    """
    Computes consequence-weighted dwell percentiles (p50/p90/p99).
    items: list of (value, positive_consequence_weight).
    """
    clean: List[Tuple[float, float]] = []
    for val, w in items:
        v = _assert_finite(val, "dwell_value")
        wt = _assert_finite(w, "consequence_weight")
        if wt <= 0.0:
            raise ValueError("CONSEQUENCE_WEIGHT_MUST_BE_POSITIVE")
        clean.append((v, wt))
    if not clean:
        return {"p50": None, "p90": None, "p99": None, "total_weight": 0.0}

    clean.sort(key=lambda pair: pair[0])
    total_w = sum(w for _, w in clean)
    out: Dict[str, Optional[float]] = {"total_weight": round(total_w, 4)}
    for p in percentiles:
        target = p * total_w
        cum = 0.0
        chosen = clean[-1][0]
        for val, wt in clean:
            cum += wt
            if cum >= target - 1e-12:
                chosen = val
                break
        label = f"p{int(round(p * 100))}"
        out[label] = round(chosen, 3)
    return out


def validate_firing_contract(fire: Dict[str, object]) -> Tuple[bool, List[str]]:
    """
    SPEC V1 Firing Contract: every fire must declare owner_of_queue,
    next_action, clock_s (>0), and escalation_path. Ownerless alert = defect.
    """
    errs: List[str] = []
    for field in ("fire_id", "signal", "severity", "owner_of_queue", "next_action", "escalation_path"):
        val = fire.get(field)
        if not isinstance(val, str) or not val.strip():
            errs.append(f"MISSING_CONTRACT_FIELD:{field}")
    try:
        clk = _assert_finite(fire.get("clock_s"), "clock_s")
        if clk <= 0.0:
            errs.append("INVALID_CLOCK_S_NON_POSITIVE")
    except ValueError as exc:
        errs.append(str(exc))
    return len(errs) == 0, errs


def compute_damped_cooldown_s(
    zeta: float,
    base_cooldown_s: float = 900.0,
) -> Dict[str, object]:
    """
    Links Pillar 26 analyzer -> EDE enforcement:
    Analyzer fits zeta; EDE enforces damped cooldown >= base_cooldown_s / zeta
    when under-damped (zeta < 1.0) so retry gain never resonates > 1.0.
    """
    z = _assert_finite(zeta, "zeta")
    base = _assert_finite(base_cooldown_s, "base_cooldown_s")
    if z <= 0.0 or base <= 0.0:
        raise ValueError("ZETA_AND_COOLDOWN_MUST_BE_POSITIVE")
    scale = 1.0 / min(z, 1.0)
    enforced = round(base * scale, 2)
    return {
        "zeta": z,
        "damping_regime": "DAMPED_STABLE" if z >= 1.0 else "UNDERDAMPED_CLAMPED",
        "enforced_cooldown_s": enforced,
        "escalation_gain_capped": True,
    }


def record_false_positive_receipt(
    fire_id: str,
    signal: str,
    owner: str,
    reason: str,
    recorded_utc: str,
) -> Dict[str, object]:
    """Emits signed SHA-256 receipt for every false-positive alarm."""
    body = {
        "schema_version": "dreamnet.ede-fp-receipt.v1",
        "fire_id": str(fire_id),
        "signal": str(signal),
        "owner": str(owner),
        "reason": str(reason),
        "recorded_utc": str(recorded_utc),
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    body["receipt_sha256"] = hashlib.sha256(canonical).hexdigest()
    return body


def process_fires(
    raw_fires: List[Dict[str, object]],
    *,
    zeta: float = 1.0,
    base_cooldown_s: float = 900.0,
    alert_budget_per_window: int = 3,
    quiet_hours_observed: float = 0.0,
    required_quiet_hours: float = 168.0,
    fp_receipts: Optional[List[Dict[str, object]]] = None,
    total_historical_fires: int = 0,
    now_utc: str = "2026-12-30T02:10:00Z",
) -> Dict[str, object]:
    """
    Standalone fire-in / escalation-out EDE pipeline:
    1) Validates firing contract (ownerless alerts rejected explicitly).
    2) Applies Pillar 26 zeta damping cooldown.
    3) Ranks valid fires by consequence_weight * severity_score.
    4) Enforces <= alert_budget_per_window immediate CRUCIAL fires; overflows into signed digest.
    5) Tags muted-mode status (UNPROVEN_IN_QUIET until >= 7 days quiet ledger passes).
    6) Computes and publishes FP rate from signed FP receipts.
    """
    if alert_budget_per_window < 1:
        raise ValueError("ALERT_BUDGET_MUST_BE_GE_1")
    qh = _assert_finite(quiet_hours_observed, "quiet_hours_observed")
    rqh = _assert_finite(required_quiet_hours, "required_quiet_hours")
    muted_proven = qh >= rqh
    proof_label = "QUIET_MODE_PROVEN" if muted_proven else "UNPROVEN_IN_QUIET"

    damping = compute_damped_cooldown_s(zeta, base_cooldown_s)
    sev_mult = {"CRITICAL": 3.0, "WARN": 1.5, "INFO": 0.5}

    valid_fires: List[Dict[str, object]] = []
    contract_defects: List[Dict[str, object]] = []
    for f in raw_fires:
        ok, errs = validate_firing_contract(f)
        if not ok:
            contract_defects.append({"fire_id": f.get("fire_id", "unknown"), "defects": errs})
            continue
        cw = _assert_finite(f.get("consequence_weight", 1.0), "consequence_weight")
        mult = sev_mult.get(str(f.get("severity", "WARN")).upper(), 1.0)
        enriched = dict(f)
        enriched["consequence_weight"] = cw
        enriched["priority_score"] = round(cw * mult, 4)
        enriched["cooldown_s"] = damping["enforced_cooldown_s"]
        enriched["proof_status"] = proof_label
        valid_fires.append(enriched)

    valid_fires.sort(
        key=lambda x: (-float(x["priority_score"]), float(x.get("rem_ttl_h", 9999.0)), str(x["fire_id"]))
    )

    immediate_escalations = valid_fires[:alert_budget_per_window]
    digest_overflow = valid_fires[alert_budget_per_window:]

    # Track starvation risk: warn if any overflow fire has rem_ttl_h < 4.0h
    starvation_warnings = [
        {
            "fire_id": d["fire_id"],
            "rem_ttl_h": d.get("rem_ttl_h"),
            "risk": "DIGEST_STARVATION_NEAR_EXPIRY",
        }
        for d in digest_overflow
        if isinstance(d.get("rem_ttl_h"), (int, float)) and float(d["rem_ttl_h"]) < 4.0
    ]

    digest_receipt = None
    if digest_overflow:
        digest_body = {
            "now_utc": now_utc,
            "overflow_count": len(digest_overflow),
            "fire_ids": [d["fire_id"] for d in digest_overflow],
            "proof_status": proof_label,
        }
        digest_sha = hashlib.sha256(
            json.dumps(digest_body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        digest_receipt = {
            "digest_sha256": digest_sha,
            "overflow_count": len(digest_overflow),
            "items": digest_overflow,
            "starvation_warnings": starvation_warnings,
        }

    fp_list = list(fp_receipts or [])
    denom = max(1, int(total_historical_fires) + len(valid_fires))
    fp_rate = round(len(fp_list) / denom, 5)

    out = {
        "schema_version": SCHEMA_VERSION,
        "now_utc": now_utc,
        "price_config": PRICE_CONFIG,
        "proof_status": proof_label,
        "quiet_hours_observed": qh,
        "required_quiet_hours": rqh,
        "damping_policy": damping,
        "alert_budget_per_window": alert_budget_per_window,
        "immediate_escalations": immediate_escalations,
        "digest_receipt": digest_receipt,
        "contract_defects": contract_defects,
        "false_positive_metrics": {
            "fp_count": len(fp_list),
            "total_fires_denominator": denom,
            "fp_rate": fp_rate,
            "receipts": fp_list,
        },
    }
    json.dumps(out, allow_nan=False)
    return out
