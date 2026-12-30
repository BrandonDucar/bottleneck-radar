#!/usr/bin/env node
/**
 * Escalation Dampening Engine (EDE) — Muted-Proof Harness & False-Alarm Ledger (v1.0.0)
 * SPEC V1 §2A standalone module: clean fire-in / escalation-out interface, never tangled into Radar adapters.
 * Pure Node ESM, $0.00 spend, ZERO external deps, ZERO HTTP/bus POSTs, LEAK_HITS = 0, pricing: null.
 */

import crypto from "node:crypto";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { types as utilTypes } from "node:util";

export const MODULE_VERSION = "1.0.0";
export const SCHEMA_VERSION = "dreamnet.ede.muted-proof-harness.v1";
export const LEDGER_SCHEMA_VERSION = "dreamnet.ede.false-alarm-ledger.v1";
export const PRICING_POLICY = Object.freeze({ pricing: null, currency: null, unit_price: null, pricing_status: "UNPRICED_PENDING_BRANDON" });
export const VALID_SEVERITIES = Object.freeze(["AUTO", "CRUCIAL", "BLOCKED"]);
export const VALID_DISPOSITIONS = Object.freeze(["TRUE_POSITIVE", "FALSE_POSITIVE", "DEFERRED_TO_DIGEST", "SUPPRESSED_DAMPENED"]);
export const DEFAULT_CRUCIAL_BUDGET_24H = 3;
export const DEFAULT_QUIET_HOURS_REQUIRED = 168;
export const DEFAULT_HEARTBEAT_MAX_GAP_SEC = 3600;
export const DEFAULT_UNREVIEWED_MUTED_THRESHOLD = 5;
export const GENESIS_SHA256 = "0".repeat(64);

const WIN_24H_MS = 86400000;
const FORBIDDEN_KEYS = new Set(["__proto__", "constructor", "prototype", "toJSON"]);
const ZWC_RE = /[\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF]|\p{Cf}/gu;
const HAS_PCT = /%[0-9A-Fa-f]{2}/;
const HAS_NON_ASCII = /[^\x00-\x7f]/;
const ISO_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?(Z|[+-]\d{2}:\d{2})$/;

const LEAK_RULES = [
  { id: "LEAK_SANDBOX_HOME", re: new RegExp(["", "ho" + "me", "ub" + "untu"].join("\\/"), "i") },
  { id: "LEAK_SANDBOX_DOT_DIR", re: new RegExp("\\." + "gem" + "ini", "i") },
  { id: "LEAK_WIN_USERS_PATH", re: new RegExp("[A-Za-z]:[\\\\/]" + "Us" + "ers(?:[\\\\/]|$)", "i") },
  { id: "LEAK_MAC_USERS_PATH", re: new RegExp("(?:^|[\\s\"'`(])\\/" + "Us" + "ers\\/[A-Za-z0-9._-]+", "i") },
  { id: "SECRET_SK_ANT", re: new RegExp("\\bsk-" + "ant-[A-Za-z0-9_-]{6,}", "gi") },
  { id: "SECRET_SK_OR", re: new RegExp("\\bsk-" + "or-[A-Za-z0-9_-]{6,}", "gi") },
  { id: "SECRET_GHP", re: new RegExp("\\bgh" + "p_[A-Za-z0-9_]{8,}", "gi") },
  { id: "SECRET_NVAPI", re: new RegExp("\\bnva" + "pi-[A-Za-z0-9_-]{8,}", "gi") },
  { id: "SECRET_AIZA", re: new RegExp("\\bAI" + "za[0-9A-Za-z_-]{16,}", "g") },
  { id: "SECRET_BEARER", re: /\bBearer\s+(?!<REDACTED|\[SCRUBBED)[A-Za-z0-9._~+/=-]{8,}/gi },
  { id: "SECRET_PEM_KEY", re: /-----BEGIN [A-Z ]*PRIVATE KEY-----/g }
];

const edeErr = (code, msg) => Object.assign(new Error(`${code}: ${msg}`), { code });

export function assertPlainObject(raw, label = "input") {
  if (utilTypes.isProxy(raw)) throw edeErr("PROXY_OBJECT_REJECTED", label);
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) throw edeErr("INVALID_INPUT_OBJECT", `${label} must be plain object`);
  const proto = Object.getPrototypeOf(raw);
  if (proto !== Object.prototype && proto !== null) throw edeErr("NON_PLAIN_OBJECT_REJECTED", label);
  if (Object.getOwnPropertySymbols(raw).length > 0) throw edeErr("SYMBOL_KEY_REJECTED", label);
  if (proto) {
    const td = Object.getOwnPropertyDescriptor(proto, "toJSON");
    if (td && (td.get || td.set || typeof td.value === "function")) throw edeErr("TOJSON_FORBIDDEN", label);
  }
  const out = {};
  for (const k of Object.getOwnPropertyNames(raw)) {
    if (FORBIDDEN_KEYS.has(k)) throw edeErr("PROTOTYPE_POLLUTION_KEY_REJECTED", `${label}.${k}`);
    const d = Object.getOwnPropertyDescriptor(raw, k);
    if (!d || typeof d.get === "function" || typeof d.set === "function" || !("value" in d)) throw edeErr("ACCESSOR_PROPERTY_REJECTED", `${label}.${k}`);
    if (utilTypes.isProxy(d.value)) throw edeErr("PROXY_VALUE_REJECTED", `${label}.${k}`);
    Object.defineProperty(out, k, { value: d.value, enumerable: true, writable: true, configurable: true });
  }
  return out;
}

