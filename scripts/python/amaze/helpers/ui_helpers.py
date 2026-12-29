"""Shared UI elements: the drag tag, the ui/ asset and SVG readers, the logo and the colour picker."""

import os
import re
import time

from PySide6 import QtWidgets, QtCore, QtGui, QtQml, QtQuick, QtSvg

import amaze
from amaze import amazetheme
from amaze.core import debug
from amaze.helpers import fonts, theme


def open_url(url: str) -> None:
    """Open `url` in the system's browser; a refusal is logged, as a silent failure gives no clue."""
    if not QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)):
        debug.event("prefs", "the OS refused to open the link", url=url)


def drag_tag_style() -> str:
    """The drag name tag's look: Qt's tooltip colours, which Houdini's theme sets; read at each drag."""
    palette, role = QtWidgets.QApplication.palette(), QtGui.QPalette.ColorRole
    return ("background-color: %s; color: %s; font-family: \"%s\"; border-radius: %dpx; padding: %dpx %dpx;" % (
        palette.color(role.ToolTipBase).name(), palette.color(role.ToolTipText).name(),
        fonts.INTERFACE_FAMILY, theme.ui_px(4), theme.ui_px(2), theme.ui_px(8)))


def name_tag_pixmap(name: str) -> QtGui.QPixmap:
    """The drag tag as a pixmap, the drag picture for the native drags."""
    label = QtWidgets.QLabel(str(name))
    label.setStyleSheet(drag_tag_style())
    label.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
    label.adjustSize()
    label.ensurePolished()
    return label.grab()


def cursor_overlay(text: str = "") -> QtWidgets.QLabel:
    """Frameless, always-on-top, click-through label: the window every cursor overlay is."""
    label = QtWidgets.QLabel(text)
    label.setWindowFlags(    # WindowTransparentForInput is the OS-level click-through ▸r/qt-windows-macos
        QtCore.Qt.WindowType.ToolTip
        | QtCore.Qt.WindowType.FramelessWindowHint
        | QtCore.Qt.WindowType.WindowStaysOnTopHint
        | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        | QtCore.Qt.WindowType.WindowTransparentForInput
    )
    label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    label.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)    # showing it never activates
    return label


