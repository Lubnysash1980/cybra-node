"use strict";

require("dotenv").config({ path: require("path").join(__dirname, ".env") });

const express = require("express");
const jwt = require("jsonwebtoken");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const rateLimit = require("express-rate-limit");

const app = express();
app.disable("x-powered-by");
app.disable("etag");

const PORT = Number(process.env.PORT || 8787);
const HOST = process.env.HOST || "127.0.0.1";
const DB_DIR = path.join(__dirname, "data");
const DB = path.join(DB_DIR, "users.json");
const JWT_SECRET = process.env.JWT_SECRET || "";
const CLIENT_ID = process.env.GITHUB_CLIENT_ID || "";
const CLIENT_SECRET = process.env.GITHUB_CLIENT_SECRET || "";

let BASE_URL;
try {
  const parsed = new URL(process.env.BASE_URL || "");
  if (parsed.username || parsed.password || parsed.search || parsed.hash ||
      (parsed.pathname !== "/" && parsed.pathname !== "")) {
    throw new Error("BASE_URL must be an origin without path, query, or credentials");
  }
  if (parsed.protocol !== "https:" &&
      !(parsed.protocol === "http:" && ["localhost", "127.0.0.1"].includes(parsed.hostname))) {
    throw new Error("BASE_URL must use HTTPS (HTTP is allowed only for localhost)");
  }
  BASE_URL = parsed.origin;
} catch (error) {
  console.error("CYBRA OPEN ID: invalid BASE_URL:", error.message);
  process.exit(1);
}

if (!Number.isInteger(PORT) || PORT < 1 || PORT > 65535 ||
    !JWT_SECRET || JWT_SECRET.length < 32 ||
    !CLIENT_ID || !CLIENT_SECRET) {
  console.error("CYBRA OPEN ID: configure PORT, JWT_SECRET (32+ chars), GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET");
  process.exit(1);
}

const CALLBACK_URL = BASE_URL + "/auth/github/callback";
const COOKIE_SECURE = BASE_URL.startsWith("https://");
const SESSION_COOKIE = "cybra_session";
const STATE_COOKIE = "cybra_oauth_state";

fs.mkdirSync(DB_DIR, { recursive: true, mode: 0o700 });
try { fs.chmodSync(DB_DIR, 0o700); } catch {}
if (!fs.existsSync(DB)) fs.writeFileSync(DB, "[]", { mode: 0o600 });
try { fs.chmodSync(DB, 0o600); } catch {}

app.use(express.json({ limit: "16kb", type: "application/json" }));
app.use((req, res, next) => {
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "no-referrer");
  next();
});

app.use(rateLimit({
  windowMs: 15 * 60 * 1000,
  limit: 60,
  standardHeaders: true,
  legacyHeaders: false
}));

function cookie(name, value, maxAge) {
  return name + "=" + value +
    "; HttpOnly; SameSite=Lax; Path=/; Max-Age=" + maxAge +
    (COOKIE_SECURE ? "; Secure" : "");
}

function appendCookie(res, value) {
  const current = res.getHeader("Set-Cookie");
  if (!current) {
    res.setHeader("Set-Cookie", value);
    return;
  }
  const values = Array.isArray(current) ? current : [current];
  res.setHeader("Set-Cookie", [...values, value]);
}

function getCookie(req, name) {
  const raw = req.headers.cookie || "";
  const item = raw.split(";").map(x => x.trim())
    .find(x => x.startsWith(name + "="));
  return item ? item.slice(name.length + 1) : "";
}

function signState(state) {
  const signature = crypto.createHmac("sha256", JWT_SECRET)
    .update(state).digest("hex");
  return state + "." + signature;
}

function verifyState(value) {
  if (typeof value !== "string") return false;
  const parts = value.split(".");
  if (parts.length !== 2 || !/^[a-f0-9]{64}$/.test(parts[1])) return false;
  const expected = Buffer.from(
    crypto.createHmac("sha256", JWT_SECRET).update(parts[0]).digest("hex"),
    "hex"
  );
  const actual = Buffer.from(parts[1], "hex");
  return actual.length === expected.length &&
    crypto.timingSafeEqual(actual, expected);
}

function loadUsers() {
  const value = JSON.parse(fs.readFileSync(DB, "utf8"));
  if (!Array.isArray(value)) throw new Error("User database format is invalid");
  return value;
}

function saveUsers(users) {
  const tmp = DB + "." + process.pid + ".tmp";
  fs.writeFileSync(tmp, JSON.stringify(users, null, 2), { mode: 0o600 });
  try { fs.chmodSync(tmp, 0o600); } catch {}
  fs.renameSync(tmp, DB);
  try { fs.chmodSync(DB, 0o600); } catch {}
}

function auth(req, res, next) {
  const token = getCookie(req, SESSION_COOKIE);
  try {
    if (!token) throw new Error("No session");
    req.user = jwt.verify(token, JWT_SECRET, {
      algorithms: ["HS256"],
      issuer: "cybra-open-id",
      audience: "cybra"
    });
    next();
  } catch {
    res.status(401).json({ error: "Authentication required" });
  }
}

app.get("/health", (req, res) => {
  res.status(200).json({ service: "CYBRA OPEN ID", status: "online" });
});