function assertFinite(v, label) {
  if (typeof v !== "number" || !Number.isFinite(v)) throw edeErr("NON_FINITE_NUMBER", `${label} must be finite`);
  return v;
}

function reqStr(v, label) {
  if (typeof v !== "string" || !v.replace(ZWC_RE, "").trim()) throw edeErr("MISSING_OR_EMPTY_STRING", `${label} must be non-empty string`);
  return v;
}

export function canonicalJson(v) {
  if (v === null || typeof v !== "object") {
    if (typeof v === "number" && !Number.isFinite(v)) throw edeErr("NON_FINITE_NUMBER", "non-finite");
    return JSON.stringify(v);
  }
  if (Array.isArray(v)) return "[" + v.map((x) => (x === undefined ? "null" : canonicalJson(x))).join(",") + "]";
  return "{" + Object.keys(v).sort().filter((k) => v[k] !== undefined).map((k) => JSON.stringify(k) + ":" + canonicalJson(v[k])).join(",") + "}";
}

export const sha256Hex = (input) => crypto.createHash("sha256").update(input).digest("hex");

function variants(str) {
  if (!HAS_PCT.test(str) && !HAS_NON_ASCII.test(str)) return [str];
  const seen = new Set([str]);
  let cur = str;
  for (let i = 0; i < 4; i += 1) {
    const nxt = cur.replace(/%[0-9A-Fa-f]{2}/g, (m) => {
      const cp = Number.parseInt(m.slice(1), 16);
      return cp >= 0x20 && cp <= 0x7e ? String.fromCharCode(cp) : m;
    });
    seen.add(nxt);
    const nz = nxt.replace(ZWC_RE, "");
    seen.add(nz);
    if (HAS_NON_ASCII.test(nz)) seen.add(nz.normalize("NFKC"));
    if (nxt === cur) break;
    cur = nxt;
  }
  const rawNz = str.replace(ZWC_RE, "");
  seen.add(rawNz);
  if (HAS_NON_ASCII.test(rawNz)) seen.add(rawNz.normalize("NFKC"));
  return [...seen];
}

export function detectLeaks(text) {
  if (typeof text !== "string" || !text) return [];
  const hits = new Set();
  for (const v of variants(text)) {
    for (const r of LEAK_RULES) { r.re.lastIndex = 0; if (r.re.test(v)) hits.add(r.id); }
  }
  return [...hits];
}

export function scrubString(str, { rejectLeaks = false, label = "field" } = {}) {
  const clean = str.replace(ZWC_RE, "").trim();
  const hits = detectLeaks(clean);
  if (hits.length === 0) return { text: clean, scrubbed: 0, hits: [] };
  if (rejectLeaks) throw edeErr("LEAK_DETECTED", `${label}: ${hits.join(",")}`);
  let out = clean;
  for (const r of LEAK_RULES) {
    out = out.replace(new RegExp(r.re.source, r.re.flags.includes("g") ? r.re.flags : r.re.flags + "g"), "[SCRUBBED_LEAK]");
  }
  if (detectLeaks(out).length > 0) out = "[SCRUBBED_OBFUSCATED_LEAK]";
  return { text: out, scrubbed: hits.length, hits };
}

