'use strict';
const { makeProposals } = require('./freshness-proposal');
const ID = /^freshness\.module_[0-9]+_[A-Za-z0-9_]+$/;
const MAX = 1000;

// Pure reconciliation with the existing scheduler's pending-ID checkpoint.
// Caller must supply a trusted, versioned checkpoint. No new queue or I/O.
function reconcile(rows, pendingIds) {
  if (!Array.isArray(pendingIds) || pendingIds.length > MAX) {
    throw new TypeError('invalid checkpoint');
  }
  const previous = new Set();
  for (const id of pendingIds) {
    if (typeof id !== 'string' || id.length > 138 || !ID.test(id) || previous.has(id)) {
      throw new TypeError('invalid checkpoint ID');
    }
    previous.add(id);
  }
  const proposals = makeProposals(rows);
  const observed = new Set(proposals.map(p => p.diagnostic_id));
  const pending = new Set([...previous, ...observed]);
  if (pending.size > MAX) throw new RangeError('checkpoint capacity exceeded');
  const ordered = ids => [...ids].sort();
  return {
    new_proposals: proposals.filter(p => !previous.has(p.diagnostic_id)),
    repeated_ids: ordered([...observed].filter(id => previous.has(id))),
    // Missing or no longer due is not trusted completion evidence.
    unconfirmed_ids: ordered([...previous].filter(id => !observed.has(id))),
    pending_ids: ordered(pending),
    completed_count: 0
  };
}
module.exports = { reconcile };