app.get("/auth/github", (req, res) => {
  const state = crypto.randomBytes(32).toString("hex");
  appendCookie(res, cookie(STATE_COOKIE, signState(state), 600));

  const url = new URL("https://github.com/login/oauth/authorize");
  url.searchParams.set("client_id", CLIENT_ID);
  url.searchParams.set("redirect_uri", CALLBACK_URL);
  url.searchParams.set("scope", "read:user user:email");
  url.searchParams.set("state", state);
  res.redirect(302, url.toString());
});

app.get("/auth/github/callback", async (req, res) => {
  try {
    if (req.query.error) {
      res.setHeader("Set-Cookie", cookie(STATE_COOKIE, "", 0));
      return res.status(400).send("GitHub authorization was cancelled or denied");
    }

    const stateCookie = getCookie(req, STATE_COOKIE);
    const state = req.query.state;
    const cookieState = stateCookie.split(".")[0];

    if (typeof state !== "string" || !stateCookie ||
        !verifyState(stateCookie) || cookieState !== state) {
      res.setHeader("Set-Cookie", cookie(STATE_COOKIE, "", 0));
      return res.status(403).send("Invalid or expired OAuth state");
    }

    res.setHeader("Set-Cookie", cookie(STATE_COOKIE, "", 0));
    if (typeof req.query.code !== "string" || !req.query.code) {
      return res.status(400).send("Missing OAuth code");
    }

    const tokenResponse = await fetch(
      "https://github.com/login/oauth/access_token",
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
          "User-Agent": "CYBRA-OPEN-ID"
        },
        body: JSON.stringify({
          client_id: CLIENT_ID,
          client_secret: CLIENT_SECRET,
          code: req.query.code,
          redirect_uri: CALLBACK_URL
        }),
        signal: AbortSignal.timeout(15000)
      }
    );

    if (!tokenResponse.ok) {
      return res.status(502).send("GitHub token service unavailable");
    }
    const tokenData = await tokenResponse.json();
    if (!tokenData.access_token) {
      console.warn("GitHub OAuth token exchange rejected:", tokenData.error || "unknown error");
      return res.status(401).send("GitHub authorization failed");
    }

    const githubResponse = await fetch("https://api.github.com/user", {
      headers: {
        Authorization: "Bearer " + tokenData.access_token,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "CYBRA-OPEN-ID"
      },
      signal: AbortSignal.timeout(15000)
    });

    if (!githubResponse.ok) {
      return res.status(401).send("Cannot verify GitHub account");
    }

    const gh = await githubResponse.json();
    if (!Number.isSafeInteger(gh.id) || typeof gh.login !== "string") {
      return res.status(502).send("GitHub returned an invalid account profile");
    }

    const now = new Date().toISOString();
    const users = loadUsers();
    let user = users.find(item => item.github_id === gh.id);

    if (!user) {
      user = {
        id: crypto.randomUUID(),
        github_id: gh.id,
        login: gh.login,
        avatar: typeof gh.avatar_url === "string" ? gh.avatar_url : null,
        profile_url: typeof gh.html_url === "string" ? gh.html_url : null,
        created_at: now,
        last_login: now
      };
      users.push(user);
    } else {
      user.login = gh.login;
      user.avatar = typeof gh.avatar_url === "string" ? gh.avatar_url : null;
      user.profile_url = typeof gh.html_url === "string" ? gh.html_url : null;
      user.last_login = now;
    }

    saveUsers(users);
    const session = jwt.sign({
      sub: user.id,
      github_id: user.github_id,
      login: user.login
    }, JWT_SECRET, {
      algorithm: "HS256",
      expiresIn: "12h",
      issuer: "cybra-open-id",
      audience: "cybra"
    });

    res.setHeader("Set-Cookie", cookie(SESSION_COOKIE, session, 43200));
    return res.redirect(302, "/");
  } catch (error) {
    console.error("OAuth callback error:", error.message);
    return res.status(500).send("CYBRA authorization error");
  }
});

app.get("/api/me", auth, (req, res) => {
  const user = loadUsers().find(item => item.id === req.user.sub);
  if (!user) return res.status(404).json({ error: "User not found" });
  res.json({
    authenticated: true,
    user: {
      id: user.id,
      github_id: user.github_id,
      login: user.login,
      avatar: user.avatar,
      profile_url: user.profile_url,
      created_at: user.created_at,
      last_login: user.last_login
    }
  });
});

app.post("/auth/logout", (req, res) => {
  res.setHeader("Set-Cookie", cookie(SESSION_COOKIE, "", 0));
  res.status(200).json({ status: "logged_out" });
});

app.get("/", (req, res) => {
  res.type("html").send(`<!doctype html>
<html lang="uk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CYBRA OPEN ID</title>
</head>
<body>
<main>
<h1>CYBRA OPEN ID</h1>
<p><a href="/auth/github">Увійти або зареєструватися через GitHub</a></p>
<p><a href="/api/me">Мій профіль (потрібен вхід)</a></p>
<button id="logout" type="button">Вийти</button>
<p id="status" role="status"></p>
</main>
<script>
document.getElementById("logout").addEventListener("click", async () => {
  const response = await fetch("/auth/logout", { method: "POST" });
  document.getElementById("status").textContent =
    response.ok ? "Сесію завершено." : "Не вдалося завершити сесію.";
});
</script>
</body>
</html>`);
});

const server = app.listen(PORT, HOST, () => {
  console.log("CYBRA OPEN ID listening on " + HOST + ":" + PORT);
  console.log("OAuth callback: " + CALLBACK_URL);
});

function shutdown() {
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 5000).unref();
}
process.on("SIGTERM", shutdown);
process.on("SIGINT", shutdown);
