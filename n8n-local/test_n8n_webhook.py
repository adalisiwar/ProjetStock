import os
from pathlib import Path

import requests

def load_env_file(path):
  """Load simple KEY=VALUE entries without requiring an extra dependency."""
  if not path.exists():
    return
  for line in path.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
      continue
    key, value = line.split("=", 1)
    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file(Path(__file__).with_name(".env"))

WEBHOOK_URL = os.getenv(
  "N8N_TEST_WEBHOOK_URL",
  "http://localhost:5678/webhook-test/whatsapp-alert",
)
WEBHOOK_SECRET = os.getenv("N8N_WEBHOOK_SECRET", "")
if not WEBHOOK_SECRET:
  raise RuntimeError("N8N_WEBHOOK_SECRET is missing from n8n-local/.env")

headers = {
    "x-n8n-webhook-secret": WEBHOOK_SECRET,
}
payload = {
  "event": "shelf_alert_summary",
  "store_name": "visshopAI",
  "manager_phone": os.getenv("WHATSAPP_MANAGER_PHONE", "216XXXXXXXX"),
  "alert_count": 2,
  "shelves": [
    {
      "shelf_id": "3",
      "severity": "alert",
      "empty_pct": 68.4,
      "total_products": 1
    }
  ],
  "image_url": "https://example.com/media/processed/shelf_demo_clean.jpg",
  "caption": "visshopAI: Shelf Refill Alert Detected\n..."
}

image_path = os.getenv("N8N_TEST_IMAGE")
if image_path:
    with open(image_path, "rb") as image_file:
        response = requests.post(
            WEBHOOK_URL,
            headers=headers,
            data={
                key: __import__("json").dumps(value) if isinstance(value, (dict, list)) else str(value)
                for key, value in payload.items()
            },
            files={"image": (Path(image_path).name, image_file, "image/jpeg")},
        )
else:
    response = requests.post(
        WEBHOOK_URL,
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
    )

print("Status code:", response.status_code)
print("Response:", response.text)