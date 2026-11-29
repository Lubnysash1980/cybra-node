# CYBRA GitHub OAuth / OpenID

GitHub OAuth login and first-time registration for the CYBRA node.

## Requirements
- Node.js 18.17+ (Node 20+ recommended; the service uses built-in fetch and AbortSignal.timeout).
- A GitHub OAuth App.

## Local setup in Termux
From the repository root:

```sh
cd ~/CYBRA
cp openid/.env.example openid/.env
node -e "const fs=require('fs'),c=require('crypto');const p='openid/.env';let s=fs.readFileSync(p,'utf8');s=s.replace(/^JWT_SECRET=.*$/m,'JWT_SECRET='+c.randomBytes(48).toString('hex'));fs.writeFileSync(p,s,{mode:0o600});"
chmod 600 openid/.env
```

Edit `openid/.env` and set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`. For local-only testing keep:

- `BASE_URL=http://127.0.0.1:8787`
- GitHub OAuth App callback URL: `http://127.0.0.1:8787/auth/github/callback`

Install and run:

```sh
npm install
npm run oauth
```

In another Termux session:

```sh
curl -fsS http://127.0.0.1:8787/health
```

Open `http://127.0.0.1:8787/` in the same device browser and select **Увійти або зареєструватися через GitHub**. A localhost callback is suitable for local testing when the browser and CYBRA server run on the same device. The user's browser must be able to reach the callback URL. For access from another device or over the internet, deploy behind a properly configured HTTPS reverse proxy or trusted tunnel.

## Public deployment
- Set `BASE_URL` to the exact public HTTPS origin, without a path or trailing route.
- Set the GitHub OAuth App callback URL to `BASE_URL/auth/github/callback` exactly.
- Set `HOST=127.0.0.1` when a reverse proxy runs on the same machine. Only bind to `0.0.0.0` when the deployment network and firewall are deliberately configured.
- Keep `openid/.env` private and never commit OAuth credentials.
- Back up `openid/data/users.json` securely; it contains account profile records.

## Routes
- `GET /health` — health check.
- `GET /auth/github` — start OAuth.
- `GET /auth/github/callback` — validate state, exchange code, and create/update the local user.
- `GET /api/me` — authenticated profile.
- `POST /auth/logout` — clear session cookie.

## Security notes
- OAuth state is HMAC-signed and checked on callback.
- The GitHub access token is used only server-side and is not stored.
- Sessions use HttpOnly, SameSite=Lax cookies; HTTPS deployments also set Secure.
- Session JWTs are restricted to HS256 and validated for issuer and audience.
- User records are written with restrictive local file permissions.
- This module authenticates GitHub identity only. Do not grant node, wallet, contract, or administrator privileges until a separate authorization/roles policy is implemented and reviewed.
