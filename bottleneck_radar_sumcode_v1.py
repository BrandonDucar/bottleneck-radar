"""
Bottleneck Radar x SumCode SPEC V1 (extends Cycle 22 bottleneck_radar_sumcode.py).
Adds: Partner Fence (shapes/status only), S6 expected-inflow-missing (CADENCE_INFERRED),
explicit PROXY label on S4 dwell, consequence-weighted percentiles (p50/p90/p99),
UNWATCHED vs OUTMATCHED vs UNDETERMINED classification, self-monitoring heartbeat,
cold-start intake reconciliation (UNMAPPED_WORK: UNKNOWN), and clean handoff into EDE.
Pure Python standard library only ($0.00, zero external mutations).
"""

from datetime import datetime, timezone
import json
from typing import Dict, List, Optional, Tuple

from escalation_dampening_engine import (
    compute_weighted_percentiles,
    process_fires,
)


SCHEMA_VERSION = "dreamnet.bottleneck-radar-spec-v1"
PRICE_CONFIG = {
    "currency": "USD",
    "unit_price": None,
    "pricing_status": "UNPRICED_OWNER_RATIFICATION_REQUIRED",
}

THRESHOLDS = {
    "queue_dwell_warn_h": 24.0,
    "queue_dwell_crit_h": 36.0,
    "ttl_rem_crit_h": 4.0,
    "expiry_in_audit_warn": 0.25,
    "expiry_in_audit_crit": 0.50,
    "expiry_min_sample": 5,
    "dep_wait_warn_h": 12.0,
    "dep_wait_crit_h": 24.0,
    "silent_lane_warn_h": 12.0,
    "silent_lane_crit_h": 24.0,
    "closure_warn": 0.15,
    "closure_crit": 0.05,
    "closure_min_backlog": 10,
}

# Partner fence allow-list: structure/status fields ONLY, never raw content/prompts/bodies
PARTNER_ALLOWED_KEYS = frozenset({"id", "status", "assignee_lane", "created_at_utc", "expires_at_utc", "ttl_sec", "consequence_weight"})


def parse_utc_ms(ts: Optional[str]) -> Optional[int]:
    if not ts or not isinstance(ts, str):
        return None
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.astimezone(timezone.utc).timestamp() * 1000)
    except ValueError:
        return None


def adapt_partner_shapes_fenced(raw_records: List[Dict[str, object]], partner_name: str) -> Dict[str, object]:
    """
    SPEC V1 Upgrade #5 (Partner Fence): enforces shapes/status ONLY at adapter boundary;
    strips all content/prompt/payload/secret keys and counts redacted fields.
    """
    shaped: List[Dict[str, object]] = []
    stripped_fields_count = 0
    for rec in raw_records:
        clean = {}
        for k, v in rec.items():
            if k in PARTNER_ALLOWED_KEYS:
                clean[k] = v
            else:
                stripped_fields_count += 1
        clean["partner"] = partner_name
        shaped.append(clean)
    return {"partner": partner_name, "shapes_only": True, "stripped_content_fields": stripped_fields_count, "records": shaped}


def adapt_sumcode_graph(raw_sumcode: Dict[str, object]) -> List[Dict[str, object]]:
    """Adapter #1: SumCode graph -> canonical SPEC V1 nodes (partner-fenced)."""
    nodes: List[Dict[str, object]] = []
    for item in raw_sumcode.get("tasks", []):
        raw_state = str(item.get("status", "OPEN")).upper()
        state_map = {
            "QUEUED": "OPEN",
            "WAITING_REVIEW": "UNDER_AUDIT",
            "IN_REVIEW": "UNDER_AUDIT",
            "RUNNING": "IN_PROGRESS",
            "DONE": "PASS_CLOSED",
            "STALLED": "EXPIRED_UNKNOWN",
        }
        norm_state = state_map.get(raw_state, raw_state)
        nodes.append({
            "node_id": str(item["id"]),
            "source": "sumcode",
            "lane": str(item.get("assignee_lane") or "unassigned"),
            "state": norm_state,
            "stored_state": norm_state,
            "created_at_utc": item.get("created_at_utc"),
            "submitted_at_utc": item.get("review_started_at_utc") or item.get("submitted_at_utc"),
            "expires_at_utc": item.get("sla_deadline_utc") or item.get("expires_at_utc"),
            "closed_at_utc": item.get("completed_at_utc"),
            "ttl_sec": int(item.get("ttl_sec") or 86400),
            "consequence_weight": float(item.get("consequence_weight") or 1.0),
            "blocked_by_root": item.get("blocked_by_root"),
        })
    return nodes


