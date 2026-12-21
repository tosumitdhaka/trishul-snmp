"""SNMPv3 USM cryptographic primitives, protocol specs, and ciphers."""

from __future__ import annotations

import hashlib
import hmac
import importlib
import os
import struct
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, NoReturn, cast

from trishul_snmp.errors import AuthenticationError, ProtocolError
from trishul_snmp.wire.ber import decode_length, decode_tlv, encode_tlv

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.ciphers.modes import ModeWithInitializationVector

_MAX_ENGINE_TIME = (1 << 31) - 1
_HMAC_SINGLE_SHOT_LIMIT = 4096
_CRYPTO_CHECKED = False
_CACHED_3DES_ALGORITHM: Any = None
_CACHED_CFB_MODE: Callable[[bytes], ModeWithInitializationVector] | None = None
_CACHED_CIPHER_CLS: Any = None
_CACHED_ALGORITHMS: Any = None
_CACHED_MODES: Any = None
_CACHED_PKCS7: Any = None


def _require_cryptography() -> None:
    global _CRYPTO_CHECKED
    if _CRYPTO_CHECKED and sys.modules.get("cryptography") is not None:
        return
    try:
        import cryptography  # noqa: F401
    except ImportError:
        raise ImportError(
            "SNMPv3 auth/priv requires the cryptography package: pip install trishul-snmp[v3]"
        ) from None
    _CRYPTO_CHECKED = True


def _import_3des_algorithm() -> Any:
    """Return the 3DES algorithm class for the installed cryptography (lazy).

    TripleDES moved to ``hazmat.decrepit`` in cryptography 48.0.0; earlier
    releases exposed it (or the legacy DES3 name) in ``hazmat.primitives``.
    ``getattr`` rather than a ``__dict__`` membership test is required:
    releases >= 41 resolve these deprecated names through a module-level
    ``__getattr__``, so they may not appear in the module namespace.
    The fallbacks only apply to non-installed versions, so they are excluded
    from coverage.
    """
    global _CACHED_3DES_ALGORITHM
    if _CACHED_3DES_ALGORITHM is not None:
        return _CACHED_3DES_ALGORITHM
    try:
        module = importlib.import_module("cryptography.hazmat.decrepit.ciphers.algorithms")
    except ImportError:  # pragma: no cover - only on cryptography < 48
        module = importlib.import_module("cryptography.hazmat.primitives.ciphers.algorithms")
    algorithm = getattr(module, "TripleDES", None)
    if algorithm is None:
        algorithm = getattr(module, "DES3")  # noqa: B009 - lazily resolved via module __getattr__  # pragma: no cover - only on cryptography < 42
    _CACHED_3DES_ALGORITHM = algorithm
    return algorithm


class AuthProtocol(Enum):
    """Supported USM authentication protocols.

    HMAC-MD5-96 and HMAC-SHA-1-96 (RFC 3414) plus the RFC 7860 HMAC-SHA-2
    variants (SHA-224/256/384/512). The truncated MAC length is per protocol:
    12 octets for MD5/SHA-1, 16/24/32/48 for the SHA-2 family (RFC 7860 §3.1).
    """

    NONE = "none"
    MD5 = "md5"
    SHA1 = "sha1"
    SHA224 = "sha224"
    SHA256 = "sha256"
    SHA384 = "sha384"
    SHA512 = "sha512"


class PrivProtocol(Enum):
    """Supported USM privacy protocols.

    AES-192/AES-256 follow net-snmp's default derivation from
    draft-blumenthal-aes-usm-04 §3.1.2: the engine-independent Ku stays at
    the auth digest length, plain RFC 3414 localization runs over it, and
    the localized key is truncated — or, only if shorter than the cipher
    key, extended — to the cipher key length.  3DES-EDE uses the chained
    password-to-key algorithm from draft-reeder-snmpv3-usm-3desede-00 when
    the auth digest is shorter than 32 octets, and plain RFC 3414
    localization otherwise.
    """

    NONE = "none"
    DES = "des"
    AES128 = "aes128"
    AES192 = "aes192"
    AES256 = "aes256"
    THREEDES_EDE = "3des-ede"


