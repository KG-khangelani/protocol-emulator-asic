/* SPDX-License-Identifier: Apache-2.0 */
/**
 * Independent clean-room Node.js reader for astro-ts-v1 (Node stdlib only).
 *
 * Implemented strictly from experiments/astronomy_timestamp/schema.md and
 * schema.json with zero code shared with Python ref_verifier.py.
 */

import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

// Use the global `process`: importing 'node:process' makes piped stdin non-blocking
// on Linux, and synchronous reads of more than ~64 KiB then fail with EAGAIN.

const SCHEMA_ID = 'astro-ts-v1';
const PROVENANCE_ID = 'OFFLINE_SYNTHETIC_FIXTURE';
const READER_ID = 'node-independent-reader-v1';
const MAX_RECORD_BYTES = 1_048_576;
const MAX_COLLECTION_ITEMS = 4096;
const MAX_FLAGS_PER_ITEM = 32;
const MAX_FLAG_LENGTH = 128;
const MAX_MISSING_FRAME_SEQS = 10_000;

const REQUIRED_TOP_KEYS = [
  'schema',
  'provenance',
  'dataset_id',
  'epoch_origin_utc',
  'instrument_profile',
  'tolerances',
  'reference_events',
  'camera_frames',
];
const ALLOWED_TOP_KEYS = new Set([...REQUIRED_TOP_KEYS, 'description']);
const PROFILE_KEYS = new Set([
  'camera_name',
  'reference_source',
  'nominal_cadence_ms',
  'exposure_duration_ms',
]);
const TOLERANCE_KEYS = new Set([
  'max_abs_offset_ms',
  'max_drift_rate_ppm',
  'max_residual_rms_ms',
  'min_valid_matches',
  'min_reference_quality',
]);
const REF_EVENT_KEYS = new Set([
  'event_id',
  'ref_time_ms',
  'ref_unc_ms',
  'gps_lock',
  'quality',
  'flags',
]);
const CAM_FRAME_KEYS = new Set([
  'frame_seq',
  'cam_time_ms',
  'cam_unc_ms',
  'matched_event_id',
  'flags',
]);
const BAD_REF_FLAGS = new Set([
  'CORRUPT',
  'PPS_UNLOCKED',
  'HOLDOVER',
  'UNCALIBRATED',
  'INVALID_EPOCH',
  'SYNTHETIC_FAULT',
]);

function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function isStrictInt(v) {
  return typeof v === 'number' && Number.isSafeInteger(v) && v >= 0;
}

function isFiniteNum(v) {
  return typeof v === 'number' && Number.isFinite(v);
}

function hasAtMostCodePoints(value, limit) {
  // JSON Schema maxLength counts Unicode code points, not UTF-16 code units.
  let count = 0;
  for (const _char of value) {
    if (++count > limit) return false;
  }
  return true;
}

function exactKeySet(obj, expectedSet) {
  const keys = Object.keys(obj);
  if (keys.length !== expectedSet.size) return false;
  for (const k of keys) {
    if (!expectedSet.has(k)) return false;
  }
  return true;
}

function round6(x) {
  const v = Number(Number(x).toFixed(6));
  return Object.is(v, -0) || v === 0 ? 0 : v;
}

function makeSchemaError(errors, datasetId = null, provenance = null) {
  return {
    schema: SCHEMA_ID,
    reader: READER_ID,
    dataset_id: datasetId,
    provenance,
    valid_schema: false,
    verdict: 'SCHEMA_ERROR',
    matched_count: 0,
    reference_count: 0,
    camera_frame_count: 0,
    reference_faults: [],
    missing_frame_seqs: [],
    unmatched_reference_ids: [],
    schema_errors: errors,
    metrics: null,
  };
}

