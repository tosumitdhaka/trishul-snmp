"""SNMPv3 USM key derivation (RFC 3414, Blumenthal AES-192/256, Reeder 3DES-EDE) and LRU cache."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable

from trishul_snmp.errors import ProtocolError
from trishul_snmp.security.usm_crypto import (
    AuthProtocol,
    PrivProtocol,
    get_auth_spec,
    get_priv_key_length,
)

# Bounded-LRU capacity for localized-key derivations, mirroring the listener-side
# replay guard's salt cache.
_KEY_CACHE_CAPACITY = 64


class _LocalizedKeyCache:
    """Bounded LRU of localized-key derivations keyed by (engine_id, password).

    A listener-side :class:`UsmModel` codec is reused across datagrams so the
    RFC 3414 key derivations run once per authoritative engine; a flood of
    packets from many distinct engines must not grow the cache without bound,
    so the least-recently-used entries are evicted at *capacity* (mirroring
    the bounded salt cache in ``trishul_snmp.notify.v3``).
    """

    __slots__ = ("_capacity", "_entries")

    def __init__(self, capacity: int = _KEY_CACHE_CAPACITY) -> None:
        self._entries: OrderedDict[tuple[object, ...], bytes] = OrderedDict()
        self._capacity = capacity

    def get(self, key: tuple[object, ...]) -> bytes | None:
        value = self._entries.get(key)
        if value is not None:
            self._entries.move_to_end(key)
        return value

    def set(self, key: tuple[object, ...], value: bytes) -> None:
        self._entries[key] = value
        self._entries.move_to_end(key)
        if len(self._entries) > self._capacity:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)


def _password_to_ku(password: bytes, auth_protocol: AuthProtocol) -> bytes:
    """RFC 3414 §2.6 step 1: hash *password* repeated to 1 MiB."""
    if not password:
        raise ProtocolError("USM password cannot be empty")
    spec = get_auth_spec(auth_protocol)
    plen = len(password)
    target = 1048576
    chunk_size = 65536
    repeats = max(1, (chunk_size + plen - 1) // plen)
    chunk = password * repeats
    clen = len(chunk)
    hasher = spec.hash_fn(b"")
    remaining = target
    while remaining >= clen:
        hasher.update(chunk)
        remaining -= clen
    if remaining:
        hasher.update(chunk[:remaining])
    return hasher.digest()


def _localize_key(ku: bytes, engine_id: bytes, auth_protocol: AuthProtocol) -> bytes:
    """RFC 3414 §2.6 step 2: localize engine-independent key *ku* for *engine_id*."""
    spec = get_auth_spec(auth_protocol)
    return spec.hash_fn(ku + engine_id + ku).digest()


def extend_localized_key(key: bytes, length: int, auth_protocol: AuthProtocol) -> bytes:
    """Extend a LOCALIZED key to *length* octets (draft-blumenthal-aes-usm-04 §3.1.2.2).

    A key already at or above the target length is truncated; a shorter
    key is extended by repeatedly appending ``H(accumulated buffer)`` —
    the hash input is the whole buffer built so far (e.g. ``Kul ||
    H(Kul) || H(Kul || H(Kul))``) — then truncated to exactly *length*.
    The engine-independent Ku is never extended.
    """
    if len(key) >= length:
        return key[:length]
    extended = bytearray(key)
    hash_fn = get_auth_spec(auth_protocol).hash_fn
    while len(extended) < length:
        extended.extend(hash_fn(bytes(extended)).digest())
    return bytes(extended[:length])


def derive_priv_key_blumenthal(
    kul: bytes,
    priv_protocol: PrivProtocol,
    auth_protocol: AuthProtocol,
) -> bytes:
    """Derive AES-192/AES-256 key from localized key *kul* (draft-blumenthal-aes-usm-04 §3.1.2)."""
    return extend_localized_key(kul, get_priv_key_length(priv_protocol), auth_protocol)


def derive_priv_key_3des(
    kul: bytes,
    engine_id: bytes,
    auth_protocol: AuthProtocol,
    *,
    password_to_ku: Callable[[bytes], bytes] | None = None,
) -> bytes:
    """Derive 3DES-EDE 32-octet key material (draft-reeder-snmpv3-usm-3desede-00 §2.1)."""
    target_len = get_priv_key_length(PrivProtocol.THREEDES_EDE)
    if len(kul) >= target_len:
        return kul[:target_len]
    ku_prime = (
        password_to_ku(kul) if password_to_ku is not None else _password_to_ku(kul, auth_protocol)
    )
    kul_prime = _localize_key(ku_prime, engine_id, auth_protocol)
    return (kul + kul_prime)[:target_len]


def _localize_key_rfc3414(password: bytes, engine_id: bytes, auth_protocol: AuthProtocol) -> bytes:
    """Module-level RFC 3414 key localisation for use in tests with known vectors."""
    if auth_protocol is AuthProtocol.NONE:
        raise ProtocolError("Cannot localize key without an auth protocol")
    ku = _password_to_ku(password, auth_protocol)
    return _localize_key(ku, engine_id, auth_protocol)
