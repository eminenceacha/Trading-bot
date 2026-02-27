from cryptography.fernet import Fernet
import os

# Persistent key storage for encryption
KEY_FILE = "secret.key"

def get_or_create_key():
    # 1. Check for Environment Variable (Best for Production/Render)
    env_key = os.environ.get("ENCRYPTION_KEY")
    if env_key:
        return env_key.encode()
        
    # 2. Check for local file (Good for Local Dev)
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, "rb") as f:
            return f.read()
            
    # 3. Generate new one
    key = Fernet.generate_key()
    with open(KEY_FILE, "wb") as f:
        f.write(key)
    return key

ENCRYPTION_KEY = get_or_create_key()
cipher_suite = Fernet(ENCRYPTION_KEY)

def encrypt_key(plain_text: str) -> str:
    if not plain_text:
        return ""
    return cipher_suite.encrypt(plain_text.encode()).decode()

def decrypt_key(encrypted_text: str) -> str:
    if not encrypted_text:
        return ""
    return cipher_suite.decrypt(encrypted_text.encode()).decode()
