"""Cifrado reversible para secretos que deben guardarse en base de datos.

No sustituye a un vault: protege contra lectura casual de la BD o backups,
pero quien obtenga `SECRET_KEY`/`EMAIL_ENCRYPTION_KEY` y el token cifrado
podría descifrarlo. Los secretos se descifran solo en memoria al enviar correo.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

_SALT = b'skpy-autogest-email-smtp-password-v1'


def _clave_fernet():
    # Permite clave Fernet explícita; por defecto deriva una clave estable.
    explicita = getattr(settings, 'EMAIL_ENCRYPTION_KEY', '') or ''
    if explicita:
        material = explicita.encode('utf-8')
    else:
        secreta = (getattr(settings, 'SECRET_KEY', '') or '').encode('utf-8')
        material = hashlib.sha256(secreta + _SALT).digest()
        return Fernet(base64.urlsafe_b64encode(material))

    # Si la clave explícita no es Fernet válida, derivamos con SHA-256.
    try:
        return Fernet(explicita)
    except (ValueError, TypeError):
        derivada = hashlib.sha256(material + _SALT).digest()
        return Fernet(base64.urlsafe_b64encode(derivada))


def encrypt_text(plain_text):
    """Cifra texto y devuelve un token ASCII. Texto vacío -> ''."""
    if plain_text is None:
        return ''
    plain_text = str(plain_text)
    if plain_text == '':
        return ''
    return _clave_fernet().encrypt(plain_text.encode('utf-8')).decode('ascii')


def decrypt_text(token):
    """Descifra un token. Token vacío/inválido -> ''."""
    if not token:
        return ''
    if isinstance(token, bytes):
        token_bytes = token
    else:
        token_bytes = str(token).encode('utf-8')
    try:
        return _clave_fernet().decrypt(token_bytes).decode('utf-8')
    except (InvalidToken, ValueError, TypeError):
        return ''
