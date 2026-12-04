import hashlib
import hmac
import math
import re
import secrets


PASSWORD_ITERATIONS = 600_000
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
SESSION_TIMEOUT_SECONDS = 10 * 60
USERNAME_PATTERN = re.compile(r"^[a-z0-9._-]{3,64}$")


def normalize_username(username):
    normalized = str(username).strip().lower()
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError(
            "Use um usuário de 3 a 64 caracteres: letras, números, ponto, hífen ou sublinhado."
        )
    return normalized


def validate_password(password):
    if not isinstance(password, str) or not (
        PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH
    ):
        raise ValueError(
            "A senha deve ter entre {} e {} caracteres.".format(
                PASSWORD_MIN_LENGTH, PASSWORD_MAX_LENGTH
            )
        )
    return password


def hash_password(password):
    password = validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return "pbkdf2_sha256${}${}${}".format(
        PASSWORD_ITERATIONS, salt.hex(), digest.hex()
    )


def verify_password(password, encoded_hash):
    if not isinstance(password, str) or len(password) > PASSWORD_MAX_LENGTH:
        return False
    try:
        algorithm, iterations, salt_hex, digest_hex = encoded_hash.split("$")
        iterations = int(iterations)
        if algorithm != "pbkdf2_sha256" or not 100_000 <= iterations <= 1_000_000:
            return False
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
        actual_digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations
        )
    except (AttributeError, TypeError, ValueError):
        return False
    return hmac.compare_digest(actual_digest, expected_digest)


def create_session_token(username, expires_at, secret):
    normalized_username = normalize_username(username)
    if (
        isinstance(expires_at, bool)
        or not isinstance(expires_at, int)
        or expires_at <= 0
    ):
        raise ValueError("A validade da sessão é inválida.")
    if not isinstance(secret, bytes) or len(secret) < 32:
        raise ValueError("A chave de sessão deve ter pelo menos 32 bytes.")

    payload = "{}|{}".format(normalized_username, expires_at)
    signature = hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return "{}|{}".format(payload, signature)


def read_session_token(token, current_time, secret):
    if not isinstance(token, str) or not isinstance(secret, bytes) or len(secret) < 32:
        return None
    if (
        isinstance(current_time, bool)
        or not isinstance(current_time, (int, float))
        or not math.isfinite(current_time)
    ):
        return None

    try:
        username, expires_at_text, signature = token.split("|")
        username = normalize_username(username)
        expires_at = int(expires_at_text)
    except (TypeError, ValueError):
        return None
    if expires_at <= current_time:
        return None

    payload = "{}|{}".format(username, expires_at_text)
    expected_signature = hmac.new(
        secret, payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected_signature):
        return None
    return {"username": username, "expires_at": expires_at}
