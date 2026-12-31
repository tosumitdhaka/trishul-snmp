"""Walk helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable

from trishul_snmp.errors import TsnmpError
from trishul_snmp.types import OID, EndOfMibViewValue, ErrorStatus, Response, VarBind


class WalkError(TsnmpError):
    """Raised when a walk aborts because the agent reported a PDU error.

    A GETBULK or GETNEXT response carrying a nonzero error-status (for
    example tooBig or genErr) terminates the walk as a failure instead of
    silently yielding an empty or partial result. The exception carries the
    agent's error-status and error-index so callers can diagnose the failure.
    Python callers receive it from :meth:`SnmpManager.walk`,
    :meth:`SnmpManager.bulkwalk`, :meth:`SnmpManager.iter_walk`, and
    :meth:`SnmpManager.iter_bulkwalk`, and the CLI surfaces it as a nonzero
    exit code instead of printing a successful partial walk.

    SNMPv1 is a deliberate exception: a GETNEXT past the end of the MIB view
    answers ``noSuchName`` (RFC 1157), which is that protocol's normal walk
    termination signal and is treated as a clean end of the walk, not an
    error.
    """

    def __init__(self, message: str, *, error_status: ErrorStatus, error_index: int) -> None:
        self.error_status = error_status
        self.error_index = error_index
        super().__init__(message)


def is_within_subtree(root: OID, oid: OID) -> bool:
    """Return True when *oid* is within *root*."""
    return len(oid) >= len(root) and oid[: len(root)] == root


async def iter_walk_subtree(
    request_fn: Callable[..., Awaitable[Response]],
    root: OID,
    *,
    bulk: bool,
    max_repetitions: int,
    v1: bool = False,
) -> AsyncIterator[VarBind]:
    """Stream varbinds in a subtree using *request_fn* returning Response objects.

    *v1* marks an SNMPv1 GETNEXT walk: the agent answers a GETNEXT past the
    end of the MIB view with a noSuchName error, which is the protocol's
    normal termination signal and is treated as a clean walk end rather than
    a failure. Any other nonzero error-status raises :class:`WalkError`.
    """
    # Extensions of a nonempty tuple lie strictly below its next sibling.
    # This is a comparison key only (never sent), even at the maximum arc.
    # Only ordinary integer tuples have this ordering guarantee. Numeric
    # target normalization accepts int subclasses, which may customize
    # arithmetic or comparisons. Retain the original prefix checks for
    # these roots, and for the unbounded empty root.
    upper = (
        (*root[:-1], root[-1] + 1)
        if root and type(root) is tuple and all(type(arc) is int for arc in root)
        else None
    )
    current = root

    while True:
        if bulk:
            response: Response = await request_fn(current, max_repetitions=max_repetitions)
        else:
            response = await request_fn(current)

        if response.error_status is not ErrorStatus.NO_ERROR:
            if v1 and response.error_status is ErrorStatus.NO_SUCH_NAME:
                break
            raise WalkError(
                f"walk aborted: agent reported {response.error_status.label} "
                f"(error-index {response.error_index})",
                error_status=response.error_status,
                error_index=response.error_index,
            )

        if not response.varbinds:
            break

        progressed = False
        for varbind in response.varbinds:
            oid = varbind.oid
            if isinstance(varbind.value, EndOfMibViewValue):
                return
            if upper is not None:
                if oid >= upper:
                    return
                if oid <= current:
                    if oid == current:
                        # Echo of the request or a re-sent row.
                        continue
                    # Backtrack, including a row below the root.
                    return
            else:
                if not is_within_subtree(root, oid) or oid < current:
                    return
                if oid == current:
                    continue
            yield varbind
            current = oid
            progressed = True
        if not progressed:
            break


async def walk_subtree(
    request_fn: Callable[..., Awaitable[Response]],
    root: OID,
    *,
    bulk: bool,
    max_repetitions: int,
    v1: bool = False,
) -> tuple[VarBind, ...]:
    """Walk a subtree using *request_fn* and collect all matching varbinds."""
    return tuple(
        [
            varbind
            async for varbind in iter_walk_subtree(
                request_fn,
                root,
                bulk=bulk,
                max_repetitions=max_repetitions,
                v1=v1,
            )
        ]
    )
