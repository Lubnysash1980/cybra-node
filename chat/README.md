# CYBRA Chat

CYBRA Chat runs on the same device as the browser. It supports a local shared room and private rooms with separate message histories. The server binds to loopback. Use a single process and keep the service off public proxies and tunnels.

## Run

Use Node.js 22 or later. Chat itself has no npm dependencies.

```sh
node --test chat/server.test.cjs
node chat/server.cjs
```

In the CYBRA bar menu, select **CYBRA Chat** to start it in the terminal. Open http://127.0.0.1:8790. Health is at `/health`. Set `CYBRA_CHAT_PORT` to change the port. For optional local supervision use `pm2 start chat/ecosystem.config.cjs` and `pm2 stop cybra-chat-test`.

## Private rooms

Select **Створити** and save the room key. To reopen a room, enter its key and select **Відкрити**. Anyone with the key and access to the local service can open the room. Keep the key private. Chat does not store it in browser storage or put it in URLs. Losing the key means losing access through the chat interface.

The service keeps the last 1,000 messages per room under `~/.local/share/cybra-chat/`. The existing shared history stays in `messages.json`. Private histories are stored in `rooms/`, with filenames derived from room keys. Messages are stored as plaintext files owned by the service user.

## CYBRA ID

Start the compatible CYBRA GitHub OAuth service on the same device and use `127.0.0.1` for both services in the browser. Start chat with the configured CYBRA ID port:

```sh
CYBRA_CHAT_ID_PORT=8787 node chat/server.cjs
```

Follow **Увійти через CYBRA ID** and return to the chat tab after signing in. In this mode every room read, write and creation checks the current session with the local CYBRA ID `/api/me` endpoint. Private rooms require a valid session and room key. The legacy shared history is inaccessible in this mode. New messages show the login confirmed by CYBRA ID.

NEURO, remote deployment, and audio, video and file sharing require their own integration.