@dataclass(frozen=True, slots=True)
class _AuthSpec:
    """Unified RFC 3414 / RFC 7860 authentication protocol specification."""

    digest_name: str
    digest_size: int
    tag_len: int
    zero_pad: bytes
    hash_fn: Callable[[bytes], hashlib._Hash]


def _md5_hash(data: bytes) -> hashlib._Hash:
    return hashlib.md5(data)  # noqa: S324


def _sha1_hash(data: bytes) -> hashlib._Hash:
    return hashlib.sha1(data)  # noqa: S324


_AUTH_SPECS: dict[AuthProtocol, _AuthSpec] = {
    AuthProtocol.MD5: _AuthSpec("md5", 16, 12, b"\x00" * 12, _md5_hash),
    AuthProtocol.SHA1: _AuthSpec("sha1", 20, 12, b"\x00" * 12, _sha1_hash),
    AuthProtocol.SHA224: _AuthSpec("sha224", 28, 16, b"\x00" * 16, hashlib.sha224),
    AuthProtocol.SHA256: _AuthSpec("sha256", 32, 24, b"\x00" * 24, hashlib.sha256),
    AuthProtocol.SHA384: _AuthSpec("sha384", 48, 32, b"\x00" * 32, hashlib.sha384),
    AuthProtocol.SHA512: _AuthSpec("sha512", 64, 48, b"\x00" * 48, hashlib.sha512),
}

# Required length of an already-localized auth key per protocol (RFC 3414 / 7860).
_AUTH_LOCALIZED_KEY_LENGTHS: dict[AuthProtocol, int] = {
    proto: spec.digest_size for proto, spec in _AUTH_SPECS.items()
}

# Truncated HMAC tag length per protocol (RFC 3414 §3.3.2 / RFC 7860 §3.1).
_AUTH_TAG_LENGTHS: dict[AuthProtocol, int] = {
    proto: spec.tag_len for proto, spec in _AUTH_SPECS.items()
}

_PRIV_KEY_LENGTHS: dict[PrivProtocol, int] = {
    PrivProtocol.DES: 16,
    PrivProtocol.AES128: 16,
    PrivProtocol.AES192: 24,
    PrivProtocol.AES256: 32,
    PrivProtocol.THREEDES_EDE: 32,
}


def get_auth_spec(proto: AuthProtocol) -> _AuthSpec:
    """Return the unified :class:`_AuthSpec` for *proto*."""
    try:
        return _AUTH_SPECS[proto]
    except KeyError:
        raise ProtocolError(f"Unsupported auth protocol: {proto}") from None


def get_priv_key_length(proto: PrivProtocol) -> int:
    """Return the required localized privacy key length for *proto*."""
    try:
        return _PRIV_KEY_LENGTHS[proto]
    except KeyError:
        raise ProtocolError(f"Unsupported priv protocol: {proto}") from None


def compute_auth_tag(proto: AuthProtocol, key: bytes, msg: bytes | bytearray) -> bytes:
    """Compute the per-protocol truncated HMAC over *msg* using *key*."""
    spec = _AUTH_SPECS.get(proto)
    if spec is None:
        raise ProtocolError(f"Unsupported auth protocol: {proto}")
    mac = hmac.digest(key, msg, spec.digest_name)
    return mac[: spec.tag_len]


def verify_auth_tag(
    proto: AuthProtocol,
    key: bytes,
    raw: bytes,
    auth_params_offset: int,
    received_tag: bytes,
) -> None:
    """Verify the per-protocol auth tag; raise :class:`AuthenticationError` on mismatch."""
    spec = _AUTH_SPECS.get(proto)
    if spec is None:
        raise ProtocolError(f"Unsupported auth protocol: {proto}")
    tag_len = spec.tag_len
    if len(received_tag) != tag_len:
        raise AuthenticationError(
            f"USM authentication tag length mismatch: expected {tag_len}, got {len(received_tag)}"
        )
    if len(raw) <= _HMAC_SINGLE_SHOT_LIMIT:
        zeroed = raw[:auth_params_offset] + spec.zero_pad + raw[auth_params_offset + tag_len :]
        expected = hmac.digest(key, zeroed, spec.digest_name)[:tag_len]
    else:
        mv = memoryview(raw)
        mac = hmac.new(key, None, spec.digest_name)
        mac.update(mv[:auth_params_offset])
        mac.update(spec.zero_pad)
        mac.update(mv[auth_params_offset + tag_len :])
        expected = mac.digest()[:tag_len]
    if not hmac.compare_digest(expected, received_tag):
        raise AuthenticationError("USM authentication verification failed")


