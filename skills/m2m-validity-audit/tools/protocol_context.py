"""Carry documented changes in measurement conditions into a transfer report."""


def protocol_context(packet):
    """Return one source-attributed line per known change, in input order.

    A packet that predates the change list has no documented differences here.
    The caller should keep that status distinct from verified identical protocols.
    """
    changes = packet.get("protocol_changes", [])
    if not isinstance(changes, list):
        raise ValueError("protocol_changes must be a list")
    descriptions = []
    seen = set()
    for index, change in enumerate(changes):
        if not isinstance(change, dict):
            raise ValueError(f"protocol_changes[{index}] must be an object")
        fields = {}
        for key in ("dimension", "before", "after", "source"):
            value = change.get(key)
            if not isinstance(value, str) or not value.strip() or not value.strip().isprintable():
                raise ValueError(f"protocol_changes[{index}].{key} must be nonempty single-line text")
            fields[key] = value.strip()
        dimension = fields["dimension"].casefold()
        if dimension in seen:
            raise ValueError(f"duplicate protocol change dimension: {fields['dimension']}")
        if fields["before"] == fields["after"]:
            raise ValueError(f"identical before and after for {fields['dimension']}")
        seen.add(dimension)
        descriptions.append(
            f"{fields['dimension']}: {fields['before']} → {fields['after']} "
            f"(source: {fields['source']})"
        )
    return descriptions