function validateRecord(doc) {
  const errs = [];
  if (!isPlainObject(doc)) {
    return ['Top-level record must be a JSON object'];
  }

  const keys = Object.keys(doc);
  const missing = REQUIRED_TOP_KEYS.filter((k) => !(k in doc)).sort();
  const extra = keys.filter((k) => !ALLOWED_TOP_KEYS.has(k)).sort();
  if (missing.length > 0) errs.push(`Missing required top-level fields: ${missing.join(', ')}`);
  if (extra.length > 0) errs.push(`Unexpected top-level fields: ${extra.join(', ')}`);
  if (errs.length > 0) return errs;

  if (doc.schema !== SCHEMA_ID) errs.push(`schema must equal '${SCHEMA_ID}'`);
  if (doc.provenance !== PROVENANCE_ID) errs.push(`provenance must equal '${PROVENANCE_ID}'`);
  if (typeof doc.dataset_id !== 'string' || doc.dataset_id.trim().length === 0 || !hasAtMostCodePoints(doc.dataset_id, 256)) {
    errs.push('dataset_id must be a non-empty string of at most 256 characters');
  }
  if (
    typeof doc.epoch_origin_utc !== 'string' ||
    doc.epoch_origin_utc.trim().length === 0 ||
    !hasAtMostCodePoints(doc.epoch_origin_utc, 128)
  ) {
    errs.push('epoch_origin_utc must be a non-empty string of at most 128 characters');
  }
  if ('description' in doc && (typeof doc.description !== 'string' || !hasAtMostCodePoints(doc.description, 4096))) {
    errs.push('description must be a string of at most 4096 characters when present');
  }

  const prof = doc.instrument_profile;
  if (!isPlainObject(prof) || !exactKeySet(prof, PROFILE_KEYS)) {
    errs.push('instrument_profile must be an object with exact required keys');
  } else {
    if (typeof prof.camera_name !== 'string' || prof.camera_name.trim().length === 0 || !hasAtMostCodePoints(prof.camera_name, 256)) {
      errs.push('instrument_profile.camera_name must be a non-empty string of at most 256 characters');
    }
    if (
      typeof prof.reference_source !== 'string' ||
      prof.reference_source.trim().length === 0 ||
      !hasAtMostCodePoints(prof.reference_source, 256)
    ) {
      errs.push('instrument_profile.reference_source must be a non-empty string of at most 256 characters');
    }
    if (!isFiniteNum(prof.nominal_cadence_ms) || prof.nominal_cadence_ms <= 0) {
      errs.push('instrument_profile.nominal_cadence_ms must be > 0');
    }
    if (!isFiniteNum(prof.exposure_duration_ms) || prof.exposure_duration_ms <= 0) {
      errs.push('instrument_profile.exposure_duration_ms must be > 0');
    }
  }

  const tol = doc.tolerances;
  if (!isPlainObject(tol) || !exactKeySet(tol, TOLERANCE_KEYS)) {
    errs.push('tolerances must be an object with exact required keys');
  } else {
    for (const k of ['max_abs_offset_ms', 'max_drift_rate_ppm', 'max_residual_rms_ms']) {
      if (!isFiniteNum(tol[k]) || tol[k] <= 0) {
        errs.push(`tolerances.${k} must be a finite number > 0`);
      }
    }
    if (!isStrictInt(tol.min_valid_matches) || tol.min_valid_matches < 3 || tol.min_valid_matches > MAX_COLLECTION_ITEMS) {
      errs.push(`tolerances.min_valid_matches must be an integer in [3, ${MAX_COLLECTION_ITEMS}]`);
    }
    if (!isFiniteNum(tol.min_reference_quality) || tol.min_reference_quality <= 0 || tol.min_reference_quality > 1) {
      errs.push('tolerances.min_reference_quality must be in (0, 1]');
    }
  }

  const refs = doc.reference_events;
  if (!Array.isArray(refs)) {
    errs.push('reference_events must be an array');
  } else if (refs.length > MAX_COLLECTION_ITEMS) {
    errs.push(`reference_events must contain at most ${MAX_COLLECTION_ITEMS} entries`);
  } else {
    for (let i = 0; i < refs.length; i++) {
      const ev = refs[i];
      if (!isPlainObject(ev) || !exactKeySet(ev, REF_EVENT_KEYS)) {
        errs.push(`reference_events[${i}] invalid shape`);
        continue;
      }
      if (!isStrictInt(ev.event_id)) errs.push(`reference_events[${i}].event_id must be a non-negative safe integer`);
      if (!isFiniteNum(ev.ref_time_ms) || ev.ref_time_ms < 0) errs.push(`reference_events[${i}].ref_time_ms invalid`);
      if (!isFiniteNum(ev.ref_unc_ms) || ev.ref_unc_ms < 0) errs.push(`reference_events[${i}].ref_unc_ms invalid`);
      if (typeof ev.gps_lock !== 'boolean') errs.push(`reference_events[${i}].gps_lock must be boolean`);
      if (!isFiniteNum(ev.quality) || ev.quality < 0 || ev.quality > 1) errs.push(`reference_events[${i}].quality invalid`);
      if (
        !Array.isArray(ev.flags) ||
        ev.flags.length > MAX_FLAGS_PER_ITEM ||
        !ev.flags.every((f) => typeof f === 'string' && hasAtMostCodePoints(f, MAX_FLAG_LENGTH))
      ) {
        errs.push(
          `reference_events[${i}].flags must contain at most ${MAX_FLAGS_PER_ITEM} strings of at most ${MAX_FLAG_LENGTH} characters`,
        );
      }
    }
  }

  const cams = doc.camera_frames;
  if (!Array.isArray(cams)) {
    errs.push('camera_frames must be an array');
  } else if (cams.length > MAX_COLLECTION_ITEMS) {
    errs.push(`camera_frames must contain at most ${MAX_COLLECTION_ITEMS} entries`);
  } else {
    for (let i = 0; i < cams.length; i++) {
      const fr = cams[i];
      if (!isPlainObject(fr) || !exactKeySet(fr, CAM_FRAME_KEYS)) {
        errs.push(`camera_frames[${i}] invalid shape`);
        continue;
      }
      if (!isStrictInt(fr.frame_seq)) errs.push(`camera_frames[${i}].frame_seq must be a non-negative safe integer`);
      if (!isFiniteNum(fr.cam_time_ms) || fr.cam_time_ms < 0) errs.push(`camera_frames[${i}].cam_time_ms invalid`);
      if (!isFiniteNum(fr.cam_unc_ms) || fr.cam_unc_ms < 0) errs.push(`camera_frames[${i}].cam_unc_ms invalid`);
      if (fr.matched_event_id !== null && !isStrictInt(fr.matched_event_id)) {
        errs.push(`camera_frames[${i}].matched_event_id must be a non-negative safe integer or null`);
      }
      if (
        !Array.isArray(fr.flags) ||
        fr.flags.length > MAX_FLAGS_PER_ITEM ||
        !fr.flags.every((f) => typeof f === 'string' && hasAtMostCodePoints(f, MAX_FLAG_LENGTH))
      ) {
        errs.push(
          `camera_frames[${i}].flags must contain at most ${MAX_FLAGS_PER_ITEM} strings of at most ${MAX_FLAG_LENGTH} characters`,
        );
      }
    }
  }

  if (errs.length > 0) return errs;

  let missingFrameCount = 0;
  for (let i = 1; i < cams.length; i++) {
    if (cams[i].frame_seq <= cams[i - 1].frame_seq) {
      errs.push(`non_monotonic_frame_seq at camera_frames[${i}]`);
    } else {
      missingFrameCount += cams[i].frame_seq - cams[i - 1].frame_seq - 1;
      if (missingFrameCount > MAX_MISSING_FRAME_SEQS) {
        errs.push(`missing frame sequence count exceeds ${MAX_MISSING_FRAME_SEQS} at camera_frames[${i}]`);
        break;
      }
    }
    if (cams[i].cam_time_ms <= cams[i - 1].cam_time_ms) {
      errs.push(`non_monotonic_cam_time at camera_frames[${i}]`);
    }
  }

  const refIdSet = new Set(refs.map((ev) => ev.event_id));
  const claimed = new Set();
  for (let i = 0; i < cams.length; i++) {
    const mid = cams[i].matched_event_id;
    if (mid !== null) {
      if (!refIdSet.has(mid)) {
        errs.push(`camera_frames[${i}].matched_event_id=${mid} not found in reference_events`);
      } else if (claimed.has(mid)) {
        errs.push(`duplicate matched_event_id=${mid} at camera_frames[${i}]`);
      } else {
        claimed.add(mid);
      }
    }
  }

  return errs;
}

