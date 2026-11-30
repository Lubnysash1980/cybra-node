# CYBRA CHAT — stage 1
Local single-user test room; no external access, no AI provider, no uploads, no authentication. All local clients share one history. Do not publish via tunnel or reverse proxy. No personal information should be used in the test.
Node.js 22+; no npm install needed.
- Test: node --test chat/server.test.cjs
- Start: node chat/server.cjs
- UI: http://127.0.0.1:8790
- Health: curl http://127.0.0.1:8790/health
- Optional PM2: pm2 start chat/ecosystem.config.cjs
- Stop: pm2 stop cybra-chat-test
History is stored outside the repository in ~/.local/share/cybra-chat/messages.json, last 1000 messages. Single process only. No automatic deployment.
Existing taxi module 231 is a placeholder, not this service. Integration with bar menu, contract catalog, OpenID, and NEURO needs a separate review. Production requires authenticated isolated rooms, retention/deletion controls, abuse prevention, TLS, backup and tests. Voice/video/file support not yet implemented.
