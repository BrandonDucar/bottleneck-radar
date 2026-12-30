import unittest

from bottleneck_radar_sumcode import (
    adapt_beadbus_records,
    adapt_sumcode_graph,
    evaluate_radar_signals,
    find_first_disease_firing,
)


class TestBottleneckRadarSumcode(unittest.TestCase):
    def test_01_sumcode_and_beadbus_adapters_share_canonical_contract(self):
        sc = adapt_sumcode_graph({
            "tasks": [{"id": "SC-1", "status": "WAITING_REVIEW", "assignee_lane": "thread-c", "created_at_utc": "2026-12-29T00:00:00Z", "expires_at_utc": "2026-12-30T00:00:00Z"}]
        })
        bb = adapt_beadbus_records([{
            "bead_id": "BB-1", "state": "UNDER_AUDIT", "effective_state": "UNDER_AUDIT", "owner_lane": "thread-c", "created_at_utc": "2026-12-29T00:00:00Z", "expires_at_utc": "2026-12-30T00:00:00Z"
        }])
        self.assertEqual(sc[0]["state"], bb[0]["state"])
        self.assertEqual(sc[0]["lane"], bb[0]["lane"])

    def test_02_queue_dwell_fires_warn_and_critical_on_imminent_ttl(self):
        nodes = adapt_beadbus_records([{
            "bead_id": "B-DWELL", "state": "UNDER_AUDIT", "owner_lane": "thread-c",
            "created_at_utc": "2026-12-29T00:00:00Z", "expires_at_utc": "2026-12-30T00:00:00Z",
        }])
        warn_rec = evaluate_radar_signals(nodes, "2026-12-29T19:00:00Z")
        self.assertEqual(warn_rec["alerts"][0]["signal"], "queue_dwell_time")
        self.assertEqual(warn_rec["alerts"][0]["severity"], "WARN")
        crit_rec = evaluate_radar_signals(nodes, "2026-12-29T21:30:00Z")
        self.assertEqual(crit_rec["alerts"][0]["severity"], "CRITICAL")

    def test_03_expiry_in_state_rate_catches_under_audit_disease(self):
        raw = [
            {"bead_id": f"ua-{i}", "state": "UNDER_AUDIT", "owner_lane": "b", "created_at_utc": "2026-12-24T00:00:00Z", "expires_at_utc": "2026-12-24T03:00:00Z"}
            for i in range(4)
        ] + [
            {"bead_id": f"op-{i}", "state": "OPEN", "owner_lane": "d", "created_at_utc": "2026-12-24T00:00:00Z", "expires_at_utc": "2026-12-24T03:00:00Z"}
            for i in range(2)
        ]
        nodes = adapt_beadbus_records(raw)
        rec = evaluate_radar_signals(nodes, "2026-12-24T04:00:00Z")
        sigs = {a["signal"]: a for a in rec["alerts"]}
        self.assertEqual(sigs["expiry_in_state_rate"]["severity"], "CRITICAL")
        self.assertAlmostEqual(sigs["expiry_in_state_rate"]["rate"], 4 / 6, places=3)

    def test_04_dependency_wait_and_silent_lane_fire_cleanly(self):
        sc = adapt_sumcode_graph({
            "tasks": [
                {"id": "T-1", "status": "OPEN", "assignee_lane": "thread-a", "created_at_utc": "2026-12-28T00:00:00Z", "expires_at_utc": "2026-12-31T00:00:00Z", "blocked_by_root": "brandon1_v181"},
                {"id": "T-2", "status": "IN_PROGRESS", "assignee_lane": "thread-a", "created_at_utc": "2026-12-28T00:00:00Z", "expires_at_utc": "2026-12-31T00:00:00Z", "blocked_by_root": "brandon1_v181"},
            ]
        })
        rec = evaluate_radar_signals(sc, "2026-12-29T02:00:00Z")
        sig_names = {a["signal"] for a in rec["alerts"]}
        self.assertIn("dependency_wait", sig_names)
        self.assertIn("silent_lane", sig_names)

    def test_05_closure_rate_vs_intake_discriminates_healthy_vs_stalled(self):
        stalled = adapt_beadbus_records([
            {"bead_id": f"s-{i}", "state": "OPEN", "owner_lane": "c", "created_at_utc": "2026-12-29T00:00:00Z", "expires_at_utc": "2026-12-31T00:00:00Z"}
            for i in range(12)
        ])
        rec_bad = evaluate_radar_signals(stalled, "2026-12-29T02:00:00Z")
        self.assertTrue(any(a["signal"] == "closure_rate_vs_intake" and a["severity"] == "CRITICAL" for a in rec_bad["alerts"]))

        healthy = adapt_beadbus_records([
            {"bead_id": f"h-{i}", "state": "PASS_CLOSED", "owner_lane": "c", "created_at_utc": "2026-12-29T00:00:00Z", "closed_at_utc": "2026-12-29T01:00:00Z"}
            for i in range(12)
        ])
        rec_ok = evaluate_radar_signals(healthy, "2026-12-29T02:00:00Z")
        self.assertEqual(rec_ok["alerts"], [])

    def test_06_historical_replay_fires_on_first_audit_expiry_hour(self):
        nodes = adapt_beadbus_records([
            {"bead_id": "b1", "state": "UNDER_AUDIT", "owner_lane": "b", "created_at_utc": "2026-12-24T02:00:00Z", "expires_at_utc": "2026-12-24T03:00:00Z"},
            {"bead_id": "b2", "state": "UNDER_AUDIT", "owner_lane": "b", "created_at_utc": "2026-12-24T02:00:00Z", "expires_at_utc": "2026-12-24T03:00:00Z"},
            {"bead_id": "b3", "state": "UNDER_AUDIT", "owner_lane": "b", "created_at_utc": "2026-12-24T02:00:00Z", "expires_at_utc": "2026-12-24T03:00:00Z"},
            {"bead_id": "o1", "state": "OPEN", "owner_lane": "d", "created_at_utc": "2026-12-24T01:00:00Z", "expires_at_utc": "2026-12-24T02:00:00Z"},
            {"bead_id": "o2", "state": "OPEN", "owner_lane": "d", "created_at_utc": "2026-12-24T01:00:00Z", "expires_at_utc": "2026-12-24T02:00:00Z"},
        ])
        res = find_first_disease_firing(nodes)
        self.assertIsNotNone(res)
        self.assertEqual(res["first_fired_utc"], "2026-12-24T03:00:00Z")

    def test_07_pricing_remains_null_owner_ratification_required(self):
        rec = evaluate_radar_signals([], "2026-12-30T01:00:00Z")
        self.assertIsNone(rec["price_config"]["unit_price"])
        self.assertEqual(rec["price_config"]["pricing_status"], "UNPRICED_OWNER_RATIFICATION_REQUIRED")

    def test_08_invalid_now_utc_fails_closed(self):
        with self.assertRaises(ValueError):
            evaluate_radar_signals([], "not-a-timestamp")


if __name__ == "__main__":
    unittest.main()