function computeMetrics(pairs) {
  const n = pairs.length;
  const rs = pairs.map((p) => p.refTimeMs);
  const ds = pairs.map((p) => p.camTimeMs - p.refTimeMs);
  const us = pairs.map((p) => Math.hypot(p.camUncMs, p.refUncMs));

  let sumD = 0;
  let minRes = Infinity;
  let maxRes = -Infinity;
  let maxAbsRes = 0;
  for (const d of ds) {
    sumD += d;
    if (d < minRes) minRes = d;
    if (d > maxRes) maxRes = d;
    if (Math.abs(d) > maxAbsRes) maxAbsRes = Math.abs(d);
  }
  const meanOffset = sumD / n;

  let ssD = 0;
  let sumU2 = 0;
  for (let i = 0; i < n; i++) {
    const diff = ds[i] - meanOffset;
    ssD += diff * diff;
    sumU2 += us[i] * us[i];
  }
  const sampleVar = ssD / (n - 1);
  const measMeanVar = sumU2 / (n * n);
  const offsetUnc = Math.sqrt((sampleVar / n) + measMeanVar);

  let sumR = 0;
  for (const r of rs) sumR += r;
  const rBar = sumR / n;

  let sXX = 0;
  let sXY = 0;
  for (let i = 0; i < n; i++) {
    const dr = rs[i] - rBar;
    const dd = ds[i] - meanOffset;
    sXX += dr * dr;
    sXY += dr * dd;
  }
  const slope = sXY / sXX;
  const driftPpm = slope * 1e6;

  let sse = 0;
  let uSlopeNum = 0;
  for (let i = 0; i < n; i++) {
    const dr = rs[i] - rBar;
    const pred = meanOffset + slope * dr;
    const err = ds[i] - pred;
    sse += err * err;
    uSlopeNum += (dr * dr) * (us[i] * us[i]);
  }
  const fitRms = Math.sqrt(sse / n);
  const sFitSq = sse / (n - 2);
  const uSlopeMeasSq = uSlopeNum / (sXX * sXX);
  const driftUncPpm = Math.sqrt((sFitSq / sXX) + uSlopeMeasSq) * 1e6;

  const spanMs = rs[n - 1] - rs[0];
  const driftExcursionMs = slope * spanMs;

  return {
    mean_offset_ms: round6(meanOffset),
    offset_unc_ms: round6(offsetUnc),
    min_residual_ms: round6(minRes),
    max_residual_ms: round6(maxRes),
    max_abs_residual_ms: round6(maxAbsRes),
    drift_rate_ppm: round6(driftPpm),
    drift_unc_ppm: round6(driftUncPpm),
    fit_rms_ms: round6(fitRms),
    span_ms: round6(spanMs),
    drift_excursion_ms: round6(driftExcursionMs),
  };
}

