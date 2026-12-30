"""
Bottleneck Radar x SumCode: Read-Only Flow Bottleneck Spec, Dual Adapters & History Replay.
Pure Python standard library only ($0.00, zero external mutations).
"""

from datetime import datetime, timedelta, timezone
import json
from typing import Dict, List, Optional


SCHEMA_VERSION = "dreamnet.bottleneck-radar-sumcode.v1"
PRICE_CONFIG = {"currency": "USD", "unit_price": None, "pricing_status": "UNPRICED_OWNER_RATIFICATION_REQUIRED"}

THRESHOLDS = {
    "queue_dwell_warn_h": 24.0,
    "queue_dwell_crit_h": 36.0,
    "ttl_frac_warn": 0.75,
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


def adapt_sumcode_graph(raw_sumcode: Dict[str, object]) -> List[Dict[str, object]]:
    """
    Replaceable Adapter #1: Converts SumCode workspace/project/workflow/pipeline nodes
    into canonical Radar nodes without taking ownership of the SumCode store.
    """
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
            "deps": list(item.get("depends_on") or []),
            "blocked_by_root": item.get("blocked_by_root"),
        })
    return nodes


def adapt_beadbus_records(beads: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """
    Replaceable Adapter #2: Converts DreamNet :8092 /beads JSON into canonical Radar nodes.
    """
    nodes: List[Dict[str, object]] = []
    for b in beads:
        nodes.append({
            "node_id": str(b["bead_id"]),
            "source": "beadbus_8092",
            "lane": str(b.get("owner_lane") or "unassigned"),
            "state": str(b.get("effective_state") or b.get("state") or "UNKNOWN"),
            "stored_state": str(b.get("state") or "UNKNOWN"),
            "created_at_utc": b.get("created_at_utc"),
            "submitted_at_utc": b.get("submitted_at_utc"),
            "expires_at_utc": b.get("expires_at_utc"),
            "closed_at_utc": b.get("closed_at_utc"),
            "ttl_sec": int(b.get("ttl_sec") or 86400),
            "deps": list(b.get("deps") or []),
            "blocked_by_root": b.get("blocked_by_root"),
        })
    return nodes


def evaluate_radar_signals(nodes: List[Dict[str, object]], now_utc: str) -> Dict[str, object]:
    """Read-only AUTO evaluation across all 5 Radar signals with explicit thresholds."""
    now_ms = parse_utc_ms(now_utc)
    if now_ms is None:
        raise ValueError(f"INVALID_NOW_UTC:{now_utc}")

    alerts: List[Dict[str, object]] = []
    total_expired = 0
    expired_in_audit = 0
    pass_closed = 0
    under_audit_live = 0
    dwell_alerts: List[Dict[str, object]] = []
    dep_counts: Dict[str, List[float]] = {}
    lane_last_ms: Dict[str, int] = {}
    lane_active: Dict[str, int] = {}

    for n in nodes:
        c_ms = parse_utc_ms(n.get("created_at_utc"))
        if c_ms is not None and c_ms > now_ms:
            continue  # Has not been created yet in historical replay
        lane = str(n.get("lane") or "unassigned")
        if c_ms is not None:
            lane_last_ms[lane] = max(lane_last_ms.get(lane, 0), c_ms)

        stored = str(n.get("stored_state"))
        exp_ms = parse_utc_ms(n.get("expires_at_utc"))
        closed_ms = parse_utc_ms(n.get("closed_at_utc"))

        # Determine effective state at historical point now_ms
        if stored in ("PASS_CLOSED", "FAIL_CLOSED") and (closed_ms is None or closed_ms <= now_ms):
            eff = stored
        elif stored == "EXPIRED_UNKNOWN":
            eff = "EXPIRED_UNKNOWN"
        elif exp_ms is not None and now_ms >= exp_ms:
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
            anchor_ms = parse_utc_ms(n.get("submitted_at_utc")) or c_ms
            if anchor_ms is not None:
                dwell_h = (now_ms - anchor_ms) / 3_600_000.0
                ttl_s = max(1, int(n.get("ttl_sec") or 86400))
                ttl_frac = (now_ms - anchor_ms) / (ttl_s * 1000.0)
                rem_h = ((exp_ms - now_ms) / 3_600_000.0) if exp_ms is not None else 999.0
                if dwell_h >= THRESHOLDS["queue_dwell_crit_h"] or rem_h < THRESHOLDS["ttl_rem_crit_h"]:
                    dwell_alerts.append({"node_id": n["node_id"], "severity": "CRITICAL", "dwell_h": round(dwell_h, 2), "rem_ttl_h": round(rem_h, 2)})
                elif dwell_h >= THRESHOLDS["queue_dwell_warn_h"] or ttl_frac >= THRESHOLDS["ttl_frac_warn"]:
                    dwell_alerts.append({"node_id": n["node_id"], "severity": "WARN", "dwell_h": round(dwell_h, 2), "rem_ttl_h": round(rem_h, 2)})
        elif eff in ("OPEN", "IN_PROGRESS"):
            lane_active[lane] = lane_active.get(lane, 0) + 1
            if n.get("blocked_by_root") and c_ms is not None:
                root = str(n["blocked_by_root"])
                dep_counts.setdefault(root, []).append((now_ms - c_ms) / 3_600_000.0)

    # 1. queue_dwell_time
    if dwell_alerts:
        sev = "CRITICAL" if any(a["severity"] == "CRITICAL" for a in dwell_alerts) else "WARN"
        alerts.append({"signal": "queue_dwell_time", "severity": sev, "count": len(dwell_alerts), "sample": dwell_alerts[:3]})

    # 2. expiry_in_state_rate
    if total_expired >= THRESHOLDS["expiry_min_sample"]:
        rate = expired_in_audit / total_expired
        if rate >= THRESHOLDS["expiry_in_audit_crit"]:
            alerts.append({"signal": "expiry_in_state_rate", "severity": "CRITICAL", "rate": round(rate, 4), "expired_in_audit": expired_in_audit, "total_expired": total_expired})
        elif rate >= THRESHOLDS["expiry_in_audit_warn"]:
            alerts.append({"signal": "expiry_in_state_rate", "severity": "WARN", "rate": round(rate, 4), "expired_in_audit": expired_in_audit, "total_expired": total_expired})

    # 3. dependency_wait
    for root, waits in sorted(dep_counts.items()):
        max_w = max(waits)
        if len(waits) >= 2 and (max_w >= THRESHOLDS["dep_wait_crit_h"] or len(waits) >= 4 and max_w >= THRESHOLDS["dep_wait_warn_h"]):
            alerts.append({"signal": "dependency_wait", "severity": "CRITICAL", "root": root, "fanout": len(waits), "max_wait_h": round(max_w, 2)})
        elif len(waits) >= 2 and max_w >= THRESHOLDS["dep_wait_warn_h"]:
            alerts.append({"signal": "dependency_wait", "severity": "WARN", "root": root, "fanout": len(waits), "max_wait_h": round(max_w, 2)})

    # 4. silent_lane
    for lane, active_cnt in sorted(lane_active.items()):
        last_ms = lane_last_ms.get(lane)
        if active_cnt > 0 and last_ms is not None:
            sil_h = (now_ms - last_ms) / 3_600_000.0
            if sil_h >= THRESHOLDS["silent_lane_crit_h"]:
                alerts.append({"signal": "silent_lane", "severity": "CRITICAL", "lane": lane, "silence_h": round(sil_h, 2), "active": active_cnt})
            elif sil_h >= THRESHOLDS["silent_lane_warn_h"]:
                alerts.append({"signal": "silent_lane", "severity": "WARN", "lane": lane, "silence_h": round(sil_h, 2), "active": active_cnt})

    # 5. closure_rate_vs_intake
    created_cnt = sum(1 for n in nodes if (parse_utc_ms(n.get("created_at_utc")) or 0) <= now_ms)
    if created_cnt >= THRESHOLDS["closure_min_backlog"]:
        c_rate = pass_closed / created_cnt
        if c_rate < THRESHOLDS["closure_crit"]:
            alerts.append({"signal": "closure_rate_vs_intake", "severity": "CRITICAL", "closure_rate": round(c_rate, 4), "pass_closed": pass_closed, "intake": created_cnt})
        elif c_rate < THRESHOLDS["closure_warn"]:
            alerts.append({"signal": "closure_rate_vs_intake", "severity": "WARN", "closure_rate": round(c_rate, 4), "pass_closed": pass_closed, "intake": created_cnt})

    receipt = {
        "schema_version": SCHEMA_VERSION,
        "now_utc": now_utc,
        "price_config": PRICE_CONFIG,
        "counts": {
            "intake": created_cnt,
            "pass_closed": pass_closed,
            "under_audit_live": under_audit_live,
            "total_expired": total_expired,
            "expired_in_audit": expired_in_audit,
        },
        "alerts": alerts,
    }
    json.dumps(receipt, allow_nan=False)
    return receipt


def find_first_disease_firing(nodes: List[Dict[str, object]]) -> Optional[Dict[str, object]]:
    """Steps hour-by-hour from earliest intake to report the exact first CRITICAL/WARN TTL-disease firing."""
    ts_list = sorted(m for n in nodes if (m := parse_utc_ms(n.get("created_at_utc"))) is not None)
    if not ts_list:
        return None
    start_dt = datetime.fromtimestamp(ts_list[0] / 1000.0, tz=timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    end_dt = datetime.fromtimestamp(ts_list[-1] / 1000.0, tz=timezone.utc) + timedelta(hours=1)
    cur = start_dt
    while cur <= end_dt:
        iso = cur.strftime("%Y-%m-%dT%H:%M:%SZ")
        rec = evaluate_radar_signals(nodes, iso)
        crit_or_audit = [a for a in rec["alerts"] if a["signal"] == "expiry_in_state_rate"]
        if crit_or_audit:
            return {"first_fired_utc": iso, "receipt": rec}
        cur += timedelta(hours=1)
    return None
