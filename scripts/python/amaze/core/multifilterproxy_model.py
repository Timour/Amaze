"""The asset sections' proxy: several role filters at once, built on grid_proxy.GridProxyModel."""

from PySide6 import QtCore

from amaze.core import grid_proxy, library


def folded(value):
    """A filter value lowercased once: a string, or each kind of a tuple; other values as they are."""
    if isinstance(value, str):
        return value.lower()
    if isinstance(value, tuple):
        return tuple(str(kind).lower() for kind in value)
    return value


def kind_matches(wanted, kind) -> bool:
    """Whether a row's kind passes a folded kind filter: one kind, or any kind of a tuple."""
    kind = str(kind or "").lower()
    if isinstance(wanted, tuple):
        return any(one in kind for one in wanted)
    return wanted in kind


def split_search(text) -> tuple:
    """(needle, tags_only) from the filter box; a leading colon means tags only."""
    needle = (text or "").strip().lower()
    if needle.startswith(":"):
        return needle[1:].strip(), True
    return needle, False


class MultiFilterProxyModel(grid_proxy.GridProxyModel):
    """The FILTERS - which roles this proxy matches on, and how. ▸r/filter-role-numbers"""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._filters = {}
        self._folded = {}  # role -> a string filter lowercased once when it is set

    def watched_roles(self):
        """What this proxy reads: the roles it filters on now, and the name."""
        return set(self._filters) | {QtCore.Qt.ItemDataRole.DisplayRole}

    def setFilter(self, filter_role, filter_value):
        """Filter on one role; an empty string clears it. ▸r/filter-role-numbers"""
        if filter_value == "":    # exact match, not falsy: False is a real FavoriteRole value
            self.removeFilter(filter_role)
            return
        if filter_role in self._filters \
                and self._filters[filter_role] == filter_value:
            return    # the same value is already set: no re-filter
        self._filters[filter_role] = filter_value
        self._folded[filter_role] = folded(filter_value)
        self.refilter()

    def filter_value(self, filter_role):
        """What this proxy filters `filter_role` on, or None when it does not."""
        return self._filters.get(filter_role)

    def removeFilter(self, filter_role):
        if not self._filters:
            return
        if filter_role in self._filters.keys():
            del self._filters[filter_role]
            self._folded.pop(filter_role, None)
            self.refilter()    # at once, or rows stay hidden by the removed filter

    def _name_matches(self, needle: str, index) -> bool:
        """Whether the row's name contains `needle`, already lowercase; a section may override it."""
        name = index.data(QtCore.Qt.ItemDataRole.DisplayRole) or ""
        return needle in name.lower()

    def filterAcceptsRow(
        self,
        source_row: int,
        source_parent: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
    ) -> bool:
        filters = self._filters
        if not filters:
            return True
        folded = self._folded
        index = self.sourceModel().index(source_row, 0, source_parent)
        if 0 in filters and not self._name_matches(folded[0], index):    # cheapest data() first, the favourite's store read last ▸r/filter-role-numbers
            return False
        roles = library.AssetLibrary    # the role numbers every grid model reads from there
        category, tag = roles.CategoryRole, roles.TagRole
        kind, favourite = roles.RendererRole, roles.FavoriteRole
        if roles.IdRole in filters and index.data(roles.IdRole) not in filters[roles.IdRole]:
            return False
        if category in filters and not any(
                folded[category] == str(elem).strip().lower()
                for elem in index.data(category)):
            return False
        if tag in filters and not any(
                folded[tag] in str(elem).lower() for elem in index.data(tag)):
            return False
        if kind in filters and not kind_matches(folded[kind], index.data(kind)):
            return False
        return favourite not in filters or filters[favourite] == index.data(favourite)