def adapt_beadbus_records(beads: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Adapter #2: DreamNet :8092 /beads -> canonical SPEC V1 nodes."""
    nodes: List[Dict[str, object]] = []
    for b in beads:
        lane = str(b.get("owner_lane") or "unassigned")
        nodes.append({
            "node_id": str(b["bead_id"]),
            "source": "beadbus_8092",
            "lane": lane,
            "state": str(b.get("effective_state") or b.get("state") or "UNKNOWN"),
            "stored_state": str(b.get("state") or "UNKNOWN"),
            "created_at_utc": b.get("created_at_utc"),
            "submitted_at_utc": b.get("submitted_at_utc"),
            "expires_at_utc": b.get("expires_at_utc"),
            "closed_at_utc": b.get("closed_at_utc"),
            "ttl_sec": int(b.get("ttl_sec") or 86400),
            "consequence_weight": float(b.get("consequence_weight") or (2.5 if lane == "verity" else 1.5)),
            "blocked_by_root": b.get("blocked_by_root"),
        })
    return nodes


def classify_queue_failure(service_telemetry: Optional[Dict[str, object]], queue_depth: int) -> Dict[str, object]:
    """
    SPEC V1 Upgrade #9: Classifies queue stall as UNWATCHED (attention failure),
    OUTMATCHED (capacity failure), or UNDETERMINED naming missing service-side evidence.
    """
    if not service_telemetry:
        return {
            "diagnosis": "UNDETERMINED",
            "missing_evidence": ["active_graders", "heartbeat_age_s", "capacity_per_hour"],
        }
    missing = [k for k in ("active_graders", "heartbeat_age_s", "capacity_per_hour") if service_telemetry.get(k) is None]
    if missing:
        return {"diagnosis": "UNDETERMINED", "missing_evidence": missing}

    graders = int(service_telemetry["active_graders"])  # type: ignore[arg-type]
    hb_age = float(service_telemetry["heartbeat_age_s"])  # type: ignore[arg-type]
    cap_h = float(service_telemetry["capacity_per_hour"])  # type: ignore[arg-type]

    if graders <= 0 or hb_age > 3600.0:
        return {"diagnosis": "UNWATCHED", "owner_hint": "WATCHER_OR_GRADER_DISPATCH", "missing_evidence": []}
    if queue_depth > cap_h * 4.0:
        return {"diagnosis": "OUTMATCHED", "owner_hint": "CAPACITY_OR_CONCURRENCY_SCALING", "missing_evidence": []}
    return {"diagnosis": "NOMINAL_OR_MIXED", "missing_evidence": []}


def detect_expected_inflow_missing(
    inflow_specs: List[Dict[str, object]],
    now_utc: str,
) -> List[Dict[str, object]]:
    """
    SPEC V1 Upgrade #3 (S6): cadence-inferred missing inflow detector.
    Always labeled CADENCE_INFERRED with explicit sample_size.
    """
    now_ms = parse_utc_ms(now_utc)
    if now_ms is None:
        raise ValueError(f"INVALID_NOW_UTC:{now_utc}")
    fires: List[Dict[str, object]] = []
    for spec in inflow_specs:
        lane = str(spec["lane"])
        cadence_s = float(spec["expected_cadence_s"])
        sample_n = int(spec["sample_size"])
        last_ms = parse_utc_ms(spec.get("last_arrival_utc"))  # type: ignore[arg-type]
        if sample_n < 3 or last_ms is None:
            continue
        gap_s = (now_ms - last_ms) / 1000.0
        if gap_s > cadence_s * 1.5:
            fires.append({
                "fire_id": f"S6-{lane}",
                "signal": "S6_expected_inflow_missing",
                "severity": "CRITICAL" if gap_s > cadence_s * 2.5 else "WARN",
                "inference_label": "CADENCE_INFERRED",
                "sample_size": sample_n,
                "lane": lane,
                "gap_s": round(gap_s, 1),
                "expected_cadence_s": cadence_s,
                "owner_of_queue": lane,
                "next_action": f"CHECK_UPSTREAM_CRON_FOR_{lane}",
                "clock_s": int(cadence_s),
                "escalation_path": "SUPER_THREAD_FISH_JURY",
                "consequence_weight": float(spec.get("consequence_weight", 2.0)),
            })
    return fires


def evaluate_spec_v1(
    nodes: List[Dict[str, object]],
    now_utc: str,
    *,
    total_external_seen: Optional[int] = None,
    service_telemetry: Optional[Dict[str, object]] = None,
    inflow_specs: Optional[List[Dict[str, object]]] = None,
    zeta: float = 1.0,
    alert_budget_per_window: int = 3,
    quiet_hours_observed: float = 0.0,
    fp_receipts: Optional[List[Dict[str, object]]] = None,
) -> Dict[str, object]:
    """Full SPEC V1 evaluation producing raw Radar telemetry + decoupled EDE escalations."""
    now_ms = parse_utc_ms(now_utc)
    if now_ms is None:
        raise ValueError(f"INVALID_NOW_UTC:{now_utc}")

    dwell_samples: List[Tuple[float, float]] = []
    dwell_alerts: List[Dict[str, object]] = []
    total_expired = 0
    expired_in_audit = 0
    pass_closed = 0
    under_audit_live = 0
    lane_last_ms: Dict[str, int] = {}
    lane_active: Dict[str, int] = {}
    created_cnt = 0

    for n in nodes:
        c_ms = parse_utc_ms(n.get("created_at_utc"))  # type: ignore[arg-type]
        if c_ms is not None and c_ms > now_ms:
            continue
        created_cnt += 1
        lane = str(n.get("lane") or "unassigned")
        if c_ms is not None:
            lane_last_ms[lane] = max(lane_last_ms.get(lane, 0), c_ms)

        stored = str(n.get("stored_state"))
        exp_ms = parse_utc_ms(n.get("expires_at_utc"))  # type: ignore[arg-type]
        closed_ms = parse_utc_ms(n.get("closed_at_utc"))  # type: ignore[arg-type]
        weight = float(n.get("consequence_weight") or 1.0)

        if stored in ("PASS_CLOSED", "FAIL_CLOSED") and (closed_ms is None or closed_ms <= now_ms):
            eff = stored
        elif stored == "EXPIRED_UNKNOWN" or (exp_ms is not None and now_ms >= exp_ms):
            eff = "EXPIRED_UNKNOWN"
        else:
            eff = stored

        if eff == "PASS_CLOSED":
            pass_closed += 1
        elif eff == "EXPIRED_UNKNOWN":
            total_expired += 1
            if stored == "UNDER_AUDIT":
                expired_in_audit += 1
        elif eff == "UNDER_AUDIT":
            under_audit_live += 1
            anchor_ms = parse_utc_ms(n.get("submitted_at_utc")) or c_ms  # type: ignore[arg-type]
            if anchor_ms is not None:
                dwell_h = (now_ms - anchor_ms) / 3_600_000.0
                dwell_samples.append((dwell_h, weight))
                rem_h = ((exp_ms - now_ms) / 3_600_000.0) if exp_ms is not None else 999.0
                if dwell_h >= THRESHOLDS["queue_dwell_crit_h"] or rem_h < THRESHOLDS["ttl_rem_crit_h"]:
                    dwell_alerts.append({"node_id": n["node_id"], "lane": lane, "severity": "CRITICAL", "dwell_h_PROXY": round(dwell_h, 2), "rem_ttl_h": round(rem_h, 2), "weight": weight})
                elif dwell_h >= THRESHOLDS["queue_dwell_warn_h"]:
                    dwell_alerts.append({"node_id": n["node_id"], "lane": lane, "severity": "WARN", "dwell_h_PROXY": round(dwell_h, 2), "rem_ttl_h": round(rem_h, 2), "weight": weight})
        elif eff in ("OPEN", "IN_PROGRESS"):
            lane_active[lane] = lane_active.get(lane, 0) + 1

    # Upgrade #6: Consequence-weighted S4 dwell percentiles + Upgrade #4 mandatory PROXY label
    dwell_percentiles = compute_weighted_percentiles(dwell_samples)
    queue_diag = classify_queue_failure(service_telemetry, under_audit_live)

    raw_fires: List[Dict[str, object]] = []
    # S4 Dwell / S1 Queue Share
    if dwell_alerts:
        top_dwell = min(dwell_alerts, key=lambda d: float(d["rem_ttl_h"]))
        raw_fires.append({
            "fire_id": "S4-DWELL-PROXY",
            "signal": "S4_queue_dwell_PROXY",
            "metric_label": "PROXY",
            "proxy_note": "S4_DWELL_IS_PROXY_NO_TRANSITION_TIMESTAMPS",
            "severity": "CRITICAL" if any(d["severity"] == "CRITICAL" for d in dwell_alerts) else "WARN",
            "count": len(dwell_alerts),
            "rem_ttl_h": top_dwell["rem_ttl_h"],
            "queue_diagnosis": queue_diag["diagnosis"],
            "owner_of_queue": top_dwell["lane"],
            "next_action": "GRADE_OR_EXPIRE_OLDEST_UNDER_AUDIT",
            "clock_s": 3600,
            "escalation_path": "SUPER_THREAD_FISH_JURY",
            "consequence_weight": 3.0,
        })

    # S2 Expiry-in-state rate
    if total_expired >= THRESHOLDS["expiry_min_sample"]:
        rate = expired_in_audit / total_expired
        if rate >= THRESHOLDS["expiry_in_audit_warn"]:
            raw_fires.append({
                "fire_id": "S2-EXPIRY-MIX",
                "signal": "S2_expiry_in_state_rate",
                "severity": "CRITICAL" if rate >= THRESHOLDS["expiry_in_audit_crit"] else "WARN",
                "rate": round(rate, 4),
                "queue_diagnosis": queue_diag["diagnosis"],
                "owner_of_queue": "verity",
                "next_action": "DEPLOY_V182_PAUSE_TTL_IN_UNDER_AUDIT",
                "clock_s": 7200,
                "escalation_path": "SUPER_THREAD_FISH_JURY",
                "consequence_weight": 4.0,
            })

    # S5 Closure vs intake
    if created_cnt >= THRESHOLDS["closure_min_backlog"]:
        c_rate = pass_closed / created_cnt
        if c_rate < THRESHOLDS["closure_warn"]:
            raw_fires.append({
                "fire_id": "S5-CLOSURE-GAP",
                "signal": "S5_closure_rate_vs_intake",
                "severity": "CRITICAL" if c_rate < THRESHOLDS["closure_crit"] else "WARN",
                "closure_rate": round(c_rate, 4),
                "owner_of_queue": "verity",
                "next_action": "RESTORE_PASS_CLOSED_SIGNING",
                "clock_s": 7200,
                "escalation_path": "SUPER_THREAD_FISH_JURY",
                "consequence_weight": 2.5,
            })

    # S6 Expected-inflow-missing (CADENCE_INFERRED)
    if inflow_specs:
        raw_fires.extend(detect_expected_inflow_missing(inflow_specs, now_utc))

    # Upgrade #10: Self-heartbeat + Cold-start intake reconciliation
    mapped_n = len(nodes)
    if total_external_seen is not None and total_external_seen > mapped_n:
        unmapped = total_external_seen - mapped_n
        unmapped_status = f"UNMAPPED_WORK:{unmapped}"
    else:
        unmapped_status = "UNMAPPED_WORK:UNKNOWN"

    ede_result = process_fires(
        raw_fires,
        zeta=zeta,
        alert_budget_per_window=alert_budget_per_window,
        quiet_hours_observed=quiet_hours_observed,
        fp_receipts=fp_receipts,
        now_utc=now_utc,
    )

    receipt = {
        "schema_version": SCHEMA_VERSION,
        "now_utc": now_utc,
        "price_config": PRICE_CONFIG,
        "heartbeat": {"radar_alive": True, "heartbeat_utc": now_utc},
        "intake_reconciliation": {
            "mapped_nodes": mapped_n,
            "total_external_seen": total_external_seen,
            "status": unmapped_status,
        },
        "s4_dwell_PROXY_percentiles": {"label": "PROXY", **dwell_percentiles},
        "queue_diagnosis": queue_diag,
        "counts": {
            "intake": created_cnt,
            "pass_closed": pass_closed,
            "under_audit_live": under_audit_live,
            "total_expired": total_expired,
            "expired_in_audit": expired_in_audit,
        },
        "raw_fires": raw_fires,
        "ede_output": ede_result,
    }
    json.dumps(receipt, allow_nan=False)
    return receipt
