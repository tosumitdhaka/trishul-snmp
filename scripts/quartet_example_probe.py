"""Tiny in-process probe for verifying the quartet driver, not a throughput benchmark."""

from collections.abc import Callable

from trishul_snmp.wire.ber import encode_length


def prepare() -> dict[str, tuple[str, Callable[[], bytes], Callable[[bytes], bytes]]]:
    def verify(data: bytes) -> bytes:
        if data != b"\x82\x01\x00":
            raise ValueError("wrong definite length")
        return data

    return {"length_256": ("length_256", lambda: encode_length(256), verify)}
