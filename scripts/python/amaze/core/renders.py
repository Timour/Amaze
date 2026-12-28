"""Which tiles' pictures render now and which wait: who renders tells it, the grids show it."""

from PySide6 import QtCore

RENDERING = "rendering"    # the states of a tile whose picture was asked for; "" is any other tile
WAITING = "waiting"
HUSK = "husk"    # who renders: the queue of `render/husk_job.py`,
IN_HOUDINI = "in houdini"    # or a pass on Houdini's main thread


class Renders(QtCore.QObject):
    """The tiles still to be rendered, by who renders them; a tile's key is its model's `render_key`."""

    changed = QtCore.Signal(object)    # the set of keys whose state changed

    def __init__(self) -> None:
        super().__init__()
        self._told = {}    # who renders -> {key: state}

    def tell(self, by: str, keys) -> None:
        """`by` renders the first of `keys` now, the rest after it; None: a render no tile shows."""
        before, now = self._told.get(by, {}), {}
        for place, key in enumerate(keys):
            if key is not None:
                now.setdefault(key, WAITING if place else RENDERING)
        self._told[by] = now
        changed = {key for key in before.keys() | now.keys() if before.get(key) != now.get(key)}
        if changed:
            self.changed.emit(changed)

    def state(self, key: str) -> str:
        """RENDERING, WAITING, or "" for a tile no render is asked for."""
        found = [told[key] for told in self._told.values() if key in told]
        return RENDERING if RENDERING in found else found[0] if found else ""

    def going(self) -> bool:
        """Whether any tile's picture renders or waits."""
        return any(self._told.values())


tiles = Renders()