class DragMarks:
    """What a drag shows at the cursor: its name tag, the copy pointer, and a miss's mark."""

    MISS_MS = 167    #: how long the miss mark stays on screen (ms) ▸r/qt-windows-macos
    MISS_ICON = "icon_drop_miss.svg"    # frame X01b's mark, in the red it is drawn in

    def __init__(self) -> None:
        self._tag = None
        self._pointer_adds = False    # whether the copy pointer is the one shown
        self._pointer_before = None    # the pointer before the drag's first plus; None: Qt holds none of the drag's
        self._miss = None    # one window, reused for every miss
        self._miss_serial = 0    # stops a stale timer hiding a newer miss

    def show_tag(self, name: str) -> None:
        tag = self._tag = cursor_overlay(str(name or ""))
        tag.setStyleSheet(drag_tag_style())    # as `name_tag_pixmap` draws it: every drag tag alike
        tag.adjustSize()
        self.move_tag()
        tag.show()

    def move_tag(self) -> None:
        if self._tag is not None:
            pos = QtGui.QCursor.pos()
            self._tag.move(pos.x() + theme.ui_px(12), pos.y() + theme.ui_px(14))    # where Qt's file tag sits

    def tag_shown(self, shown: bool) -> None:
        if self._tag is not None:
            self._tag.setVisible(shown)

    def pointer_adds(self, shown: bool, before: QtGui.QCursor) -> None:
        """The system's copy pointer, an arrow with a plus, else `before`, the drag's pointer until then."""
        if shown == self._pointer_adds:
            return
        self._pointer_adds = shown
        if self._pointer_before is None:    # the first plus: Qt's application pointer is the drag's from here
            self._pointer_before = QtGui.QCursor(before)
            QtGui.QGuiApplication.setOverrideCursor(QtCore.Qt.CursorShape.DragCopyCursor)
            return
        shape = QtGui.QCursor(QtCore.Qt.CursorShape.DragCopyCursor) if shown else self._pointer_before
        QtGui.QGuiApplication.changeOverrideCursor(shape)    # changed, not removed ▸r/override-pointer-mid-drag

    def pointer_back(self) -> None:
        """The drag's end: `before` is shown, then the windows have their own pointers again."""
        if self._pointer_before is None:
            return
        self.pointer_adds(False, self._pointer_before)
        self._pointer_before = None
        QtGui.QGuiApplication.restoreOverrideCursor()

    @staticmethod
    def tag_picture(name: str) -> QtGui.QPixmap:
        return name_tag_pixmap(name)

    @staticmethod
    def arrow_picture() -> QtGui.QPixmap:
        """Houdini's default arrow, for a drag Qt runs: Qt shows its own pointer otherwise."""
        return houdini_pointer("iris")    # Houdini's name for it

    def hide_tag(self) -> None:
        tag, self._tag = self._tag, None
        if tag is not None:
            tag.hide()
            tag.close()
            tag.deleteLater()

    def show_miss(self) -> None:
        """The miss mark at the cursor for MISS_MS."""
        size = theme.ui_px(22)
        image = svg_image(self.MISS_ICON, size)
        if image is None:
            return
        pixmap = QtGui.QPixmap.fromImage(image)
        label = self._miss
        if label is None:
            label = self._miss = cursor_overlay()
            label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        label.setPixmap(pixmap)
        label.adjustSize()
        pos = QtGui.QCursor.pos()
        label.move(pos.x() - size // 2, pos.y() - size // 2)
        label.show()
        shown_at = time.time()
        self._miss_serial += 1
        serial = self._miss_serial

        def done(window=label):
            """Hide the X, unless a newer miss took the window since."""
            if self._miss_serial != serial:
                return
            debug.event("drag", "indicator hidden", shown_ms=round((time.time() - shown_at) * 1000))
            try:
                window.clear()
                window.hide()
            except RuntimeError:
                pass

        QtCore.QTimer.singleShot(self.MISS_MS, done)


_svg_image_cache: dict = {}    # rendered ui/ SVGs keyed by (name, side); a stored False means tried and failed


def svg_image(name: str, side: int = 512):
    """A ui/ SVG rendered once as a square QImage, or None when it is missing or unreadable."""
    key = (name, side)
    cached = _svg_image_cache.get(key)
    if cached is None:
        image = None
        path = amaze.package_file("ui", name)
        try:
            if os.path.exists(path):
                img = QtGui.QImage(side, side, QtGui.QImage.Format.Format_ARGB32)
                if paint_svg(img, path):
                    image = img
            else:
                debug.event("ui", "ui asset missing", name=name, path=path)
        except Exception as exc:                          # noqa: BLE001
            debug.event("ui", "ui asset not rendered",     # event, not note: the caller still draws without it
                        name=name, error=str(exc))
        cached = image if image is not None else False
        _svg_image_cache[key] = cached
    return cached or None


def paint_svg(device, svg) -> bool:
    """Fill `device` transparent and draw `svg` - a path, or SVG text as bytes; False if unreadable."""
    device.fill(QtCore.Qt.GlobalColor.transparent)
    renderer = QtSvg.QSvgRenderer(
        QtCore.QByteArray(svg) if isinstance(svg, bytes) else svg)
    if not renderer.isValid():
        return False
    painter = QtGui.QPainter(device)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    return True


def houdini_pointer(name: str) -> QtGui.QPixmap:
    """Houdini's own pointer `name`, its tip at the picture's centre; null when Houdini has none."""
    import hou
    picture = QtGui.QPixmap()
    try:
        with open(hou.findFile("config/Cursors/CursorMapping"), encoding="utf-8") as table:
            entry = dict(re.findall(r"^%s\.(file|x|y)\s*:=\s*([^;\s]+)" % re.escape(name), table.read(), re.M))
        renderer = QtSvg.QSvgRenderer(hou.findFile("config/Cursors/" + entry["file"]))
        size, tip = renderer.defaultSize(), QtCore.QPoint(int(entry["x"]), int(entry["y"]))
    except (hou.OperationFailed, OSError, KeyError, ValueError) as exc:
        debug.event("ui", "houdini pointer not read", name=name, error=str(exc))
        return picture
    if not renderer.isValid():
        debug.event("ui", "houdini pointer not rendered", name=name)
        return picture
    centre = QtCore.QPoint(max(tip.x(), size.width() - tip.x()), max(tip.y(), size.height() - tip.y()))
    picture = QtGui.QPixmap(2 * centre.x(), 2 * centre.y())    # Qt takes a drag pointer's centre as its tip
    picture.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(picture)
    try:
        renderer.render(painter, QtCore.QRectF(QtCore.QPointF(centre - tip), QtCore.QSizeF(size)))
    finally:
        painter.end()
    return picture


def os_file_icon(path: str, side: int) -> QtGui.QImage:
    """The system's icon for `path`'s file type, centred on a transparent `side` square; never empty."""
    provider = QtWidgets.QFileIconProvider()
    icon = provider.icon(QtCore.QFileInfo(path))
    target = side // 2
    pixmap = icon.pixmap(target, target)
    if pixmap.isNull():
        style = QtWidgets.QApplication.style()
        if style is not None:
            pixmap = style.standardIcon(
                QtWidgets.QStyle.StandardPixmap.SP_FileIcon
            ).pixmap(target, target)
    image = QtGui.QImage(
        side, side,
        QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    if not pixmap.isNull():
        drawn = min(target, pixmap.width() * 2)    # a small native icon upscales at most 2x
        painter = QtGui.QPainter(image)
        painter.setRenderHint(
            QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        offset = (side - drawn) // 2
        painter.drawPixmap(
            QtCore.QRect(offset, offset, drawn, drawn), pixmap)
        painter.end()
    return image


LOGO_HEIGHT = 34    # the About wordmark's drawn height, its empty margin trimmed off
_SVG_SIZE = re.compile(r'viewBox="0 0 ([0-9.]+) ([0-9.]+)"')    # an SVG file's drawn width and height
_logo_cache = None   # the wordmark rendered for one pixel ratio, reused while the ratio stays


def logo_image(ratio: float):
    """The Amaze wordmark cropped to its pixels, LOGO_HEIGHT tall at pixel ratio `ratio`. ▸r/screen-dpr"""
    global _logo_cache
    if isinstance(_logo_cache, dict) and _logo_cache.get("dpr") == ratio:
        return _logo_cache["image"] or None

    path = amaze.package_file("ui", "logo.svg")
    image = None
    try:
        with open(path, encoding="utf-8") as handle:
            drawn = _SVG_SIZE.search(handle.read())
        tall = round(1024 * float(drawn.group(2)) / float(drawn.group(1)))    # paint_svg fills the image
        full = QtGui.QImage(1024, tall, QtGui.QImage.Format.Format_ARGB32)
        if paint_svg(full, path):
            box = QtGui.QRegion(
                QtGui.QBitmap.fromImage(full.createAlphaMask())
            ).boundingRect()
            if not box.isEmpty():
                image = full.copy(box).scaledToHeight(   # DEVICE pixels tall, drawn back at logical size
                    max(1, round(theme.ui_px(LOGO_HEIGHT) * ratio)),
                    QtCore.Qt.TransformationMode.SmoothTransformation,
                )
                image.setDevicePixelRatio(ratio)
    except Exception as exc:                                # noqa: BLE001
        debug.event("prefs", "About logo not loaded", error=str(exc))   # event, not note: it is cosmetic
    _logo_cache = {"dpr": ratio, "image": image if image is not None
                   else False}
    return image


class LogoImages(QtQuick.QQuickImageProvider):
    """`image://amazelogo/logo`: the trimmed wordmark at the pixel ratio the QML asks for."""

    def __init__(self) -> None:
        super().__init__(QtQml.QQmlImageProviderBase.ImageType.Image)

    def requestImage(self, _key: str, size: QtCore.QSize, requested: QtCore.QSize) -> QtGui.QImage:
        ratio = requested.height() / LOGO_HEIGHT if requested.height() > 0 else theme.screen_ratio()
        image = logo_image(ratio) or QtGui.QImage()
        size.setWidth(image.width())
        size.setHeight(image.height())
        return image


TAB_ART = amazetheme.drawn_tabs()["icons"]    # a section's art and its drawn box; a tab with no entry has no icon


def art_box(art: str) -> QtCore.QRectF:
    """An art file's own box, its layer's box at 0,0: it reaches past that by what the art overhangs."""
    return QtSvg.QSvgRenderer(amaze.package_file("ui", art)).viewBoxF()


def section_tab_rows(segments) -> list:
    """The tab strip's rows: each name, its art, drawn box, gap to the name and the file's box."""
    rows = []
    for key, label in segments:
        row = {"label": label, "icon": "", "width": 0, "height": 0, "gap": 0,
               "artX": 0, "artY": 0, "artWidth": 0, "artHeight": 0}
        if key in TAB_ART:
            art, width, height, gap = TAB_ART[key]
            box = art_box(art)
            row.update(icon=art, width=width, height=height, gap=gap, artX=box.x(), artY=box.y(),
                       artWidth=box.width(), artHeight=box.height())
        rows.append(row)
    return rows


def pick_color(initial: str):
    """Houdini's colour picker, from `initial` when it is a colour: a QColor, or None for Cancel."""
    import hou
    start = QtGui.QColor(initial or "")
    seed = hou.Color((start.redF(), start.greenF(), start.blueF())) if start.isValid() else None
    chosen = hou.ui.selectColor(initial_color=seed)
    if chosen is None:
        return None
    r, g, b = chosen.rgb()
    return QtGui.QColor.fromRgbF(max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)))
