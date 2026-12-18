import secrets
from pathlib import Path

from cryptography.fernet import Fernet

root = Path(__file__).resolve().parent.parent
for directory in ("messages", "control"):
    (root / ".runtime" / "broker" / directory).mkdir(parents=True, exist_ok=True)

try:
    with (root / ".env").open("x", encoding="utf-8") as config_file:
        config_file.write(
            "DJANGO_DEBUG=1\n"
            f"DJANGO_SECRET_KEY={secrets.token_urlsafe(48)}\n"
            f"TOKEN_ENCRYPTION_KEY={Fernet.generate_key().decode()}\n"
        )
except FileExistsError:
    print("Local configuration already exists.")
else:
    print("Created local configuration.")
