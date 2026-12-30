import unittest

from bottleneck_radar_sumcode_v1 import (
    adapt_beadbus_records,
    adapt_partner_shapes_fenced,
    adapt_sumcode_graph,
    classify_queue_failure,
    detect_expected_inflow_missing,
    evaluate_spec_v1,
)
from escalation_dampening_engine import (
    compute_damped_cooldown_s,
    compute_weighted_percentiles,
    process_fires,
    record_false_positive_receipt,
    validate_firing_contract,
)


class TestBottleneckRadarSpecV1AndEde(unittest.TestCase):
    def test_01_partner_fence_strips_content_and_keeps_shapes_only(self):
        fenced = adapt_partner_shapes_fenced(
            [{
                "id": "P-1",
                "status": "WAITING_REVIEW",
                "assignee_lane": "partner-a",
                "prompt_body": "SECRET_CLIENT_PAYLOAD",
                "raw_message": "DO_NOT_LEAK",
            }],
            partner_name="partner-a",
        )
        self.assertTrue(fenced["shapes_only"])
        self.assertEqual(fenced["stripped_content_fields"], 2)
        self.assertNotIn("prompt_body", fenced["records"][0])
        self.assertNotIn("raw_message", fenced["records"][0])

    def test_02_firing_contract_rejects_ownerless_alert(self):
        ok, errs = validate_firing_contract({"fire_id": "F-1", "signal": "S2", "severity": "CRITICAL", "clock_s": 60})
        self.assertFalse(ok)
        self.assertIn("MISSING_CONTRACT_FIELD:owner_of_queue", errs)
        self.assertIn("MISSING_CONTRACT_FIELD:next_action", errs)

    def test_03_consequence_weighted_percentiles_shift_toward_high_weight_beads(self):
        pct = compute_weighted_percentiles([(2.0, 1.0), (4.0, 1.0), (30.0, 8.0)])
        self.assertEqual(pct["p50"], 30.0)
        self.assertEqual(pct["p90"], 30.0)

    def test_04_s6_cadence_inferred_missing_inflow_and_sample_size_guard(self):
        fires = detect_expected_inflow_missing(
            [
                {"lane": "pounce-hourly", "expected_cadence_s": 3600.0, "sample_size": 12, "last_arrival_utc": "2026-12-30T00:00:00Z"},
                {"lane": "tiny-sample", "expected_cadence_s": 3600.0, "sample_size": 2, "last_arrival_utc": "2026-12-30T00:00:00Z"},
            ],
            "2026-12-30T02:45:00Z",
        )
        self.assertEqual(len(fires), 1)
        self.assertEqual(fires[0]["inference_label"], "CADENCE_INFERRED")
        self.assertEqual(fires[0]["sample_size"], 12)

    def test_05_unwatched_vs_outmatched_vs_undetermined_classification(self):
        self.assertEqual(classify_queue_failure(None, 10)["diagnosis"], "UNDETERMINED")
        self.assertEqual(
            classify_queue_failure({"active_graders": 0, "heartbeat_age_s": 7200.0, "capacity_per_hour": 5.0}, 10)["diagnosis"],
            "UNWATCHED",
        )
        self.assertEqual(
            classify_queue_failure({"active_graders": 2, "heartbeat_age_s": 10.0, "capacity_per_hour": 1.0}, 20)["diagnosis"],
            "OUTMATCHED",
        )

    def test_06_ede_enforces_budget_digest_and_starvation_warning(self):
        fires = [
            {"fire_id": f"HI-{i}", "signal": "S2", "severity": "CRITICAL", "owner_of_queue": "verity", "next_action": "grade", "clock_s": 300, "escalation_path": "SUPER_THREAD_FISH_JURY", "consequence_weight": 5.0, "rem_ttl_h": 12.0}
            for i in range(3)
        ] + [
            {"fire_id": "LOW-DYING", "signal": "S4", "severity": "WARN", "owner_of_queue": "thread-c", "next_action": "grade", "clock_s": 300, "escalation_path": "SUPER_THREAD_FISH_JURY", "consequence_weight": 1.0, "rem_ttl_h": 0.8}
        ]
        res = process_fires(fires, zeta=0.2, alert_budget_per_window=3, quiet_hours_observed=24.0)
        self.assertEqual(res["proof_status"], "UNPROVEN_IN_QUIET")
        self.assertEqual(len(res["immediate_escalations"]), 3)
        self.assertEqual(res["digest_receipt"]["overflow_count"], 1)
        self.assertEqual(res["digest_receipt"]["starvation_warnings"][0]["fire_id"], "LOW-DYING")
        self.assertGreater(res["damping_policy"]["enforced_cooldown_s"], 900.0)

    def test_07_ede_fp_receipts_and_quiet_proof_transition(self):
        fp = record_false_positive_receipt("F-9", "S6", "thread-c", "cron_maintenance", "2026-12-30T02:00:00Z")
        res = process_fires([], zeta=1.2, quiet_hours_observed=170.0, fp_receipts=[fp], total_historical_fires=20)
        self.assertEqual(res["proof_status"], "QUIET_MODE_PROVEN")
        self.assertAlmostEqual(res["false_positive_metrics"]["fp_rate"], 0.05, places=4)
        self.assertEqual(len(fp["receipt_sha256"]), 64)

    def test_08_spec_v1_full_pipeline_proxy_label_and_intake_reconciliation(self):
        raw = [
            {"bead_id": f"ua-{i}", "state": "UNDER_AUDIT", "owner_lane": "verity", "created_at_utc": "2026-12-28T00:00:00Z", "expires_at_utc": "2026-12-30T02:50:00Z"}
            for i in range(6)
        ] + [
            {"bead_id": f"ex-{i}", "state": "UNDER_AUDIT", "owner_lane": "verity", "created_at_utc": "2026-12-24T00:00:00Z", "expires_at_utc": "2026-12-24T03:00:00Z"}
            for i in range(6)
        ]
        nodes = adapt_beadbus_records(raw) + adapt_sumcode_graph({"tasks": []})
        rec = evaluate_spec_v1(
            nodes,
            "2026-12-30T02:10:00Z",
            total_external_seen=15,
            service_telemetry={"active_graders": 0, "heartbeat_age_s": 9000.0, "capacity_per_hour": 4.0},
            inflow_specs=[{"lane": "pounce", "expected_cadence_s": 3600.0, "sample_size": 8, "last_arrival_utc": "2026-12-29T23:00:00Z"}],
            zeta=0.25,
        )
        self.assertEqual(rec["s4_dwell_PROXY_percentiles"]["label"], "PROXY")
        self.assertEqual(rec["intake_reconciliation"]["status"], "UNMAPPED_WORK:3")
        self.assertEqual(rec["queue_diagnosis"]["diagnosis"], "UNWATCHED")
        self.assertIsNone(rec["price_config"]["unit_price"])
        self.assertEqual(compute_damped_cooldown_s(0.25)["enforced_cooldown_s"], 3600.0)


if __name__ == "__main__":
    unittest.main()
