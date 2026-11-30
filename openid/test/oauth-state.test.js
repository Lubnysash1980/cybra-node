"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const createOAuthState = require("../oauth-state");

test("signed OAuth state verifies and can be consumed once", () => {
  const state = createOAuthState("test-secret-with-at-least-32-characters");
  const raw = "a".repeat(64);
  const signed = state.signState(raw);
  assert.equal(state.verifyState(signed), true);
  assert.equal(state.consumeOAuthState(raw), true);
  assert.equal(state.consumeOAuthState(raw), false);
});

test("tampered and malformed OAuth state is rejected", () => {
  const state = createOAuthState("test-secret-with-at-least-32-characters");
  const signed = state.signState("b".repeat(64));
  assert.equal(state.verifyState(signed + "x"), false);
  assert.equal(state.verifyState("not-a-state"), false);
});
