import secrets

from cryptography.fernet import Fernet
from django.conf import settings


def generate_encrypted_token():
    token = secrets.token_urlsafe(32)
    return Fernet(settings.TOKEN_ENCRYPTION_KEY).encrypt(token.encode()).decode()


def decrypt_token(encrypted_token):
    return Fernet(settings.TOKEN_ENCRYPTION_KEY).decrypt(encrypted_token.encode()).decode()
