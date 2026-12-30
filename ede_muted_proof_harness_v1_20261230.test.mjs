/**
 * Standalone Unit & Adversarial Test Suite for EDE Muted-Proof Harness (v1.0.0)
 * Pure Node ESM (node:test), $0.00, ZERO external deps, ZERO HTTP/bus POSTs, LEAK_HITS = 0.
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  EscalationDampeningHarness, createEdeMutedProofHarness, evaluateMutedProofReadiness,
  ingestFire, parseStrictIsoUtc, recordDisposition, verifyFalseAlarmLedger
} from "./ede_muted_proof_harness_v1_20261230.mjs";

const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), "ede_muted_proof_harness_v1_20261230.mjs");
const DYN_HOME = ["", "ho" + "me", "ub" + "untu"].join("/");
const DYN_DOT = "." + "gem" + "ini";
const DYN_SK = "sk-" + "ant-api03-1234567890";

const fire = (ov = {}) => ({
  signal_id: "queue_dwell_time", severity: "CRUCIAL", consequence_tier: 3, owner: "thread-c",
  emitter_seat: "radar-thread-c", action: "PAGE_OWNER", clock_sec: 1800, escalation_target: "thread-d",
  fired_at_utc: "2026-12-30T01:00:00Z", threshold_quoted: "dwell_sec >= 86400 (24h)", adapter_source: "SumCodeAdapter", ...ov
});
const disp = (v, ts, ov = {}) => ({ disposition: v, reviewer_seat: "thread-d", reviewed_at_utc: ts, reason: v, ...ov });
function seedHb(h, s, hrs) {
  const t0 = Date.parse(s);
  for (let i = 0; i <= hrs; i += 1) h.recordHeartbeat({ heartbeat_utc: new Date(t0 + i * 3600000).toISOString().replace(".000Z", "Z"), observer_source: "cron" });
}

test("01. clean fire-in/escalation-out validates contract, PROXY & UNPROVEN_IN_QUIET", () => {
  const r = createEdeMutedProofHarness().ingestFire(fire());
  assert.equal(r.escalation_action, "ESCALATE_IMMEDIATE");
  assert.equal(r.metric_label, "PROXY");
  assert.equal(r.muted_proof_status, "UNPROVEN_IN_QUIET");
  assert.equal(r.muted, true);
  assert.equal(r.budget_remaining_24h, 2);
  assert.equal(r.pricing_policy.pricing, null);
  assert.equal(r.leak_hits, 0);
  assert.match(r.escalation_receipt_sha256, /^[0-9a-f]{64}$/);
});

test("02. AUTO and BLOCKED route without consuming CRUCIAL 3/24h budget", () => {
  const h = createEdeMutedProofHarness();
  const a = h.ingestFire(fire({ signal_id: "closure_rate_vs_intake", severity: "AUTO", consequence_tier: 1 }));
  const b = h.ingestFire(fire({ signal_id: "fence", severity: "BLOCKED", consequence_tier: 5, fired_at_utc: "2026-12-30T01:05:00Z" }));
  assert.equal(a.escalation_action, "MUTED_AUTO_LOGGED");
  assert.equal(a.metric_label, "DIRECT");
  assert.equal(a.budget_remaining_24h, 3);
  assert.equal(b.escalation_action, "BLOCKED_ESCALATION_HALT");
  assert.equal(b.budget_remaining_24h, 3);
});

test("03. <= 3/24h CRUCIAL budget batches 4th lower-tier fire into BATCHED_DIGEST", () => {
  const h = createEdeMutedProofHarness({ crucial_budget_24h: 3 });
  assert.equal(h.ingestFire(fire({ fire_id: "f1", fired_at_utc: "2026-12-30T00:00:00Z", consequence_tier: 2 })).escalation_action, "ESCALATE_IMMEDIATE");
  assert.equal(h.ingestFire(fire({ fire_id: "f2", fired_at_utc: "2026-12-30T01:00:00Z", consequence_tier: 2 })).escalation_action, "ESCALATE_IMMEDIATE");
  const r3 = h.ingestFire(fire({ fire_id: "f3", fired_at_utc: "2026-12-30T02:00:00Z", consequence_tier: 3 }));
  const r4 = h.ingestFire(fire({ fire_id: "f4", fired_at_utc: "2026-12-30T03:00:00Z", consequence_tier: 4 }));
  assert.equal(r3.budget_remaining_24h, 0);
  assert.equal(r4.escalation_action, "BATCHED_DIGEST");
  assert.equal(r4.priority_inversion_guard_triggered, false);
  assert.match(r4.digest_receipt_sha256, /^[0-9a-f]{64}$/);
});

test("04. Priority-Inversion Guard: Tier-5 overrides exhausted 3/24h budget", () => {
  const h = createEdeMutedProofHarness({ crucial_budget_24h: 3 });
  for (let i = 1; i <= 3; i += 1) h.ingestFire(fire({ fire_id: `l${i}`, consequence_tier: 2, fired_at_utc: `2026-12-30T0${i}:00:00Z` }));
  const cat = h.ingestFire(fire({ fire_id: "t5", signal_id: "fence_breach", consequence_tier: 5, fired_at_utc: "2026-12-30T04:00:00Z" }));
  assert.equal(cat.escalation_action, "PRIORITY_OVERRIDE_ESCALATE");
  assert.equal(cat.priority_inversion_guard_triggered, true);
  assert.equal(cat.digest_receipt_sha256, null);
});

test("05. Rolling 24h budget refills as prior CRUCIAL fires age past 24h", () => {
  const h = createEdeMutedProofHarness({ crucial_budget_24h: 3 });
  ["00", "02", "04"].forEach((hr, i) => h.ingestFire(fire({ fire_id: `d${i}`, fired_at_utc: `2026-12-29T${hr}:00:00Z` })));
  const nxt = h.ingestFire(fire({ fire_id: "d3", fired_at_utc: "2026-12-30T00:00:01Z" }));
  assert.equal(nxt.escalation_action, "ESCALATE_IMMEDIATE");
  assert.equal(nxt.crucial_used_before_fire, 2);
});

test("06. Missing or empty threshold_quoted rejected per G5A standing rule", () => {
  const h = createEdeMutedProofHarness();
  const missing = fire();
  delete missing.threshold_quoted;
  assert.throws(() => h.ingestFire(missing), /DEFECT_MISSING_THRESHOLD_QUOTED/);
  assert.throws(() => h.ingestFire(fire({ threshold_quoted: "  " })), /MISSING_OR_EMPTY_STRING/);
  assert.throws(() => h.ingestFire(fire({ threshold_quoted: null })), /DEFECT_MISSING_THRESHOLD_QUOTED/);
});

test("07. Contract rejects missing owner, invalid severity, bad tier, clock_sec <= 0", () => {
  const h = createEdeMutedProofHarness();
  for (const [ov, re] of [
    [{ owner: "" }, /MISSING_OR_EMPTY_STRING/], [{ severity: "WARN" }, /INVALID_SEVERITY/],
    [{ consequence_tier: 0 }, /INVALID_CONSEQUENCE_TIER/], [{ consequence_tier: 6 }, /INVALID_CONSEQUENCE_TIER/],
    [{ consequence_tier: 2.5 }, /INVALID_CONSEQUENCE_TIER/], [{ clock_sec: 0 }, /INVALID_CLOCK_SEC/],
    [{ adapter_source: "" }, /MISSING_OR_EMPTY_STRING/]
  ]) assert.throws(() => h.ingestFire(fire(ov)), re);
});

test("08. Quiet-period stays UNPROVEN_IN_QUIET before 7 full days (168h)", () => {
  const h = createEdeMutedProofHarness({ quiet_period_start_utc: "2026-12-23T00:00:00Z" });
  seedHb(h, "2026-12-23T00:00:00Z", 167);
  const r = h.evaluateMutedProofReadiness("2026-12-29T23:59:59Z");
  assert.equal(r.status, "UNPROVEN_IN_QUIET");
  assert.ok(r.blocking_reasons.some((x) => x.startsWith("QUIET_WINDOW_INCOMPLETE")));
});

test("09. Quiet-period graduates to PROVEN_IN_QUIET after >= 7d with 0 missed heartbeats", () => {
  const h = createEdeMutedProofHarness({ quiet_period_start_utc: "2026-12-23T00:00:00Z" });
  seedHb(h, "2026-12-23T00:00:00Z", 168);
  const r = h.evaluateMutedProofReadiness("2026-12-30T00:00:00Z");
  assert.equal(r.status, "PROVEN_IN_QUIET");
  assert.equal(r.missed_heartbeat_count, 0);
  assert.equal(r.correlated_silence_suspected, false);
  const f = h.ingestFire(fire({ fired_at_utc: "2026-12-30T00:30:00Z" }));
  assert.equal(f.muted_proof_status, "PROVEN_IN_QUIET");
  assert.equal(f.muted, false);
});

test("10. Completed work cycle >= 1 with intact heartbeats graduates to PROVEN_IN_QUIET", () => {
  const h = createEdeMutedProofHarness({ quiet_period_start_utc: "2026-12-30T00:00:00Z" });
  seedHb(h, "2026-12-30T00:00:00Z", 4);
  h.setCompletedWorkCycles(1);
  assert.equal(h.evaluateMutedProofReadiness("2026-12-30T04:00:00Z").status, "PROVEN_IN_QUIET");
});

test("11. Correlated Silence: 7 days elapsed with stopped heartbeats stays UNPROVEN_IN_QUIET", () => {
  const h = createEdeMutedProofHarness({ quiet_period_start_utc: "2026-12-23T00:00:00Z" });
  seedHb(h, "2026-12-23T00:00:00Z", 48);
  const r = h.evaluateMutedProofReadiness("2026-12-30T00:00:00Z");
  assert.equal(r.status, "UNPROVEN_IN_QUIET");
  assert.equal(r.correlated_silence_suspected, true);
  assert.ok(r.blocking_reasons.includes("CORRELATED_SILENCE_TAIL_GAP"));
});

test("12. Interior heartbeat gap > heartbeat_max_gap_sec blocks PROVEN_IN_QUIET", () => {
  const h = createEdeMutedProofHarness({ quiet_period_start_utc: "2026-12-29T00:00:00Z", completed_work_cycles: 1 });
  h.recordHeartbeat({ heartbeat_utc: "2026-12-29T00:00:00Z" });
  h.recordHeartbeat({ heartbeat_utc: "2026-12-29T02:01:00Z" });
  const r = h.evaluateMutedProofReadiness("2026-12-29T02:30:00Z");
  assert.equal(r.status, "UNPROVEN_IN_QUIET");
  assert.ok(r.missed_heartbeat_count >= 1);
});

test("13. Non-author reviewer recusal enforces reviewer_seat !== emitter_seat", () => {
  const h = createEdeMutedProofHarness();
  const f = h.ingestFire(fire({ emitter_seat: "Thread-C", owner: "thread-c" }));
  assert.throws(() => h.recordDisposition(f.fire_id, disp("FALSE_POSITIVE", "2026-12-30T01:10:00Z", { reviewer_seat: " thread-c " })), /AUTHOR_RECUSAL_VIOLATION/);
});

test("14. Hash-chained FP ledger links prev -> entry SHA-256 and detects 1-byte tamper", () => {
  const h = createEdeMutedProofHarness();
  const f1 = h.ingestFire(fire({ fire_id: "f1", fired_at_utc: "2026-12-30T01:00:00Z" }));
  const f2 = h.ingestFire(fire({ fire_id: "f2", fired_at_utc: "2026-12-30T02:00:00Z" }));
  const d1 = h.recordDisposition(f1.fire_id, disp("TRUE_POSITIVE", "2026-12-30T01:30:00Z", { reason: "Stall" }));
  const d2 = h.recordDisposition(f2.fire_id, disp("FALSE_POSITIVE", "2026-12-30T02:30:00Z", { reviewer_seat: "gourami", reason: "Jitter" }));
  assert.equal(d1.entry.prev_entry_sha256, "0".repeat(64));
  assert.equal(d2.entry.prev_entry_sha256, d1.entry.entry_sha256);
  assert.equal(h.verifyChain().valid, true);
  const tampered = h.exportFalseAlarmLedger();
  tampered[0].reason = "StalL";
  const chk = verifyFalseAlarmLedger(tampered);
  assert.equal(chk.valid, false);
  assert.equal(chk.error, "LEDGER_ENTRY_SHA256_MISMATCH");
});

test("15. Live published_fp_rate, suppression_ratio, and zero-denominator math", () => {
  const h = createEdeMutedProofHarness();
  assert.equal(h.getMetrics().published_fp_rate, 0);
  assert.equal(h.getMetrics().published_fp_rate_defined, false);
  for (let i = 1; i <= 4; i += 1) h.ingestFire(fire({ fire_id: `m${i}`, fired_at_utc: `2026-12-30T0${i}:00:00Z` }));
  h.recordDisposition("m1", disp("TRUE_POSITIVE", "2026-12-30T05:00:00Z"));
  h.recordDisposition("m2", disp("FALSE_POSITIVE", "2026-12-30T05:01:00Z"));
  h.recordDisposition("m3", disp("DEFERRED_TO_DIGEST", "2026-12-30T05:02:00Z"));
  const m = h.recordDisposition("m4", disp("SUPPRESSED_DAMPENED", "2026-12-30T05:03:00Z"));
  assert.equal(m.published_fp_rate, 0.5);
  assert.equal(m.suppression_ratio, 0.5);
  assert.equal(m.unreviewed_backlog_count, 2);
});

test("16. ede_self_queue_warning triggers over threshold and clears after review", () => {
  const h = createEdeMutedProofHarness({ unreviewed_muted_threshold: 2 });
  for (let i = 1; i <= 3; i += 1) assert.equal(h.ingestFire(fire({ fire_id: `q${i}`, fired_at_utc: `2026-12-30T0${i}:00:00Z` })).ede_self_queue_warning, i > 2);
  const clr = h.recordDisposition("q1", disp("FALSE_POSITIVE", "2026-12-30T04:00:00Z"));
  assert.equal(clr.unreviewed_muted_count, 2);
  assert.equal(clr.ede_self_queue_warning, false);
});

test("17. Security rejects Proxy, getter, prototype pollution, Symbol, NaN/Infinity", () => {
  const h = createEdeMutedProofHarness();
  assert.throws(() => createEdeMutedProofHarness(new Proxy({}, {})), /PROXY_OBJECT_REJECTED/);
  assert.throws(() => h.ingestFire(new Proxy(fire(), {})), /PROXY_OBJECT_REJECTED/);
  assert.throws(() => h.ingestFire(JSON.parse('{"__proto__":{"p":1}}')), /PROTOTYPE_POLLUTION_KEY_REJECTED/);
  assert.throws(() => h.ingestFire({ ...fire(), [Symbol("s")]: 1 }), /SYMBOL_KEY_REJECTED/);
  const g = fire();
  Object.defineProperty(g, "owner", { get() { return "thread-c"; }, enumerable: true });
  assert.throws(() => h.ingestFire(g), /ACCESSOR_PROPERTY_REJECTED/);
  for (const ov of [{ clock_sec: Number.NaN }, { clock_sec: Number.POSITIVE_INFINITY }, { consequence_tier: true }]) {
    assert.throws(() => h.ingestFire(fire(ov)), /NON_FINITE_NUMBER/);
  }
});

test("18. Strict calendar validation rejects Feb 30 / Apr 31 / T25, allows leap Feb 29", () => {
  for (const bad of ["2026-" + "02-30T12:00:00Z", "2026-" + "02-29T12:00:00Z", "2026-" + "04-31T00:00:00Z", "2026-12-30T" + "25:00:00Z", "bad"]) {
    assert.throws(() => parseStrictIsoUtc(bad, "ts"), /INVALID_(CALENDAR_DATE|ISO_TIMESTAMP)/);
  }
  assert.equal(parseStrictIsoUtc("2024-02-29T23:59:59Z", "leap").iso, "2024-02-29T23:59:59Z");
});

test("19. LEAK_HITS = 0 scrubbing strips paths/secrets and reject_leaks blocks", () => {
  const r = createEdeMutedProofHarness().ingestFire(fire({ action: `Check ${DYN_HOME}/${DYN_DOT}/x ${DYN_SK}` }));
  assert.equal(r.leak_hits, 0);
  assert.ok(r.leak_scrubbed_count >= 2 && !r.requested_action.includes(DYN_HOME) && !r.requested_action.includes(DYN_SK));
  assert.throws(() => createEdeMutedProofHarness({ reject_leaks: true }).ingestFire(fire({ threshold_quoted: `${DYN_HOME}/x` })), /LEAK_DETECTED/);
});

test("20. Determinism, P26 zeta damping, functional exports, and zero adapter/HTTP coupling", () => {
  const run = () => {
    const h = createEdeMutedProofHarness({ quiet_period_start_utc: "2026-12-23T00:00:00Z" });
    seedHb(h, "2026-12-23T00:00:00Z", 168);
    const ready = evaluateMutedProofReadiness("2026-12-30T00:00:00Z", { harness: h });
    const f = ingestFire(fire({ fired_at_utc: "2026-12-30T01:00:00Z", zeta: 0.25, clock_sec: 900 }), { harness: h });
    const d = recordDisposition(f.fire_id, disp("FALSE_POSITIVE", "2026-12-30T01:15:00Z"), { harness: h });
    return { ready, f, d };
  };
  const a = run(), b = run();
  assert.equal(a.ready.readiness_sha256, b.ready.readiness_sha256);
  assert.equal(a.f.escalation_receipt_sha256, b.f.escalation_receipt_sha256);
  assert.equal(a.f.damped_cooldown_sec, 3600);
  assert.equal(a.d.entry.entry_sha256, b.d.entry.entry_sha256);
  const src = fs.readFileSync(SRC, "utf8");
  assert.ok(!/node:http|node:https|\bfetch\(|8092/.test(src));
  assert.ok(!/import\s+.*(SumCodeAdapter|BeadBusAdapter)/.test(src));
  assert.equal(EscalationDampeningHarness.name, "EscalationDampeningHarness");
});