def _load_cfb_mode() -> Callable[[bytes], ModeWithInitializationVector]:
    """Load AES CFB mode from decrepit on cryptography>=46 or primitives on older versions."""
    global _CACHED_CFB_MODE
    if _CACHED_CFB_MODE is not None:
        return _CACHED_CFB_MODE
    try:
        from cryptography.hazmat.decrepit.ciphers.modes import CFB
    except ImportError:  # pragma: no cover
        from cryptography.hazmat.primitives.ciphers.modes import CFB
    _CACHED_CFB_MODE = CFB
    return CFB


def _load_ciphers() -> tuple[Any, Any, Any]:
    """Lazily import and cache ``(Cipher, algorithms, modes)`` from cryptography."""
    global _CACHED_CIPHER_CLS, _CACHED_ALGORITHMS, _CACHED_MODES
    if _CACHED_CIPHER_CLS is None:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        _CACHED_CIPHER_CLS = Cipher
        _CACHED_ALGORITHMS = algorithms
        _CACHED_MODES = modes
    return _CACHED_CIPHER_CLS, _CACHED_ALGORITHMS, _CACHED_MODES


def _load_pkcs7() -> Any:
    """Lazily import and cache ``PKCS7`` from cryptography."""
    global _CACHED_PKCS7
    if _CACHED_PKCS7 is None:
        from cryptography.hazmat.primitives.padding import PKCS7

        _CACHED_PKCS7 = PKCS7
    return _CACHED_PKCS7


def encrypt_aes_cfb(
    aes_key: bytes,
    key_length: int,
    plaintext: bytes,
    engine_boots: int,
    engine_time: int,
) -> tuple[bytes, bytes]:
    """Encrypt a ScopedPDU with AES-CFB using a *key_length*-byte key.

    AES-128/192/256 share the exact wire format (RFC 3826 §3): the
    privacyParameters are an 8-octet random salt, and the 16-octet IV is
    ``engineBoots || engineTime || salt``.
    """
    cipher_cls, algorithms, _ = _load_ciphers()

    if not (0 <= engine_boots <= _MAX_ENGINE_TIME and 0 <= engine_time <= _MAX_ENGINE_TIME):
        raise ProtocolError("AES-CFB engine_boots/engine_time out of 0..2147483647 range")
    if len(aes_key) != key_length:
        raise ProtocolError(
            f"AES-{key_length * 8} privacy key must be {key_length} octets, got {len(aes_key)}"
        )
    local_iv = os.urandom(8)
    iv = struct.pack(">I", engine_boots) + struct.pack(">I", engine_time) + local_iv
    cipher = cipher_cls(algorithms.AES(aes_key), _load_cfb_mode()(iv))
    enc = cipher.encryptor()
    ciphertext = enc.update(plaintext) + enc.finalize()
    return local_iv, encode_tlv(0x04, ciphertext)


