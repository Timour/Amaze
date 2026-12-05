"""Signal connections moved from one Qt object to the next as a view's rows change."""


def move(pairs, old, new) -> None:
    """Each (signal name, slot) off `old`, then onto `new`; a signal a side lacks is skipped."""
    for name, slot in pairs:
        try:
            getattr(old, name).disconnect(slot)
        except (AttributeError, RuntimeError, TypeError):    # None, deleted with its library, or no signal
            pass
        signal = getattr(new, name, None)
        if signal is not None:
            signal.connect(slot)
