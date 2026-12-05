import os

try:  # trust the OS certificate store (antivirus HTTPS scanning, proxies)
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

import requests
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("OPENROUTER_API_KEY")

response = requests.get(
    "https://openrouter.ai/api/v1/auth/key",
    headers={"Authorization": f"Bearer {api_key}"}
)

if response.status_code == 200:
    data = response.json()["data"]
    label = data.get("label", "Standard Key")
    usage = data.get("usage", 0.0)      # Bisher verbrauchte USD
    limit = data.get("limit", None)     # Gesetztes Ausgabenlimit
    is_free = data.get("is_free_tier", False)

    print(f"Key-Name: {label}")
    print(f"Bisher verbraucht: ${usage:.4f} USD")
    if limit is not None:
        remaining = max(0.0, limit - usage)
        print(f"Tages-/Gesamtlimit: ${limit:.4f} USD")
        print(f"Verbleibendes Budget: ${remaining:.4f} USD")
    else:
        print("Kein hartes Ausgabenlimit auf diesem Key hinterlegt.")
else:
    print(f"Fehler bei der Abfrage ({response.status_code}):", response.text)