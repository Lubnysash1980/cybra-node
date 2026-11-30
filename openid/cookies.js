"use strict";

function serializeCookie(name, value, maxAgeSeconds, options = {}) {
  if (!/^[A-Za-z0-9_-]+$/.test(name)) throw new TypeError("invalid cookie name");
  const maxAge = Number(maxAgeSeconds);
  if (!Number.isFinite(maxAge) || maxAge < 0) throw new TypeError("invalid cookie max-age");
  const parts = [
    `${name}=${encodeURIComponent(String(value))}`,
    "Path=/",
    "HttpOnly",
    "SameSite=Lax",
    `Max-Age=${Math.floor(maxAge)}`
  ];
  if (options.secure) parts.push("Secure");
  return parts.join("; ");
}

function readCookie(req, name) {
  const header = req && req.headers && req.headers.cookie;
  if (typeof header !== "string" || header.length > 8192) return null;
  for (const item of header.split(";")) {
    const index = item.indexOf("=");
    if (index < 0 || item.slice(0, index).trim() !== name) continue;
    try {
      return decodeURIComponent(item.slice(index + 1).trim());
    } catch {
      return null;
    }
  }
  return null;
}

module.exports = { serializeCookie, readCookie };