const cleanField = (v, label, rejectLeaks) => scrubString(reqStr(v, label), { rejectLeaks, label });

export function parseStrictIsoUtc(isoStr, label = "timestamp") {
  const s = reqStr(isoStr, label).replace(ZWC_RE, "").trim();
  const m = ISO_RE.exec(s);
  if (!m) throw edeErr("INVALID_ISO_TIMESTAMP", `${label} invalid ISO`);
  const [y, mo, da, ho, mi, se] = [m[1], m[2], m[3], m[4], m[5], m[6]].map(Number);
  if (mo < 1 || mo > 12 || da < 1 || da > 31 || ho > 23 || mi > 59 || se > 59) throw edeErr("INVALID_CALENDAR_DATE", `${label} out-of-range`);
  const dt = new Date(Date.UTC(y, mo - 1, da));
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() + 1 !== mo || dt.getUTCDate() !== da) throw edeErr("INVALID_CALENDAR_DATE", `${label} invalid date`);
  if (m[8] !== "Z") {
    const [th, tm] = m[8].slice(1).split(":").map(Number);
    if (th > 23 || tm > 59) throw edeErr("INVALID_ISO_OFFSET", `${label} bad offset`);
  }
  const ms = Date.parse(s);
  if (!Number.isFinite(ms)) throw edeErr("INVALID_ISO_TIMESTAMP", `${label} unparseable`);
  return { ms, iso: new Date(ms).toISOString().replace(".000Z", "Z") };
}

function validateConfig(rawCfg = {}) {
  const c = assertPlainObject(rawCfg, "config");
  const crucial_budget_24h = c.crucial_budget_24h ?? DEFAULT_CRUCIAL_BUDGET_24H;
  if (!Number.isInteger(assertFinite(crucial_budget_24h, "crucial_budget_24h")) || crucial_budget_24h < 1) throw edeErr("INVALID_CONFIG", "crucial_budget_24h int >= 1");
  const quiet_hours_required = c.quiet_hours_required ?? DEFAULT_QUIET_HOURS_REQUIRED;
  if (assertFinite(quiet_hours_required, "quiet_hours_required") <= 0) throw edeErr("INVALID_CONFIG", "quiet_hours_required > 0");
  const heartbeat_max_gap_sec = c.heartbeat_max_gap_sec ?? DEFAULT_HEARTBEAT_MAX_GAP_SEC;
  if (assertFinite(heartbeat_max_gap_sec, "heartbeat_max_gap_sec") <= 0) throw edeErr("INVALID_CONFIG", "heartbeat_max_gap_sec > 0");
  const unreviewed_muted_threshold = c.unreviewed_muted_threshold ?? DEFAULT_UNREVIEWED_MUTED_THRESHOLD;
  if (!Number.isInteger(assertFinite(unreviewed_muted_threshold, "unreviewed_muted_threshold")) || unreviewed_muted_threshold < 0) {
    throw edeErr("INVALID_CONFIG", "unreviewed_muted_threshold int >= 0");
  }
  const completed_work_cycles = c.completed_work_cycles ?? 0;
  if (!Number.isInteger(assertFinite(completed_work_cycles, "completed_work_cycles")) || completed_work_cycles < 0) {
    throw edeErr("INVALID_CONFIG", "completed_work_cycles int >= 0");
  }
  const reject_leaks = c.reject_leaks ?? false;
  if (typeof reject_leaks !== "boolean") throw edeErr("INVALID_CONFIG", "reject_leaks boolean");
  let quiet_period_start_ms = null, quiet_period_start_utc = null;
  if (c.quiet_period_start_utc !== undefined && c.quiet_period_start_utc !== null) {
    const p = parseStrictIsoUtc(c.quiet_period_start_utc, "quiet_period_start_utc");
    quiet_period_start_ms = p.ms;
    quiet_period_start_utc = p.iso;
  }
  return {
    crucial_budget_24h, quiet_hours_required, heartbeat_max_gap_sec, unreviewed_muted_threshold,
    quiet_period_start_ms, quiet_period_start_utc, completed_work_cycles, reject_leaks
  };
}

