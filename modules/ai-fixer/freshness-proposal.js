'use strict';
// Pure staging adapter. This is not an executor task or a Redis message.
const MODULE = /^module_[0-9]+_[A-Za-z0-9_]+$/;
function makeProposals(rows) {
  if (!Array.isArray(rows) || rows.length > 1000) {
    throw new TypeError('invalid component inventory');
  }
  const byId = new Map();
  for (const row of rows) {
    if (!row || typeof row.component_id !== 'string' ||
        row.component_id.length > 128 || !MODULE.test(row.component_id) ||
        !['current', 'review_due'].includes(row.status)) {
      throw new TypeError('invalid component record');
    }
    const id = 'freshness.' + row.component_id;
    if (byId.has(id)) throw new TypeError('duplicate component record');
    byId.set(id, row);
  }
  return [...byId.entries()].filter(([, row]) => row.status === 'review_due')
    .map(([id, row]) => ({
      diagnostic_id: id,
      component_id: row.component_id,
      category: 'component_freshness',
      disposition: 'review_required',
      auto_execute: false,
      completed: false
    })).sort((a,b) => a.diagnostic_id.localeCompare(b.diagnostic_id, 'en'));
}
module.exports = { makeProposals };
