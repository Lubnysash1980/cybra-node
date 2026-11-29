# CYBRA GitHub OAuth

Minimal Node.js OAuth login service using a GitHub OAuth App and Node.js built-in HTTP/fetch APIs.

## Requirements
- Node.js 18+ (Node 20+ recommended)
- GitHub OAuth App

## Configure
1. Copy `.env.example` to `.env`.
2. Create an OAuth App in GitHub Developer settings.
3. Set callback URL to exactly `BASE_URL/auth/github/callback`.
4. Fill `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, and random `JWT_SECRET` (at least 32 characters).
5. Keep `.env` private. Never commit secrets.

## Run in Termux
```sh
cd ~/CYBRA
cp openid/.env.example openid/.env
nano openid/.env
npm run oauth
```

Check health in another Termux session:
```sh
curl -i http://127.0.0.1:8787/health
```

Open `http://127.0.0.1:8787/auth/github` in a browser.
Endpoints: `GET /health`, `GET /auth/github`, `GET /auth/github/callback`, `GET /auth/me`, `POST /auth/logout`.

## Security
- GitHub access token is used only server-side to read the profile; it is not returned to the browser or stored.
- Session cookie is HttpOnly, SameSite=Lax, signed, and expires after 8 hours.
- For public deployment, use HTTPS and set `BASE_URL` to the public HTTPS origin. Do not expose a local Termux server directly to the internet without a reviewed deployment setup.
- This first module authenticates GitHub identity only. Database accounts and CYBRA node/contract permissions are separate future work.