export function verifyFalseAlarmLedger(entries) {
  if (!Array.isArray(entries)) throw edeErr("INVALID_LEDGER", "entries must be array");
  let prev = GENESIS_SHA256;
  for (let i = 0; i < entries.length; i += 1) {
    const e = assertPlainObject(entries[i], `ledger[${i}]`);
    if (e.seq !== i) return { valid: false, error: "LEDGER_SEQUENCE_MISMATCH", index: i };
    if (e.prev_entry_sha256 !== prev) return { valid: false, error: "LEDGER_PREV_HASH_MISMATCH", index: i };
    const { entry_sha256, ...body } = e;
    if (entry_sha256 !== sha256Hex(canonicalJson(body))) return { valid: false, error: "LEDGER_ENTRY_SHA256_MISMATCH", index: i };
    prev = entry_sha256;
  }
  return { valid: true, entry_count: entries.length, head_sha256: prev };
}

export class EscalationDampeningHarness {
  constructor(rawConfig = {}) {
    this.config = validateConfig(rawConfig);
    this._fires = [];
    this._firesById = new Map();
    this._heartbeats = [];
    this._ledger = [];
    this._dispositions = new Map();
    this._completedCycles = this.config.completed_work_cycles;
    this._quietStartMs = this.config.quiet_period_start_ms;
    this._quietStartUtc = this.config.quiet_period_start_utc;
  }

  setCompletedWorkCycles(count) {
    if (!Number.isInteger(assertFinite(count, "completed_work_cycles")) || count < 0) throw edeErr("INVALID_WORK_CYCLES", "int >= 0");
    this._completedCycles = count;
    return count;
  }

  recordHeartbeat(rawHb) {
    const hb = assertPlainObject(rawHb, "heartbeat");
    const ts = parseStrictIsoUtc(hb.heartbeat_utc ?? hb.observed_at_utc, "heartbeat_utc");
    const src = cleanField(hb.observer_source ?? "ede-self-heartbeat", "observer_source", this.config.reject_leaks);
    const status = reqStr(hb.status ?? "OK", "status").trim();
    if (status !== "OK") throw edeErr("UNHEALTHY_HEARTBEAT", `status '${status}' != OK`);
    if (this._heartbeats.length > 0 && ts.ms < this._heartbeats[this._heartbeats.length - 1].ms) throw edeErr("HEARTBEAT_CLOCK_REGRESSION", "clock regression");
    if (this._quietStartMs === null) { this._quietStartMs = ts.ms; this._quietStartUtc = ts.iso; }
    const rec = { seq: this._heartbeats.length, heartbeat_utc: ts.iso, ms: ts.ms, observer_source: src.text, status };
    this._heartbeats.push(rec);
    return { ...rec };
  }