def decrypt_aes_cfb(
    aes_key: bytes,
    key_length: int,
    msg_data: bytes,
    priv_params: bytes,
    msg_engine_boots: int,
    msg_engine_time: int,
) -> bytes:
    """Decrypt an AES-CFB encryptedPDU back into ScopedPDU bytes."""
    cipher_cls, algorithms, _ = _load_ciphers()

    tag, ciphertext, _ = decode_tlv(msg_data, 0)
    if tag != 0x04:
        raise ProtocolError(f"Expected encryptedPDU OCTET STRING, found 0x{tag:02x}")
    if len(priv_params) != 8:
        raise ProtocolError(
            f"AES-{key_length * 8} privacyParameters must be exactly 8 octets, "
            f"got {len(priv_params)}"
        )
    if not (0 <= msg_engine_boots <= _MAX_ENGINE_TIME and 0 <= msg_engine_time <= _MAX_ENGINE_TIME):
        raise ProtocolError("AES-CFB engine_boots/engine_time out of 0..2147483647 range")

    local_iv = priv_params[:8]
    # IV uses boots/time from the inbound message header, not the cached local state.
    iv = struct.pack(">I", msg_engine_boots) + struct.pack(">I", msg_engine_time) + local_iv
    cipher = cipher_cls(algorithms.AES(aes_key), _load_cfb_mode()(iv))
    dec = cipher.decryptor()
    return cast(bytes, dec.update(ciphertext) + dec.finalize())


def encrypt_3des_ede(key_material: bytes, plaintext: bytes, salt: bytes) -> tuple[bytes, bytes]:
    """Encrypt a ScopedPDU with 3DES-EDE-CBC (draft-reeder usm3DESEDEPrivProtocol)."""
    cipher_cls, _, modes = _load_ciphers()
    pkcs7 = _load_pkcs7()

    des3 = _import_3des_algorithm()
    des_key = key_material[:24]
    pre_iv = key_material[24:32]
    iv = bytes(a ^ b for a, b in zip(pre_iv, salt, strict=True))
    padder = pkcs7(64).padder()
    padded = padder.update(plaintext) + padder.finalize()
    cipher = cipher_cls(des3(des_key), modes.CBC(iv))
    enc = cipher.encryptor()
    ciphertext = enc.update(padded) + enc.finalize()
    return salt, encode_tlv(0x04, ciphertext)


def decrypt_3des_ede(key_material: bytes, msg_data: bytes, priv_params: bytes) -> bytes:
    """Decrypt a 3DES-EDE-CBC encryptedPDU back into ScopedPDU bytes."""
    cipher_cls, _, modes = _load_ciphers()

    des3 = _import_3des_algorithm()
    tag, ciphertext, _ = decode_tlv(msg_data, 0)
    if tag != 0x04:
        raise ProtocolError(f"Expected encryptedPDU OCTET STRING, found 0x{tag:02x}")
    if len(priv_params) != 8:
        raise ProtocolError(
            f"3DES-EDE privacyParameters must be exactly 8 octets, got {len(priv_params)}"
        )
    if not ciphertext or len(ciphertext) % 8 != 0:
        raise ProtocolError(
            f"3DES-EDE ciphertext length must be a positive multiple of 8, got {len(ciphertext)}"
        )
    des_key = key_material[:24]
    pre_iv = key_material[24:32]
    iv = bytes(a ^ b for a, b in zip(pre_iv, priv_params, strict=True))
    cipher = cipher_cls(des3(des_key), modes.CBC(iv))
    dec = cipher.decryptor()
    padded: bytes = dec.update(ciphertext) + dec.finalize()
    # draft-reeder-snmpv3-usm-3desede-00 §5.1.3: "When decrypting, the
    # padding is ignored."  Truncate to the BER ScopedPDU's declared extent.
    extent = _ber_extent(padded)
    if extent is not None and extent <= len(padded):
        return padded[:extent]
    return padded


def raise_des_unsupported() -> NoReturn:
    """Raise a clear error explaining why single-DES privacy is unavailable."""
    raise ProtocolError(
        "DES-CBC privacy requires a single-DES primitive, which the installed "
        "cryptography package no longer exposes (DES/DES3 removed in cryptography 42); "
        "use AES-128-CFB or AES-192/256 instead"
    )


def _ber_extent(data: bytes) -> int | None:
    """Return the BER extent of *data*: tag + length header + declared content.

    Parses only the leading TLV header (definite-length form, as produced by
    this codebase's encoder). Returns ``None`` when *data* does not begin
    with a well-formed header, so callers can leave the bytes for downstream
    rejection.
    """
    if not data:
        return None
    try:
        length, content_offset = decode_length(data, 1)
    except ProtocolError:
        return None
    return content_offset + length
