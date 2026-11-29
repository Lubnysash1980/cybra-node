# CYBRA GitHub OAuth / OpenID

GitHub OAuth login and first-time user registration for the CYBRA node. The server stores a minimal local user profile in `openid/data/users.json`; it does not store GitHub access tokens.

## Requirements
- Node.js 18+ (Node 20+ recommended)
- GitHub OAuth App

## Configure
1. From the repository root, copy `openid/.env.example` to `openid/.env`.
2. Create an OAuth App in GitHub Developer settings.
3. Set the callback URL to exactly `BASE_URL/auth/github/callback`.
4. Fill in `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, and a random `JWT_SECRET` of at least 32 characters.
5. Keep `openid/.env` private; never commit credentials.

## Run in Termux
```sh
cd ~/CYBRA
npm install
cp openid/.env.example openid/.env
nano openid/.env
npm run oauth
```

In another Termux session:
```sh
curl -i http://127.0.0.1:8787/health
```

Open `http://127.0.0.1:8787/auth/github` in a browser to register or sign in.
- `GET /health` — health check
- `GET /auth/github` — start OAuth
- `GET /auth/github/callback` — validate OAuth response and create/update local user
- `GET /api/me` — authenticated profile
- `POST /auth/logout` — clear session cookie

## Security and deployment
- OAuth state is signed and checked on callback; requests are rate-limited.
- GitHub access token is used server-side only to read the profile and is not persisted or returned.
- Session is an HttpOnly, SameSite=Lax cookie; HTTPS deployments also set Secure.
- Local bind is `127.0.0.1`. For public use, deploy behind HTTPS with a reviewed reverse proxy; do not expose the Termux development server directly.
- This module authenticates GitHub identity. CYBRA roles, node permissions, and contract permissions must be implemented separately before granting privileged access.