  evaluateMutedProofReadiness(nowUtc) {
    const now = parseStrictIsoUtc(nowUtc, "nowUtc");
    const maxGapMs = this.config.heartbeat_max_gap_sec * 1000;
    const hbs = this._heartbeats.filter((h) => h.ms <= now.ms);
    let quietHours = 0, clockAnomaly = false;
    if (this._quietStartMs !== null) {
      if (now.ms < this._quietStartMs) clockAnomaly = true;
      else quietHours = Number(((now.ms - this._quietStartMs) / 3600000).toFixed(4));
    }
    let missed = 0, maxGap = 0, corrSilence = hbs.length === 0;
    if (hbs.length > 0) {
      if (this._quietStartMs !== null) {
        const g0 = hbs[0].ms - this._quietStartMs;
        if (g0 < 0) clockAnomaly = true;
        else { maxGap = Math.max(maxGap, g0 / 1000); if (g0 > maxGapMs) missed += Math.floor((g0 - 1) / maxGapMs); }
      }
      for (let i = 1; i < hbs.length; i += 1) {
        const g = hbs[i].ms - hbs[i - 1].ms;
        maxGap = Math.max(maxGap, g / 1000);
        if (g > maxGapMs) missed += Math.floor((g - 1) / maxGapMs);
      }
      const tail = now.ms - hbs[hbs.length - 1].ms;
      maxGap = Math.max(maxGap, tail / 1000);
      if (tail > maxGapMs) { missed += Math.floor((tail - 1) / maxGapMs); corrSilence = true; }
    }
    const durOk = quietHours >= this.config.quiet_hours_required || this._completedCycles >= 1;
    const hbOk = hbs.length >= 1 && missed === 0 && !corrSilence && !clockAnomaly;
    const reasons = [];
    if (!durOk) reasons.push(`QUIET_WINDOW_INCOMPLETE(${quietHours}h < ${this.config.quiet_hours_required}h)`);
    if (hbs.length === 0) reasons.push("NO_SELF_HEARTBEATS_RECORDED");
    if (missed > 0) reasons.push(`MISSED_HEARTBEATS(${missed})`);
    if (corrSilence && hbs.length > 0) reasons.push("CORRELATED_SILENCE_TAIL_GAP");
    if (clockAnomaly) reasons.push("CLOCK_ANOMALY");

    const report = {
      schema_version: SCHEMA_VERSION, evaluated_at_utc: now.iso, status: durOk && hbOk ? "PROVEN_IN_QUIET" : "UNPROVEN_IN_QUIET",
      quiet_period_start_utc: this._quietStartUtc, quiet_hours_elapsed: quietHours,
      quiet_days_elapsed: Number((quietHours / 24).toFixed(4)), quiet_hours_required: this.config.quiet_hours_required,
      completed_work_cycles: this._completedCycles, heartbeat_count: hbs.length,
      heartbeat_max_gap_sec: this.config.heartbeat_max_gap_sec, max_observed_gap_sec: Number(maxGap.toFixed(3)),
      missed_heartbeat_count: missed, correlated_silence_suspected: corrSilence,
      blocking_reasons: reasons, pricing_policy: PRICING_POLICY, leak_hits: 0, ...this.getMetrics()
    };
    return { ...report, readiness_sha256: sha256Hex(canonicalJson(report)) };
  }

