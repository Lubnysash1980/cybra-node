# CYBRA Chat

Local-first text chat UI and server-side AI provider adapter.

## Run in Termux

Set the API key in the shell environment (do not put it in Git or the web page), then run:

```bash
export OPENAI_API_KEY='...'
bash modules/module_501_cybra_chat/main.sh
```

Open `http://127.0.0.1:8788/`. Health endpoint: `/health`.

Optional settings: `CYBRA_CHAT_MODEL`, `CYBRA_CHAT_PORT`, `CYBRA_CHAT_API_URL`, `CYBRA_ROOT`.

## Safety and current scope

- Binds to loopback by default; remote binding is blocked unless explicitly enabled behind an authenticated HTTPS proxy.
- The API key remains on the server and is never sent to browser JavaScript.
- Prompts and responses are not written to server logs or persistent storage.
- Request size, message count, and per-message length are bounded.
- This first implementation is text chat only. Image/video generation, discussions, culture, and film features are separate roadmap capabilities and need their own providers/data sources.
- The service does not execute shell commands or modify the CYBRA repository.
