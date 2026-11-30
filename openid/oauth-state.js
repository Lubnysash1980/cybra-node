"use strict";

const crypto = require("crypto");

module.exports = function createOAuthState(secret) {
  const usedOAuthStates = new Map();

  function signState(state) {
    const issuedAt = Date.now().toString();
    const payload = state + "." + issuedAt;
    const signature = crypto.createHmac("sha256", secret)
      .update(payload).digest("hex");
    return payload + "." + signature;
  }

  function verifyState(value) {
    if (typeof value !== "string") return false;
    const parts = value.split(".");
    if (parts.length !== 3) return false;
    const [state, issuedAt, signature] = parts;
    if (!/^[a-f0-9]{64}$/i.test(state) ||
        !/^\d{13}$/.test(issuedAt) ||
        !/^[a-f0-9]{64}$/i.test(signature)) {
      return false;
    }
    const age = Date.now() - Number(issuedAt);
    if (age < -30000 || age > 10 * 60 * 1000) return false;
    const payload = state + "." + issuedAt;
    const expected = crypto.createHmac("sha256", secret)
      .update(payload).digest();
    const actual = Buffer.from(signature, "hex");
    return actual.length === expected.length &&
      crypto.timingSafeEqual(actual, expected);
  }

  function consumeOAuthState(state) {
    const now = Date.now();
    for (const [used, expiresAt] of usedOAuthStates) {
      if (expiresAt <= now) usedOAuthStates.delete(used);
    }
    if (usedOAuthStates.has(state)) return false;
    usedOAuthStates.set(state, now + 10 * 60 * 1000);
    return true;
  }

  return { signState, verifyState, consumeOAuthState };
};