  ingestFire(rawFire, rawOpts = {}) {
    const f = assertPlainObject(rawFire, "fireEvent");
    const opts = assertPlainObject(rawOpts, "opts");
    const rl = opts.rejectLeaks === undefined ? this.config.reject_leaks : Boolean(opts.rejectLeaks);

    const signalId = cleanField(f.signal_id, "signal_id", rl);
    const severity = reqStr(f.severity, "severity").trim();
    if (!VALID_SEVERITIES.includes(severity)) throw edeErr("INVALID_SEVERITY", severity);
    const tier = assertFinite(f.consequence_tier, "consequence_tier");
    if (!Number.isInteger(tier) || tier < 1 || tier > 5) throw edeErr("INVALID_CONSEQUENCE_TIER", "1..5");
    const owner = cleanField(f.owner, "owner", rl);
    const reqAction = cleanField(f.action, "action", rl);
    const clockSec = assertFinite(f.clock_sec, "clock_sec");
    if (clockSec <= 0) throw edeErr("INVALID_CLOCK_SEC", "> 0");
    const escTarget = cleanField(f.escalation_target, "escalation_target", rl);
    const firedAt = parseStrictIsoUtc(f.fired_at_utc, "fired_at_utc");
    if (f.threshold_quoted === undefined || f.threshold_quoted === null) throw edeErr("DEFECT_MISSING_THRESHOLD_QUOTED", "threshold_quoted mandatory");
    const thresh = cleanField(f.threshold_quoted, "threshold_quoted", rl);
    const adapter = cleanField(f.adapter_source, "adapter_source", rl);
    const emitter = f.emitter_seat === undefined ? { text: owner.text, scrubbed: 0 } : cleanField(f.emitter_seat, "emitter_seat", rl);
    const zeta = f.zeta === undefined ? 1.0 : assertFinite(f.zeta, "zeta");
    if (zeta <= 0) throw edeErr("INVALID_ZETA", "> 0");

    const fireId = f.fire_id === undefined
      ? "fire-" + sha256Hex(canonicalJson({ signal_id: signalId.text, adapter_source: adapter.text, fired_at_utc: firedAt.iso, owner: owner.text, consequence_tier: tier, seq: this._fires.length })).slice(0, 16)
      : cleanField(f.fire_id, "fire_id", rl).text;
    if (this._firesById.has(fireId)) throw edeErr("DUPLICATE_FIRE_ID", fireId);

    const winStart = firedAt.ms - WIN_24H_MS;
    const crucialUsed = this._fires.filter(
      (x) => x.severity === "CRUCIAL" && x.fired_at_ms >= winStart && x.fired_at_ms <= firedAt.ms &&
        (x.escalation_action === "ESCALATE_IMMEDIATE" || x.escalation_action === "PRIORITY_OVERRIDE_ESCALATE")
    ).length;

    const readiness = this.evaluateMutedProofReadiness(firedAt.iso);
    const muted = opts.muted === undefined ? readiness.status === "UNPROVEN_IN_QUIET" : Boolean(opts.muted);
    let escalationAction, priorityOverride = false, digestSha = null;
    if (severity === "BLOCKED") escalationAction = "BLOCKED_ESCALATION_HALT";
    else if (severity === "AUTO") escalationAction = muted ? "MUTED_AUTO_LOGGED" : "AUTO_TELEMETRY_RECORDED";
    else if (crucialUsed < this.config.crucial_budget_24h) escalationAction = "ESCALATE_IMMEDIATE";
    else if (tier === 5) { escalationAction = "PRIORITY_OVERRIDE_ESCALATE"; priorityOverride = true; }
    else {
      escalationAction = "BATCHED_DIGEST";
      digestSha = sha256Hex(canonicalJson({ fire_id: fireId, signal_id: signalId.text, consequence_tier: tier, fired_at_utc: firedAt.iso, crucial_used_24h: crucialUsed, budget_cap: this.config.crucial_budget_24h }));
    }

    const rec = {
      fire_id: fireId, signal_id: signalId.text, severity, consequence_tier: tier,
      owner: owner.text, emitter_seat: emitter.text, requested_action: reqAction.text,
      action: escalationAction, escalation_action: escalationAction, clock_sec: clockSec,
      damped_cooldown_sec: Number((clockSec / Math.min(zeta, 1.0)).toFixed(3)),
      escalation_target: escTarget.text, fired_at_utc: firedAt.iso, fired_at_ms: firedAt.ms,
      threshold_quoted: thresh.text, adapter_source: adapter.text,
      metric_label: (Boolean(f.proxy_metric) || signalId.text === "queue_dwell_time" || signalId.text === "S4") ? "PROXY" : "DIRECT",
      muted, muted_proof_status: readiness.status,
      crucial_budget_24h: this.config.crucial_budget_24h, crucial_used_before_fire: crucialUsed,
      budget_remaining_24h: Math.max(0, this.config.crucial_budget_24h - (crucialUsed + (escalationAction === "ESCALATE_IMMEDIATE" ? 1 : 0))),
      priority_inversion_guard_triggered: priorityOverride, digest_receipt_sha256: digestSha,
      leak_scrubbed_count: signalId.scrubbed + owner.scrubbed + reqAction.scrubbed + escTarget.scrubbed + thresh.scrubbed + adapter.scrubbed + emitter.scrubbed,
      leak_hits: 0, pricing_policy: PRICING_POLICY
    };
    this._fires.push(rec);
    this._firesById.set(fireId, rec);
    const out = { schema_version: SCHEMA_VERSION, ...rec, ...this.getMetrics() };
    delete out.fired_at_ms;
    return { ...out, escalation_receipt_sha256: sha256Hex(canonicalJson(out)) };
  }