export function verifyRecord(doc) {
  const schemaErrors = validateRecord(doc);
  if (schemaErrors.length > 0) {
    const ds = isPlainObject(doc) && typeof doc.dataset_id === 'string' ? doc.dataset_id : null;
    const prov = isPlainObject(doc) && typeof doc.provenance === 'string' ? doc.provenance : null;
    return makeSchemaError(schemaErrors, ds, prov);
  }

  const refs = doc.reference_events;
  const cams = doc.camera_frames;
  const tol = doc.tolerances;

  const refFaults = new Set();
  const seenRefIds = new Set();
  for (let i = 0; i < refs.length; i++) {
    const ev = refs[i];
    if (seenRefIds.has(ev.event_id)) refFaults.add('duplicate_event_id');
    seenRefIds.add(ev.event_id);
    if (i >= 1) {
      if (ev.event_id <= refs[i - 1].event_id) refFaults.add('non_monotonic_event_id');
      if (ev.ref_time_ms <= refs[i - 1].ref_time_ms) refFaults.add('non_monotonic_ref_time');
    }
    if (!ev.gps_lock) refFaults.add('gps_unlocked');
    if (ev.quality < tol.min_reference_quality) refFaults.add('low_reference_quality');
    for (const flag of ev.flags) {
      if (BAD_REF_FLAGS.has(flag.trim().toUpperCase())) {
        refFaults.add('corrupt_reference_flag');
      }
    }
  }

  if (refFaults.size > 0) {
    return {
      schema: SCHEMA_ID,
      reader: READER_ID,
      dataset_id: doc.dataset_id,
      provenance: doc.provenance,
      valid_schema: true,
      verdict: 'UNRELIABLE_REFERENCE',
      matched_count: 0,
      reference_count: refs.length,
      camera_frame_count: cams.length,
      reference_faults: [...refFaults].sort(),
      missing_frame_seqs: [],
      unmatched_reference_ids: [],
      schema_errors: [],
      metrics: null,
    };
  }

  const refById = new Map(refs.map((ev) => [ev.event_id, ev]));
  const matchedPairs = [];
  const matchedRefIds = new Set();
  for (const fr of cams) {
    if (fr.matched_event_id !== null) {
      const ev = refById.get(fr.matched_event_id);
      matchedRefIds.add(fr.matched_event_id);
      matchedPairs.push({
        eventId: fr.matched_event_id,
        refTimeMs: ev.ref_time_ms,
        refUncMs: ev.ref_unc_ms,
        camTimeMs: fr.cam_time_ms,
        camUncMs: fr.cam_unc_ms,
      });
    }
  }
  matchedPairs.sort((a, b) => a.eventId - b.eventId);

  const missingFrameSeqs = [];
  for (let i = 1; i < cams.length; i++) {
    const prev = cams[i - 1].frame_seq;
    const cur = cams[i].frame_seq;
    if (cur - prev > 1) {
      for (let s = prev + 1; s < cur; s++) missingFrameSeqs.push(s);
    }
  }

  const unmatchedRefIds = refs
    .map((ev) => ev.event_id)
    .filter((id) => !matchedRefIds.has(id))
    .sort((a, b) => a - b);

  const matchedCount = matchedPairs.length;
  const metrics = matchedCount >= 3 ? computeMetrics(matchedPairs) : null;
  if (metrics !== null && !Object.values(metrics).every(Number.isFinite)) {
    return makeSchemaError(
      ['timestamp magnitudes exceed double-precision metric arithmetic'], doc.dataset_id, doc.provenance,
    );
  }

  let verdict;
  if (
    refs.length < tol.min_valid_matches ||
    cams.length === 0 ||
    (matchedCount < tol.min_valid_matches && missingFrameSeqs.length === 0 && unmatchedRefIds.length === 0)
  ) {
    verdict = 'INSUFFICIENT_DATA';
  } else if (missingFrameSeqs.length > 0 || unmatchedRefIds.length > 0) {
    verdict = 'MISSING_FRAME';
  } else if (matchedCount < tol.min_valid_matches || metrics === null) {
    verdict = 'INSUFFICIENT_DATA';
  } else if (Math.abs(metrics.drift_rate_ppm) > tol.max_drift_rate_ppm) {
    verdict = 'DRIFT_DETECTED';
  } else if (metrics.fit_rms_ms > tol.max_residual_rms_ms) {
    verdict = 'UNRELIABLE_REFERENCE';
    refFaults.add('excess_residual_rms_scatter');
  } else if (Math.abs(metrics.mean_offset_ms) > tol.max_abs_offset_ms) {
    verdict = 'FIXED_OFFSET';
  } else if (metrics.max_abs_residual_ms > tol.max_abs_offset_ms) {
    verdict = 'UNRELIABLE_REFERENCE';
    refFaults.add('point_residual_exceeds_tolerance');
  } else {
    verdict = 'CONSISTENT';
  }

  return {
    schema: SCHEMA_ID,
    reader: READER_ID,
    dataset_id: doc.dataset_id,
    provenance: doc.provenance,
    valid_schema: true,
    verdict,
    matched_count: matchedCount,
    reference_count: refs.length,
    camera_frame_count: cams.length,
    reference_faults: [...refFaults].sort(),
    missing_frame_seqs: missingFrameSeqs,
    unmatched_reference_ids: unmatchedRefIds,
    schema_errors: [],
    metrics,
  };
}

