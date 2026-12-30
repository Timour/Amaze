"""What one conversion made, input by input, and the message after a batch."""

from amaze import messages
from amaze.core import renderers


def summary(made: int, total: int, sources, target: str) -> str:
    """The one message after a batch: `made` of `total` materials of `sources` became `target`."""
    shown = " and ".join(renderers.label(each.key) for each in renderers.ALL if each.key in sources)
    return messages.CONVERSION_SUMMARY % (made, total, shown, target)


class ConversionReport:
    """What the copy has in place of each input that differs, one line each; a repeated line once."""

    def __init__(self, mat_name: str) -> None:
        self.mat_name = mat_name
        self.skipped: list[str] = []
        self.approximated: list[str] = []
        self.refused: list[str] = []    # why the copy was not saved, each a sentence of its own

    def skip(self, msg: str) -> None:
        if msg not in self.skipped:
            self.skipped.append(msg)

    def approximate(self, msg: str) -> None:
        if msg not in self.approximated:
            self.approximated.append(msg)

    def is_clean(self) -> bool:
        return not self.skipped and not self.approximated

    def summary_lines(self) -> list[str]:
        lines = [f'"{self.mat_name}":']
        lines += [messages.CONVERSION_APPROXIMATED_LINE % msg for msg in self.approximated]
        lines += [messages.CONVERSION_DIFFERS_LINE % msg for msg in self.skipped]
        return lines if len(lines) > 1 else lines + [messages.CONVERSION_WHOLE_LINE]
