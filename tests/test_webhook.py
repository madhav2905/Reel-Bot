from types import SimpleNamespace

from fastapi.testclient import TestClient
from telegram import Update

import main
from bot.webhook import build_webhook_application

SECRET = "s3cret"
HEADER = "X-Telegram-Bot-Api-Secret-Token"

# A fake Telegram update (same shape Telegram sends)
UPDATE = {
    "update_id": 1,
    "message": {
        "message_id": 1,
        "date": 1700000000,
        "chat": {"id": 123, "type": "private"},
        "from": {"id": 123, "is_bot": False, "first_name": "Test"},
        "text": "hello",
    },
}

# No `with` block, so the app's startup (DB, bot) does not run
client = TestClient(main.app)
main.settings = SimpleNamespace(WEBHOOK_SECRET=SECRET)

results = []


def check(name, cond):
    results.append(cond)
    print(("PASS" if cond else "FAIL"), name)


# 1. webhook mode off -> 404
main.app.state.bot_app = None
r = client.post("/webhook", json=UPDATE, headers={HEADER: SECRET})
check("1 bot not running -> 404", r.status_code == 404)

# A real bot object (not started), so we can inspect its queue
bot_app = build_webhook_application()
main.app.state.bot_app = bot_app

# 2. wrong secret
r = client.post("/webhook", json=UPDATE, headers={HEADER: "wrong"})
check("2 wrong secret -> 403", r.status_code == 403)
check("2 nothing queued", bot_app.update_queue.qsize() == 0)

# 3. missing secret
r = client.post("/webhook", json=UPDATE)
check("3 missing secret -> 403", r.status_code == 403)

# 4. correct secret
r = client.post("/webhook", json=UPDATE, headers={HEADER: SECRET})
check("4a correct secret -> 200 ok", r.status_code == 200 and r.json() == {"ok": True})
check("4b one update queued", bot_app.update_queue.qsize() == 1)
item = bot_app.update_queue.get_nowait()
check("4c queued item is an Update with our text",
      isinstance(item, Update) and item.message.text == "hello")

# 5. broken body with correct secret -> still 200, nothing queued
r = client.post("/webhook", content=b"not json", headers={HEADER: SECRET})
check("5a broken body -> 200", r.status_code == 200)
check("5b nothing queued", bot_app.update_queue.qsize() == 0)

print(f"\n{sum(results)}/{len(results)} passed")