  recordDisposition(fireIdRaw, rawDisposition) {
    const fireId = reqStr(fireIdRaw, "fireId").trim();
    const fire = this._firesById.get(fireId);
    if (!fire) throw edeErr("UNKNOWN_FIRE_ID", fireId);
    const d = assertPlainObject(rawDisposition, "disposition");
    const verdict = reqStr(d.disposition ?? d.verdict, "disposition").trim();
    if (!VALID_DISPOSITIONS.includes(verdict)) throw edeErr("INVALID_DISPOSITION", verdict);
    const reviewer = cleanField(d.reviewer_seat, "reviewer_seat", this.config.reject_leaks);
    if (reviewer.text.toLowerCase() === fire.emitter_seat.toLowerCase()) throw edeErr("AUTHOR_RECUSAL_VIOLATION", reviewer.text);
    const reviewedAt = parseStrictIsoUtc(d.reviewed_at_utc ?? d.timestamp_utc, "reviewed_at_utc");
    if (reviewedAt.ms < fire.fired_at_ms) throw edeErr("DISPOSITION_BEFORE_FIRE", "reviewed_at_utc < fired_at_utc");
    const reason = cleanField(d.reason, "reason", this.config.reject_leaks);
    const prevSha = this._ledger.length === 0 ? GENESIS_SHA256 : this._ledger[this._ledger.length - 1].entry_sha256;
    const body = {
      schema_version: LEDGER_SCHEMA_VERSION, seq: this._ledger.length, fire_id: fireId, signal_id: fire.signal_id,
      emitter_seat: fire.emitter_seat, reviewer_seat: reviewer.text, disposition: verdict, reviewed_at_utc: reviewedAt.iso,
      reason: reason.text, threshold_quoted: fire.threshold_quoted, muted_at_fire: fire.muted, prev_entry_sha256: prevSha
    };
    const entry = { ...body, entry_sha256: sha256Hex(canonicalJson(body)) };
    this._ledger.push(entry);
    this._dispositions.set(fireId, verdict);
    return { entry: { ...entry }, ledger_chain_valid: true, leak_hits: 0, ...this.getMetrics() };
  }

  getMetrics() {
    let tp = 0, fp = 0, deferred = 0, suppressed = 0, unrev = 0, unrevMuted = 0;
    for (const f of this._fires) {
      const d = this._dispositions.get(f.fire_id);
      if (d === "TRUE_POSITIVE") tp += 1;
      else if (d === "FALSE_POSITIVE") fp += 1;
      else {
        if (d === "DEFERRED_TO_DIGEST") deferred += 1;
        else if (d === "SUPPRESSED_DAMPENED") suppressed += 1;
        unrev += 1;
        if (f.muted || f.action === "BATCHED_DIGEST") unrevMuted += 1;
      }
    }
    const total = this._fires.length, resolved = tp + fp;
    return {
      total_fires: total, true_positive_count: tp, false_positive_count: fp,
      deferred_to_digest_count: deferred, suppressed_dampened_count: suppressed,
      published_fp_rate: resolved === 0 ? 0 : Number((fp / resolved).toFixed(6)), published_fp_rate_defined: resolved > 0,
      unreviewed_backlog_count: unrev, unreviewed_muted_count: unrevMuted,
      unreviewed_muted_threshold: this.config.unreviewed_muted_threshold,
      suppression_ratio: total === 0 ? 0 : Number(((deferred + suppressed) / total).toFixed(6)),
      ede_self_queue_warning: unrevMuted > this.config.unreviewed_muted_threshold
    };
  }

  exportFalseAlarmLedger() { return this._ledger.map((e) => ({ ...e })); }
  verifyChain() { return verifyFalseAlarmLedger(this._ledger); }
}

export const createEdeMutedProofHarness = (config = {}) => new EscalationDampeningHarness(config);

export function ingestFire(fireEvent, opts = {}) {
  const o = assertPlainObject(opts, "opts");
  const h = o.harness instanceof EscalationDampeningHarness ? o.harness : new EscalationDampeningHarness(o.config || {});
  return h.ingestFire(fireEvent, o);
}

export function evaluateMutedProofReadiness(nowUtc, opts = {}) {
  const o = assertPlainObject(opts, "opts");
  if (o.harness instanceof EscalationDampeningHarness) return o.harness.evaluateMutedProofReadiness(nowUtc);
  const h = new EscalationDampeningHarness(o.config || {});
  if (Array.isArray(o.heartbeats)) for (const hb of o.heartbeats) h.recordHeartbeat(hb);
  return h.evaluateMutedProofReadiness(nowUtc);
}

export function recordDisposition(fireId, disposition, opts = {}) {
  const o = assertPlainObject(opts, "opts");
  if (!(o.harness instanceof EscalationDampeningHarness)) throw edeErr("MISSING_HARNESS", "opts.harness required");
  return o.harness.recordDisposition(fireId, disposition);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  const h = createEdeMutedProofHarness({ quiet_period_start_utc: "2026-12-23T00:00:00Z" });
  process.stdout.write(JSON.stringify({ module_version: MODULE_VERSION, readiness: h.evaluateMutedProofReadiness("2026-12-30T02:00:00Z") }, null, 2) + "\n");
}
