
"""Independent integrity verification for PRAMAN audit entries.

Verification checks sequence ordering, previous-hash linkage,
event structure, and SHA-256 fingerprints.

It does not authenticate event authorship or protect against
complete journal replacement without an external checkpoint.
"""

from framework.audit.serialization import (
    ZERO_HASH,
    calculate_event_hash,
)


MAX_VERIFIABLE_EVENTS = 1_000_000


def verify_audit_entries(
    entries: tuple,
    max_events: int = MAX_VERIFIABLE_EVENTS,
) -> bool:
    """Verify an immutable snapshot of audit journal entries.

    Invalid structures and corrupted entries return False.
    Invalid verifier arguments raise TypeError or ValueError.
    """
    if type(entries) is not tuple:
        raise TypeError("entries must be an exact tuple.")

    if type(max_events) is not int:
        raise TypeError("max_events must be an integer.")

    if not 1 <= max_events <= MAX_VERIFIABLE_EVENTS:
        raise ValueError("max_events is outside the permitted range.")

    if len(entries) > max_events:
        return False

    # Local import avoids a module-level circular dependency.
    from framework.audit.journal import AuditEntry
    from framework.audit.models import AuditEvent

    previous_hash = ZERO_HASH

    for expected_sequence, entry in enumerate(entries, start=1):
        if type(entry) is not AuditEntry:
            return False

        if type(entry.sequence) is not int:
            return False

        if entry.sequence != expected_sequence:
            return False

        if type(entry.event) is not AuditEvent:
            return False

        # Reject malformed values before performing comparisons.
        if type(entry.previous_hash) is not str:
            return False

        if entry.previous_hash != previous_hash:
            return False

        try:
            expected_hash = calculate_event_hash(
                expected_sequence,
                previous_hash,
                entry.event,
            )
        except Exception:
            # Corrupt or malformed event data must fail verification.
            return False

        if type(entry.event_hash) is not str:
            return False

        if entry.event_hash != expected_hash:
            return False

        previous_hash = entry.event_hash

    return True
