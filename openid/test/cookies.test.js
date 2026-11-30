"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { serializeCookie, readCookie } = require("../cookies");

test("serializes HttpOnly SameSite cookies and Secure on HTTPS", () => {
  const value = serializeCookie("cybra_session", "a.b c", 60, { secure: true });
  assert.match(value, /^cybra_session=a\.b%20c;/);
  assert.match(value, /HttpOnly/);
  assert.match(value, /SameSite=Lax/);
  assert.match(value, /Secure/);
  assert.match(value, /Max-Age=60/);
});

test("does not set Secure for localhost HTTP", () => {
  const value = serializeCookie("oauth_state", "state", 600);
  assert.doesNotMatch(value, /; Secure/);
});

test("reads the requested cookie without confusing similar names", () => {
  const req = { headers: { cookie: "other=x; cybra_session=hello%20world; cybra_session_extra=no" } };
  assert.equal(readCookie(req, "cybra_session"), "hello world");
});

test("rejects malformed encoded cookie values and oversized headers", () => {
  assert.equal(readCookie({ headers: { cookie: "cybra_session=%ZZ" } }, "cybra_session"), null);
  assert.equal(readCookie({ headers: { cookie: "x".repeat(8193) } }, "cybra_session"), null);
});

test("rejects invalid cookie names and max ages", () => {
  assert.throws(() => serializeCookie("bad;name", "x", 1));
  assert.throws(() => serializeCookie("name", "x", -1));
});
