'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { makeProposals } = require('./freshness-proposal');
const a = {component_id:'module_405_task_engine', status:'review_due'};
const b = {component_id:'module_128_dashboard', status:'current'};
test('only review-due components produce staging proposals', () => {
  const result = makeProposals([a,b]);
  assert.equal(result.length,1);
  assert.equal(result[0].diagnostic_id,'freshness.module_405_task_engine');
  assert.equal(result[0].auto_execute,false);
  assert.equal(result[0].completed,false);
  assert.equal(result[0].disposition,'review_required');
});
test('stable IDs do not depend on order or age', () => {
  const c = {...b,status:'review_due'};
  assert.deepEqual(makeProposals([a,c]),makeProposals([c,{...a,code_age_days:90}]));
});
test('reject duplicate and invalid inventory', () => {
  assert.throws(()=>makeProposals([a,a]),TypeError);
  assert.throws(()=>makeProposals([{...a,component_id:'../other'}]),TypeError);
  assert.throws(()=>makeProposals([{...a,status:'unknown'}]),TypeError);
});
test('untrusted fields never become executor instructions', () => {
  const result = makeProposals([{...a,type:'example',action:'example',target:'example',auto_execute:true}])[0];
  assert.equal(result.auto_execute,false);
  for (const key of ['type','action','kind','target']) assert.equal(Object.hasOwn(result,key),false);
});