export function verifyJsonText(rawText) {
  if (typeof rawText !== 'string') {
    return makeSchemaError(['JSON input must be text']);
  }
  if (Buffer.byteLength(rawText, 'utf8') > MAX_RECORD_BYTES) {
    return makeSchemaError([`Input exceeds ${MAX_RECORD_BYTES} UTF-8 bytes`]);
  }
  let parsed;
  try {
    parsed = JSON.parse(rawText);
  } catch (err) {
    return makeSchemaError([`JSON parse error: ${err.message}`]);
  }
  return verifyRecord(parsed);
}

function readBoundedUtf8(fd) {
  const raw = Buffer.alloc(MAX_RECORD_BYTES + 1);
  let total = 0;
  while (total < raw.length) {
    const count = fs.readSync(fd, raw, total, raw.length - total, null);
    if (count === 0) break;
    total += count;
  }
  if (total > MAX_RECORD_BYTES) {
    return { text: null, error: `Input exceeds ${MAX_RECORD_BYTES} UTF-8 bytes` };
  }
  try {
    return { text: new TextDecoder('utf-8', { fatal: true }).decode(raw.subarray(0, total)), error: null };
  } catch (err) {
    return { text: null, error: `Input is not valid UTF-8: ${err.message}` };
  }
}

function main() {
  const args = process.argv.slice(2);
  let input;
  if (args.includes('--stdin')) {
    input = readBoundedUtf8(0);
  } else if (args.length === 1) {
    let fd;
    try {
      fd = fs.openSync(args[0], 'r');
      input = readBoundedUtf8(fd);
    } catch (err) {
      const rep = makeSchemaError([`File read error: ${err.message}`]);
      process.stdout.write(`${JSON.stringify(rep, null, 2)}\n`);
      process.exitCode = 2;
      return;
    } finally {
      if (fd !== undefined) fs.closeSync(fd);
    }
  } else {
    process.stderr.write('Usage: node independent_reader.mjs <file.json> | --stdin\n');
    process.exit(2);
  }

  const report = input.error === null ? verifyJsonText(input.text) : makeSchemaError([input.error]);
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
  process.exit(report.valid_schema ? 0 : 2);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main();
}
