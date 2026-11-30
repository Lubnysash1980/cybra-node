"""Offline Telegram command simulator. No API or tokens."""
import argparse
import json

def route(message):
    if not isinstance(message, dict) or set(message) != {"text"}:
        raise ValueError("expected mock text message")
    text = message["text"]
    if not isinstance(text, str) or len(text) > 256:
        raise ValueError("invalid mock text")
    replies = {"/start": "CYBRA demo", "/help": "/start /help /status", "/status": "OFFLINE_TEST_ONLY"}
    return {"text": replies.get(text.strip(), "Unknown command"), "network": False}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", nargs="?", default="/status")
    print(json.dumps(route({"text":p.parse_args().command})))

if __name__ == "__main__":
    main()
