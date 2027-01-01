"""Online material sources, one adapter per library, stdlib HTTP only. ▸r/matx-network-hardening"""

from __future__ import annotations

import functools
import json
import math
import os
import posixpath
import re
import shutil
import ssl
import struct
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

import amaze
from amaze.core import debug, stoppable
from amaze.helpers import hostos, wording
from amaze import conversion, messages

USER_AGENT = "Amaze/1.0 (Houdini material library)"
TIMEOUT = 30
NO_ANSWER = (urllib.error.URLError, TimeoutError, ConnectionError)    #: a request its service did not answer



def _res_rank(label: str) -> int:
    """Sort key for a resolution label; -1 if unrecognised."""
    m = re.search(r"(\d+)\s*k", str(label).lower())
    if not m:
        return -1
    try:
        return int(m.group(1))
    except ValueError:
        return -1


COLOUR_MAP_STEMS = ("col1", "coll1", "albedo")    # Poly Haven colour maps named `diff` ▸r/matx-source-quirks


def is_resolution(label: str, wanted: str) -> bool:
    """Whether `label` names the resolution `wanted` names, `2K-JPG` and `2k` alike."""
    return _res_rank(label) > 0 and _res_rank(label) == _res_rank(wanted)


def names_a_resolution(label: str) -> bool:
    """Whether `label` reads as a resolution, like `2k` or `4K-JPG`."""
    return _res_rank(label) > 0


def pick_resolution(available, preferred: str) -> str | None:
    """Exact, else the next higher, else the highest below; None when either is no resolution."""
    ranked = sorted(
        ((_res_rank(a), a) for a in available or () if names_a_resolution(a)),
        key=lambda t: t[0],
    )
    want = _res_rank(preferred)
    if not ranked or want <= 0:
        return None
    for rank, label in ranked:          # exact, then next highest
        if rank >= want:
            return label
    return ranked[-1][1]                # nothing higher - take the largest


@functools.cache
def _ssl_context():
    """A verifying context on certifi and the system's store, built once. ▸r/matx-network-hardening"""
    try:
        import certifi

        context = ssl.create_default_context(cafile=certifi.where())
    except Exception as exc:
        debug.note("no certifi - using the system CA store", error=str(exc))    # never unverified
        context = ssl.create_default_context()
    try:
        context.load_default_certs()    # the system's own: where a proxy's root is installed
    except (ssl.SSLError, OSError) as exc:
        debug.note("the system CA store could not be read - certifi alone", error=str(exc))
    _load_system_bundle(context)
    return context


def _load_system_bundle(context) -> None:
    """Load the system's certificate file when OpenSSL's own paths do not exist."""
    paths = ssl.get_default_verify_paths()
    named = any(os.environ.get(name) for name in (paths.openssl_cafile_env, paths.openssl_capath_env))
    if named or paths.cafile or paths.capath:    # the default store has read these
        return
    for bundle in hostos.certificate_bundles():
        try:
            context.load_verify_locations(cafile=bundle)
        except OSError:    # missing or not certificates: the next one
            continue
        return


ALLOWED_SCHEMES = ("https",)    # remote JSON supplies every URL here ▸r/matx-network-hardening


def _checked_url(url: str) -> str:
    """`url` when its scheme is allowed, else `""`; checked for the first request and each redirect."""
    scheme = urllib.parse.urlparse(str(url or "")).scheme.lower()
    if scheme in ALLOWED_SCHEMES:
        return str(url)
    debug.event("online", "refused a URL the catalogue supplied",
                scheme=scheme or "(none)", url=str(url)[:120])
    return ""


class _HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect to a non-https URL is not followed: TLS verification needs https on every hop."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _checked_url(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _request(url: str, headers=None):
    if not _checked_url(url):
        raise urllib.error.URLError(
            "refused a URL that is not https")
    req = urllib.request.Request(
        url, headers=dict({"User-Agent": USER_AGENT}, **(headers or {})))
    try:
        opener = urllib.request.build_opener(    # https only, redirects too ▸r/matx-network-hardening
            stoppable.HTTPSHandler(_ssl_context()),
            _HttpsOnlyRedirects())
        return opener.open(req, timeout=TIMEOUT)
    except urllib.error.URLError as exc:
        # never retried unverified; the check below only picks the message ▸r/matx-network-hardening
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, ssl.SSLError):
            host = urllib.parse.urlsplit(url).netloc
            debug.note(
                "TLS verification FAILED for %s (%s) - refusing to "
                "fetch. The certificate could not be verified, which is "
                "what an intercepting proxy looks like." % (host, reason),
                host=host, error=str(reason))
        raise


def get_text(url: str) -> str:
    """A URL as decoded text - for sources whose catalogue is served as HTML rather than an API."""
    with _request(url) as response:
        return response.read().decode("utf-8", "replace")


def get_json(url: str):
    with _request(url) as resp:
        return json.loads(resp.read().decode("utf-8"))


STORE_URL = "https://amazelib.com/store/"    # Amaze's own server: packages, add-ons, previews, releases


def store_url(path: str) -> str:
    """The address of `path`, a path relative to the store's base."""
    return STORE_URL + urllib.parse.quote(path)


def store_files(folder: str) -> list:
    """The path of each file under `folder` in the store, read from its index.json."""
    paths = (str(entry.get("path") or "") for entry in
             get_json(store_url("index.json")).get("files") or ())
    return [path for path in paths if path.startswith(folder + "/")]


def mtlx_document(mtlx_path: str):
    """The MaterialX document in a .mtlx file; raises MaterialX's own error when it cannot be read."""
    import MaterialX as mx
    document = mx.createDocument()
    mx.readFromXmlFile(document, mtlx_path)
    return document


def repair_mtlx_references(mtlx_path: str, dest_dir: str) -> list:
    """Repoint a downloaded .mtlx at the files fetched; a list of every change. ▸r/matx-source-quirks"""
    repairs = []
    try:
        with open(mtlx_path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return repairs

    referenced = set(
        re.findall(r'value="([^"]+\.[A-Za-z][A-Za-z0-9]{1,3})"', text)    # extension starts with a letter
    )
    if not referenced:
        return repairs

    base = os.path.dirname(mtlx_path)    # a reference is relative to its document, as translated
    on_disk = {}    # the downloaded files, indexed by file stem
    for root, _dirs, files in os.walk(dest_dir):
        for name in files:
            stem = os.path.splitext(name)[0]
            rel = os.path.relpath(os.path.join(root, name), base)
            on_disk.setdefault(stem, rel.replace(os.sep, "/"))

    changed = False
    for ref in referenced:
        if os.path.exists(os.path.join(base, ref)):
            continue
        stem = os.path.splitext(os.path.basename(ref))[0]
        have = on_disk.get(stem)
        if not have and "_diff_" in stem:    # one colour role, several stems ▸r/matx-source-quirks
            for other in COLOUR_MAP_STEMS:
                have = on_disk.get(stem.replace("_diff_", "_%s_" % other))
                if have:
                    break
        if not have:
            repairs.append({"reference": ref, "fixed_to": None})
            continue
        text = text.replace('value="%s"' % ref, 'value="%s"' % have)
        repairs.append({"reference": ref, "fixed_to": have})
        changed = True

    if changed:
        try:    # `dest_dir` is a download folder outside the library, until the save takes its files
            with hostos.scratch_beside(mtlx_path) as scratch, \
                    open(scratch, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        except OSError as exc:
            debug.event("online", "mtlx repair could not be written",
                        path=mtlx_path, error=str(exc))
            debug.note(
                "the texture paths inside the downloaded material "
                "could not be updated (%s)." % exc, path=mtlx_path)    # the cause; the caller reports the rest
            for entry in repairs:
                entry["fixed_to"] = None
                entry["error"] = str(exc)
    return repairs


class ShortDownload(OSError):
    """A response body shorter than its declared Content-Length; `read` and `total` hold the counts."""

    def __init__(self, url: str, read: int, total: int) -> None:
        super().__init__("truncated download: got %d of %d bytes from %s"
                         % (read, total, url))
        self.read = read
        self.total = total


class DownloadTooLarge(OSError):
    """A response body over the caller's `ceiling`, by its Content-Length or by the bytes received."""

    def __init__(self, ceiling: int) -> None:
        super().__init__(messages.DOWNLOAD_TOO_LARGE % wording.byte_size(ceiling))


class RangeIgnored(OSError):
    """A ranged request answered with more than the part asked for, which is not read on."""

    def __init__(self, url: str, asked: int) -> None:
        super().__init__("%s answered with more than the %d bytes asked for" % (url, asked))


def _copy_body(resp, write, on_bytes=None, total=0, limit=0) -> int:
    """A body through `write` in 64 KB chunks, on_bytes after each; stops one byte past `limit`."""
    read = 0
    while not limit or read <= limit:
        chunk = resp.read(min(1 << 16, limit + 1 - read) if limit else 1 << 16)
        if not chunk:
            break
        write(chunk)
        read += len(chunk)
        if on_bytes is not None:
            on_bytes(read, total)
    return read


def stream_into(url: str, path: str, on_bytes=None, ceiling: int = 0) -> int:
    """The body at `url` into `path`; the bytes read, or ShortDownload or DownloadTooLarge."""
    with _request(url) as resp, open(path, "wb") as fh:
        try:
            total = int(resp.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            total = 0
        if ceiling and total > ceiling:    # the declared Content-Length, checked before any byte is read
            raise DownloadTooLarge(ceiling)

        def counted(read, total):
            if ceiling and read > ceiling:    # the bytes received, whatever Content-Length said
                raise DownloadTooLarge(ceiling)
            if on_bytes is not None:
                on_bytes(read, total)

        read = _copy_body(resp, fh.write, counted, total)
    if total and read != total:    # a short body ends the loop normally ▸r/matx-source-quirks
        raise ShortDownload(url, read, total)
    return read


def read_range(url: str, start: int, end: int, on_bytes=None) -> bytes:
    """Bytes start..end of `url`; RangeIgnored as soon as the answer runs past them."""
    asked, chunks = end - start + 1, []
    with _request(url, headers={"Range": "bytes=%d-%d" % (start, end)}) as resp:
        read = _copy_body(resp, chunks.append, on_bytes, asked, limit=asked)
    if read > asked:    # a host that ignores Range sends the whole object
        raise RangeIgnored(url, asked)
    return b"".join(chunks)


def ranged_reader(url: str):
    """`get_range(start, end, on_bytes=None)` over one object; on_bytes streams it in chunks."""
    def get_range(start, end, on_bytes=None):
        data = read_range(url, start, end, on_bytes)
        if len(data) != end - start + 1:
            raise ShortDownload(url, len(data), end - start + 1)
        return data
    return get_range


def spanned_reader(parts):
    """`get_range` over an archive published in parts [(url, size)], read as one file."""
    spans, offset = [], 0
    for url, size in parts:
        spans.append((offset, int(size), ranged_reader(url)))
        offset += int(size)

    def get_range(start, end, on_bytes=None):
        chunks, done = [], 0
        for first, size, read in spans:
            lo, hi = max(start, first), min(end, first + size - 1)
            if lo > hi:
                continue
            if on_bytes is None:
                chunk = read(lo - first, hi - first)
            else:
                chunk = read(lo - first, hi - first,
                             lambda n, _t, d=done: on_bytes(d + n, end - start + 1))
            chunks.append(chunk)
            done += len(chunk)
        return b"".join(chunks)
    return get_range


def report_unsafe(kind: str, paths) -> None:
    """One log line and ONE alert for remote paths skipped because they point outside the library."""
    if not paths:
        return
    debug.event("online", "skipped %s paths outside the library" % kind,
                count=len(paths), paths=list(paths)[:20])
    debug.alert(messages.UNSAFE_ARCHIVE_PATHS_SKIPPED % len(paths),
                key="online-unsafe-archive-paths")


def download_ceiling() -> int:
    """The most bytes one download may hold: the limit of one package import. ▸r/zip-declared-size"""
    from amaze.core import packages
    return packages.MAX_UNPACKED_BYTES


def download(url: str, dest_path: str, on_bytes=None, ceiling=None) -> str:
    """Stream a URL to `dest_path` via a scratch file beside it; DownloadTooLarge past `ceiling`."""
    if ceiling is None:
        ceiling = download_ceiling()
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    with hostos.scratch_beside(dest_path) as tmp_path:    # a fixed .part name was shared by concurrent downloads
        stream_into(url, tmp_path, on_bytes, ceiling)
    return dest_path


def share_read(progress):
    """The `on_bytes` of one download for `progress`: its share at each chunk, 0 with no length sent."""
    if progress is None:
        return None
    return lambda read, total: progress(min(1.0, read / total) if total else 0.0)    # a stop is read here


def write_preview(path: str, data: bytes) -> None:
    """A tile's picture into `path` through a unique scratch beside it, so no reader sees a part."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with hostos.scratch_beside(path) as scratch, open(scratch, "wb") as handle:
        handle.write(data)


def _as_text(value) -> str:
    """Whatever a source gave us, as a display string."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return ", ".join(str(v) for v in value.keys())
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(v) for v in value)
    return str(value)


class MatxRecord:
    """One material from any source, normalised."""

    def __init__(
        self,
        source,
        uid,
        title,
        author="",
        category="",
        tags=None,
        preview_url="",
        licence="",
        kind="package",
        payload=None,
    ):
        self.source = source
        self.uid = uid
        self.title = title
        self.author = _as_text(author)    # a list, a dict of names or a string, as one string
        self.category = category      # capitalised, unsuffixed (see _cat)
        self.tags = tags or []
        self.preview_url = preview_url
        self.licence = licence
        self.kind = kind              # "package" | "values" | "amazepkg"
        self.payload = payload or {}

    def __repr__(self):
        return "<MatxRecord %s/%s %r>" % (self.source, self.kind, self.title)

    def to_dict(self) -> dict:
        """Plain-dict form for the on-disk catalogue cache."""
        return {
            "source": self.source, "uid": self.uid, "title": self.title,
            "author": self.author, "category": self.category,
            "tags": self.tags, "preview_url": self.preview_url,
            "licence": self.licence, "kind": self.kind,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "MatxRecord":
        return cls(
            source=d.get("source", ""), uid=d.get("uid", ""),
            title=d.get("title", "Untitled"), author=d.get("author", ""),
            category=d.get("category", ""), tags=d.get("tags") or [],
            preview_url=d.get("preview_url", ""),
            licence=d.get("licence", ""), kind=d.get("kind", "package"),
            payload=d.get("payload") or {},
        )


class MatxSource:
    """Adapter interface. Subclasses must not import hou."""

    name = ""
    licence = ""
    kind = "package"
    PREVIEWS = ""    # Amaze's own renders of this source, a zip in the store ▸r/simready-release
    listing_error = ""    # why the last listing is shown but never cached as whole; "" when it is

    def page_url(self, record) -> str:
        """A link to where this material came from: its own page where known, else the library's."""
        return ""

    def list_materials(self, search="", offset=0, limit=60) -> list:
        raise NotImplementedError

    def remember(self, records) -> None:
        """Before a refresh: this source's records from the last full listing, to reuse."""

    def resolutions(self, record) -> list:
        return []

    def picks_resolution(self, record) -> bool:
        """Whether importing `record` downloads one of several resolutions; values and packages do not."""
        return getattr(record, "kind", "") not in ("values", "amazepkg")

    def files(self, record, resolution) -> list:
        """Each file an import of `record` will fetch, (url, path in its folder); [] when not known ahead."""
        return []

    def fetch(self, record, resolution, dest_dir, progress=None) -> dict:
        """Fetch one record: {"mtlx": path} or {"values": {...}}; progress(0..1) over its download."""
        raise NotImplementedError

    def _cat(self, name):
        """One capitalised category from a string, a list or nothing; "Uncategorized" for none."""
        if isinstance(name, (list, tuple)):
            name = name[0] if name else None
        name = (str(name).strip() if name else "") or "Uncategorized"
        return " ".join(w[:1].upper() + w[1:] for w in name.split())
    def refresh(self):
        """Drop this source's caches so the next listing rebuilds; never fetches; subclasses call it."""
        self._previews = None    # the hosted previews' zip offsets, cleared here: each subclass calls super()

    def needs_download(self, record) -> bool:
        """True when importing `record` downloads bytes."""
        return getattr(record, "kind", "") != "values"

    def with_previews(self, records) -> list:
        """`records` with their places in the PREVIEWS zip; a failed read is kept in `listing_error`."""
        self.listing_error = ""
        places = self._preview_places() if self.PREVIEWS else {}
        for record in records:
            place = places.get(record.uid + ".jpg")
            if place:
                record.payload["preview"] = dict(place)
        return records

    def _preview_places(self) -> dict:
        """Each hosted preview's {offset, size, crc} from the zip's directory; {} when unreadable."""
        if getattr(self, "_previews", None) is None:
            try:
                bundle, _remote = open_remote_zip([(self.PREVIEWS, remote_size(self.PREVIEWS))])
            except Exception as exc:                      # noqa: BLE001
                self.listing_error = "hosted previews unreadable: %s" % exc
                debug.event("online", "hosted previews unreadable", source=self.name,
                            error=str(exc))
                return {}
            self._previews = {
                info.filename: {"offset": info.header_offset, "size": info.compress_size,
                                "crc": info.CRC}
                for info in bundle.infolist()
                if info.compress_type == zipfile.ZIP_STORED and info.filename.endswith(".jpg")}
        return self._previews

    def read_thumb_to(self, record, path: str) -> None:
        """A tile's picture: one ranged read of its member's 30-byte header, name and data."""
        place = record.payload.get("preview") or {}
        start, size = int(place["offset"]), int(place["size"])
        blob = read_range(self.PREVIEWS, start, start + 30 + 1024 + size - 1)
        local = len(blob) >= 30 and blob[:4] == b"PK\x03\x04"
        skip = 30 + sum(struct.unpack("<HH", blob[26:30])) if local else 0
        data = blob[skip:skip + size]
        if not skip or len(data) != size or zlib.crc32(data) != int(place["crc"]):
            raise ValueError("the hosted picture for %s is not the one listed" % record.title)
        write_preview(path, data)



class GPUOpenSource(MatxSource):
    """AMD GPUOpen MaterialX Library: .mtlx and texture packages per resolution, like `1k 8b`."""

    name = "GPUOpen"
    licence = "MIT Public Domain"
    PREVIEWS = store_url("previews/gpuopen-previews.zip")
    API = "https://api.matlib.gpuopen.com/api"    # "matlib" is THEIR hostname, never ours to rename - ▸r/matx-source-quirks

    def page_url(self, record) -> str:
        return "https://matlib.gpuopen.com/"    # no confirmed per-material permalink scheme, so the library home

    def __init__(self):
        self._categories = None

    def refresh(self):
        self._categories = None    # only the cache goes: the listing worker that called this fetches
        super().refresh()

    def _category_map(self):
        if self._categories is not None:
            return self._categories
        cats = {}    # cached only on success ▸r/matx-source-quirks
        try:
            data = get_json(self.API + "/categories/?limit=100")
            for c in data.get("results", []):
                cats[c.get("id")] = c.get("title")
        except Exception as exc:                            # noqa: BLE001
            debug.event("online", "category lookup failed",
                        source=self.name, url=self.API, error=str(exc))
            # Uncategorized in the US spelling, matching the rest of the UI AND the label in the note below
            debug.note(
                "could not read the categories from %s (%s), so its "
                "materials are all listed under Uncategorized for "
                "now. The materials themselves are fine."
                % (self.name, exc))
            return {}       # not cached: the next call tries again
        self._categories = cats
        return self._categories

    def list_materials(self, search="", offset=0, limit=60):
        url = "%s/materials/?limit=%d&offset=%d" % (self.API, limit, offset)
        if search:
            url += "&search=" + urllib.parse.quote(search)
        data = get_json(url)
        cats = self._category_map()
        out = []
        for r in data.get("results", []):
            cat_ids = r.get("category") or []
            if not isinstance(cat_ids, list):
                cat_ids = [cat_ids]
            cat = next(
                (cats.get(c) for c in cat_ids if cats.get(c)), "Uncategorized"
            )
            renders = r.get("renders") or []
            out.append(
                MatxRecord(
                    source=self.name,
                    uid=r.get("id"),
                    title=r.get("title") or "Untitled",
                    author=r.get("author") or "",
                    category=self._cat(cat),
                    tags=[],
                    preview_url=(
                        "%s/renders/%s/download_thumbnail/"    # a 302 the opener follows
                        % (self.API, renders[0])
                        if renders else ""
                    ),
                    licence=r.get("license") or self.licence,
                    kind="package",
                    payload={"packages": r.get("packages") or []},
                )
            )
        out = self.with_previews(out)
        if self._categories is None:    # the lookup failed: all are listed under Uncategorized
            self.listing_error = self.listing_error or "categories unreadable"
        return out

    def _packages(self, record):
        """The material's packages as (resolution, id, url): all, or [] when one is not reached."""
        found = []
        for pid in record.payload.get("packages", []):
            try:
                p = get_json("%s/packages/%s/" % (self.API, pid))
            except Exception as exc:                        # noqa: BLE001
                debug.event("online", "package lookup failed",
                            source=self.name, title=record.title, error=str(exc))
                if isinstance(exc, urllib.error.HTTPError) and exc.code in (404, 410):
                    continue    # the site answered: it has this package no more
                debug.note(    # the site's name in the message, the HTTP error in the log data
                    "could not reach %s, so no download sizes are listed "
                    "for %s. Try again in a moment."
                    % (self.name, record.title), error=str(exc))
                return []    # a part of the list would pass for the material's whole set
            label = p.get("label") or ""
            if _res_rank(label) > 0:
                found.append((label.split()[0], pid, p.get("file_url")))
        return found

    def _resolved_packages(self, record):
        """This record's packages, looked up once, cached on success only. ▸r/matx-source-quirks"""
        cached = record.payload.get("_resolved")
        if cached:
            return cached
        found = self._packages(record)
        if found:
            record.payload["_resolved"] = found
        return found

    def resolutions(self, record):
        pkgs = self._resolved_packages(record)    # 8- and 16-bit packages count as one resolution
        seen = []
        for res, _pid, _url in pkgs:
            if res not in seen:
                seen.append(res)
        return seen

    def fetch(self, record, resolution, dest_dir, progress=None):
        pkgs = self._resolved_packages(record)
        chosen = None
        for res, _pid, url in pkgs:
            if res == resolution:
                chosen = url
                break
        if not chosen:
            raise RuntimeError("no downloadable package for " + record.title)
        os.makedirs(dest_dir, exist_ok=True)
        zip_path = os.path.join(dest_dir, "_package.zip")
        download(chosen, zip_path, share_read(progress))    # the zip is discarded even on failure ▸r/matx-source-quirks
        try:
            with zipfile.ZipFile(zip_path) as zf:
                safe = []    # members that stay inside dest_dir ▸r/matx-network-hardening
                skipped = []
                for member in zf.namelist():
                    try:
                        hostos.contained_join(dest_dir, member)    # realpaths, not normpath, so a symlink cannot lead outside dest_dir
                    except hostos.PathOutsideBase:
                        skipped.append(member)
                    else:
                        safe.append(member)
                from amaze.core import packages
                needed = packages.unpacked_bytes(zf, safe)
                if needed > packages.MAX_UNPACKED_BYTES:    # checked before report_unsafe, whose alert says the rest was imported
                    raise OSError(messages.PACKAGE_TOO_LARGE % (
                        wording.byte_size(needed), wording.byte_size(packages.MAX_UNPACKED_BYTES)))
                report_unsafe("archive", skipped)
                zf.extractall(dest_dir, members=safe)
        finally:
            hostos.discard_scratch(zip_path)
        if progress:
            progress(1.0)
        return {"mtlx": _find_mtlx(dest_dir)}


class PolyHavenSource(MatxSource):
    """Poly Haven textures, CC0: a .mtlx per resolution, fetched with each texture it includes."""

    name = "PolyHaven"
    licence = "CC0"
    API = "https://api.polyhaven.com"
    PREVIEWS = store_url("previews/polyhaven-previews.zip")

    def page_url(self, record) -> str:
        return "https://polyhaven.com/a/%s" % record.uid

    def list_materials(self, search="", offset=0, limit=60):
        data = get_json(self.API + "/assets?type=textures")
        items = sorted(data.items(), key=lambda kv: kv[1].get("name", ""))
        if search:
            s = search.lower()
            items = [
                kv for kv in items
                if s in (kv[1].get("name", "") or "").lower()
                or any(s in t.lower() for t in (kv[1].get("tags") or []))
            ]
        out = []
        for uid, r in items[offset:offset + limit]:
            cats = r.get("categories") or []
            out.append(
                MatxRecord(
                    source=self.name,
                    uid=uid,
                    title=r.get("name") or uid,
                    author=", ".join((r.get("authors") or {}).keys()),
                    category=self._cat(cats[0] if cats else None),
                    tags=r.get("tags") or [],
                    preview_url=r.get("thumbnail_url") or "",
                    licence=self.licence,
                    kind="package",
                    payload={},
                )
            )
        return self.with_previews(out)

    def _files(self, record):
        if "_files" not in record.payload:
            record.payload["_files"] = get_json(
                "%s/files/%s" % (self.API, record.uid)
            )
        return record.payload["_files"]

    def resolutions(self, record):
        try:
            return sorted(
                (self._files(record).get("mtlx") or {}).keys(),
                key=_res_rank,
            )
        except Exception as exc:                            # noqa: BLE001
            # a failure is shown in a note; [] alone means no mtlx variants ▸r/matx-source-quirks
            debug.event("online", "resolution lookup failed",
                        source=self.name, title=record.title,
                        url=self.API, error=str(exc))
            debug.note(
                "could not reach %s, so no download sizes are listed "
                "for %s. Try again in a moment."
                % (self.name, record.title), error=str(exc))
            return []

    def files(self, record, resolution) -> list:
        """The .mtlx, then each texture it includes."""
        mtlx_all = self._files(record).get("mtlx") or {}
        if not mtlx_all:
            raise RuntimeError(
                "no .mtlx variants listed for " + record.title)
        entry = mtlx_all.get(resolution)
        doc = entry.get("mtlx") if isinstance(entry, dict) else None
        if not doc:
            raise RuntimeError("no .mtlx for " + record.title)
        name = os.path.basename(urllib.parse.urlparse(doc["url"]).path)
        return [(doc["url"], name)] + [
            (info["url"], rel) for rel, info in (doc.get("include") or {}).items()]

    def fetch(self, record, resolution, dest_dir, progress=None):
        from amaze.core import downloads    # it streams through this module
        listed = self.files(record, resolution)
        os.makedirs(dest_dir, exist_ok=True)
        pairs, unsafe = [], []
        for url, rel in listed:
            try:
                pairs.append((url, hostos.contained_join(dest_dir, rel)))    # remote paths ▸r/matx-network-hardening
            except hostos.PathOutsideBase:
                unsafe.append(rel)
        report_unsafe("include", unsafe)
        downloads.fetch(pairs, progress)
        return {"mtlx": os.path.join(dest_dir, listed[0][1])}


class PhysicallyBasedSource(MatxSource):
    """PhysicallyBased: measured reference values, no textures, as preset standard surfaces."""

    name = "PhysicallyBased"
    licence = "CC0 1.0 - physicallybased.info (Anton Palmqvist)"    # as the project states it
    kind = "values"
    API = "https://api.physicallybased.info"
    PREVIEWS = store_url("previews/physicallybased-previews.zip")

    def page_url(self, record) -> str:
        return "https://physicallybased.info/"

    TABLE_FILE = "physicallybased_materials.json"    # the shipped dataset, read offline

    def __init__(self):
        self._all = None

    def refresh(self):
        self._all = None    # only the cache goes: the listing worker that called this fetches
        super().refresh()

    def _dataset(self, payload) -> list:
        """A live response's named entries; [] unless it looks like the dataset. ▸r/matx-source-quirks"""
        if not isinstance(payload, list):
            return []
        named = [    # an entry without a name has no id to list it under
            item for item in payload
            if isinstance(item, dict) and item.get("name") and isinstance(item["name"], str)
        ]
        good = [
            item for item in named
            if isinstance(item.get("color"), (list, tuple)) and len(item["color"]) >= 3
        ]
        if len(good) < len(payload) // 2:
            return []
        try:
            with open(self._table_path(), encoding="utf-8") as handle:
                shipped = len(json.load(handle).get("materials", {}))
        except (OSError, ValueError):
            shipped = 0
        return named if len(good) >= max(1, shipped // 2) else []    # half the shipped size or more

    def _table_path(self) -> str:
        return amaze.package_file("res", self.TABLE_FILE)

    def _load(self):
        """The dataset, live when usable, else the shipped table; call from a worker thread only."""
        if self._all is not None:
            return self._all
        try:
            live = get_json(self.API + "/materials")
            named = self._dataset(live)
            if named:
                self._all = named
                debug.event("online", "PhysicallyBased from the API",
                            materials=len(named))
                return self._all
            debug.event("online", "PhysicallyBased API returned something "
                        "unusable - keeping the shipped table",
                        got=len(live) if hasattr(live, "__len__") else "?")
        except Exception as exc:                       # noqa: BLE001
            debug.event("online", "PhysicallyBased API unreachable - "
                        "using the shipped table", error=str(exc))
        try:
            with open(self._table_path(), encoding="utf-8") as handle:
                table = json.load(handle).get("materials", {})
            self._all = [    # the name-keyed table in the API's list-of-dicts shape
                dict(entry, name=name)
                for name, entry in sorted(table.items())
            ]
            debug.event("online", "PhysicallyBased table loaded",
                        materials=len(self._all))
        except (OSError, ValueError) as exc:
            debug.event("online", "PhysicallyBased table unreadable",
                        error=str(exc))
            live = self._dataset(get_json(self.API + "/materials"))    # one re-fetch ▸r/matx-source-quirks
            if not live:
                raise ValueError(    # not cached: a later call tries again
                    "the PhysicallyBased response is not the dataset, "
                    "and the shipped table could not be read"
                )
            self._all = live
            debug.event("online", "PhysicallyBased from the API - the "
                        "shipped table is unreadable",
                        materials=len(live))
        return self._all

    def list_materials(self, search="", offset=0, limit=60):
        items = self._load()
        if search:
            s = search.lower()
            def _hay(m):
                cat = m.get("category")
                if isinstance(cat, (list, tuple)):
                    cat = " ".join(str(c) for c in cat)
                return "%s %s" % (m.get("name") or "", cat or "")
            items = [m for m in items if s in _hay(m).lower()]
        out = []
        for m in items[offset:offset + limit]:
            out.append(
                MatxRecord(
                    source=self.name,
                    uid=m.get("name"),
                    title=m.get("name") or "Untitled",
                    author="Anton Palmqvist",    # m["reference"] is a render URL, not an author
                    category=self._cat(m.get("category")),
                    tags=m.get("tags") or [],
                    preview_url="",
                    licence=self.licence,
                    kind="values",
                    payload={"values": m},
                )
            )
        return self.with_previews(out)

    def resolutions(self, record):
        return []           # nothing to download

    def fetch(self, record, resolution, dest_dir, progress=None):
        return {"values": record.payload.get("values", {})}


class RGLSource(MatxSource):
    """EPFL RGL measured BSDFs, CC0: colour and roughness derived, metalness inferred. ▸r/rgl-values"""

    name = "RGL"
    licence = "CC0 1.0 - EPFL Realistic Graphics Lab"
    kind = "values"
    SITE = "https://rgl.epfl.ch/materials"
    CDN = "https://d38rqfq1h7iukm.cloudfront.net/media/materials"
    PREVIEWS = store_url("previews/rgl-previews.zip")

    METAL_WORDS = (    # whole words that mark a material as metal
        "metal", "metallic", "aluminium", "aluminum", "copper", "steel",
        "brass", "bronze", "chrome", "gold", "golden", "silver", "nickel",
        "iron", "titanium", "tin", "zinc", "foil",
    )

    DIELECTRIC_WORDS = (    # these overrule a metal match ▸r/rgl-values
        "vinyl", "wrap", "wrapping", "fabric", "felt", "silk", "velvet",
        "wool", "cotton", "leather", "wood", "ceramic",
        "paint", "primer", "lacquer", "varnish",
    )

    DARKEST_CONDUCTOR = 0.25    # a peak colour below this is never a metal ▸r/rgl-values

    TABLE_FILE = "rgl_materials.json"    # measured values shipped for every published material

    def refresh(self):
        self._names = None
        super().refresh()

    def needs_download(self, record) -> bool:
        return str(getattr(record, "uid", "")) not in self.table()    # a uid not in the table downloads its BSDF

    def __init__(self):
        self._names = None
        self._table = None

    def table(self) -> dict:
        """uid -> measured values, read once from the shipped table."""
        if self._table is None:
            path = amaze.package_file("res", self.TABLE_FILE)
            try:
                with open(path, encoding="utf-8") as handle:
                    self._table = json.load(handle).get("materials", {})
            except (OSError, ValueError) as exc:
                debug.event("online", "RGL table unreadable", error=str(exc))
                self._table = {}
        return self._table

    def page_url(self, record) -> str:
        return "%s/%s" % (self.SITE, record.uid)

    def _catalogue(self):
        """Material names: the shipped table plus the live site when reachable; worker thread only."""
        if self._names is None:
            names = sorted(self.table().keys())
            try:
                html = get_text(self.SITE)
                live = set(re.findall(
                    r"/media/materials/([a-z0-9_]+)/", html
                ))
                names = sorted(set(names) | live)    # union, not replace
                debug.event("online", "RGL catalogue",
                            table=len(self.table()), live=len(live),
                            new=len(live - set(self.table())),
                            total=len(names))
            except Exception as exc:               # noqa: BLE001
                debug.event("online", "RGL site unreachable - "
                            "browsing the shipped table",
                            error=str(exc))
            self._names = names
        return self._names

    def _title(self, uid: str) -> str:
        return uid.replace("_", " ").strip().title()

    def list_materials(self, search="", offset=0, limit=60):
        names = self._catalogue()
        if search:
            needle = search.lower()
            names = [n for n in names if needle in n.lower()]
        out = []
        for uid in names[offset:offset + limit]:
            out.append(
                MatxRecord(
                    source=self.name,
                    uid=uid,
                    title=self._title(uid),
                    author="EPFL Realistic Graphics Lab",
                    category=self._cat(uid.split("_")[0]),
                    tags=["measured"] + uid.split("_"),
                    preview_url="",       # the tile is drawn, not fetched
                    licence=self.licence,
                    kind="values",
                    payload={"values": self._values_for(uid), "uid": uid},    # {} until imported if unknown
                )
            )
        return self.with_previews(out)

    def resolutions(self, record):
        return []

    def fetch(self, record, resolution, dest_dir, progress=None):
        uid = record.payload.get("uid") or record.uid    # dest_dir=None caches the BSDF locally
        entry = self.table().get(uid)
        if entry:
            values = self._values_for(uid)    # from the table, no download
            return {"values": values,
                    "note": self._note(entry.get("description", ""), values)}
        folder = dest_dir or os.path.join(hostos.cache_root(), "rgl")
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            folder = dest_dir or tempfile.gettempdir()
        target = hostos.contained_join(    # uid is remote ▸r/matx-network-hardening
            folder, "%s_rgb.bsdf" % hostos.safe_filename(str(uid)))
        if os.path.exists(target) and not self._is_measurement(target):
            debug.event("online", "cached RGL measurement is not a "
                        "tensor_file - refetching", uid=uid, path=target)
            try:
                os.remove(target)
            except OSError:
                pass
        unread = "%s did not return a measurement (the download is not a tensor_file)" % uid
        fresh = not os.path.exists(target)
        if fresh:
            download("%s/%s/%s_rgb.bsdf" % (self.CDN, uid, uid), target, share_read(progress))
            if not self._is_measurement(target):
                try:
                    os.remove(target)
                except OSError:
                    pass
                raise ValueError(unread)
        try:
            values, note = self.values_from_bsdf(target, uid)
        except (struct.error, ValueError, KeyError, IndexError, TypeError,
                ZeroDivisionError) as exc:    # the header matches but the body does not parse
            try:
                os.remove(target)
            except OSError:
                pass
            if fresh or os.path.exists(target):    # at most one download per fetch, never a loop
                raise ValueError(unread) from exc
            debug.event("online", "cached RGL measurement does not parse - "
                        "refetching", uid=uid, path=target, error=str(exc))
            return self.fetch(record, resolution, dest_dir, progress)
        return {"values": values, "note": note, "files": [target]}

    def _values_for(self, uid: str) -> dict:
        """Shading values for one material from the shipped table, {} for an unknown one."""
        entry = self.table().get(uid)
        if not entry:
            return {}
        values = {
            "color": entry.get("color"),
            "roughness": entry.get("roughness"),
            "metalness": entry.get("metalness"),
        }
        if entry.get("specularColor"):    # a pearl film's colour at the mirror ▸r/rgl-values
            values["specularColor"] = entry["specularColor"]
        return values

    @classmethod
    def infer_metal(cls, uid: str, description: str = "",
                    color=None) -> bool:
        """Metal from name and description; a dark measured `color` overrules the words. ▸r/rgl-values"""
        if color and max(color) < cls.DARKEST_CONDUCTOR:
            return False
        words = set(re.findall(
            r"[a-z]+", ("%s %s" % (uid or "", description or "")).lower()
        ))
        if words & set(cls.DIELECTRIC_WORDS):
            return False
        return bool(words & set(cls.METAL_WORDS))

    @staticmethod
    def _note(description: str, values: dict) -> str:
        """How each number was arrived at - stored on the material."""
        if values.get("specularColor"):
            colour = ("Base colour %s = 0.75 x the colour it reflects at the mirror direction, "
                      "which is also its specular colour %s"
                      % (values.get("color"), values.get("specularColor")))
        else:
            colour = ("Base colour = mean reflectance per channel at normal incidence %s"
                      % values.get("color"))
        return (
            "%s\n\nMeasured by EPFL RGL (CC0). %s; specular "
            "roughness %s, the square root of the GGX alpha from the "
            "measured NDF half-width. "
            "Metalness %s was inferred from the material's name and "
            "description - the measurement itself does not state it."
            % (description, colour, values.get("roughness"),
               values.get("metalness"))
        )

    BSDF_MAGIC = b"tensor_file\0"    # every RGL measurement starts with this

    @classmethod
    def _is_measurement(cls, path: str) -> bool:
        """Does this file actually start like an RGL measurement?"""
        try:
            with open(path, "rb") as handle:
                return handle.read(len(cls.BSDF_MAGIC)) == cls.BSDF_MAGIC
        except OSError:
            return False

    @classmethod
    def values_from_bsdf(cls, path: str, uid: str = ""):
        """(values, note) for one measured file, no network needed. ▸r/rgl-values"""
        from amaze.core import bsdf_reader

        data, _version, fields = bsdf_reader.read(path)
        description = ""
        if "description" in fields:
            raw, _shape = bsdf_reader.values(data, fields["description"])
            description = bytes(raw).decode("utf-8", "replace").strip()

        rgb, shape = bsdf_reader.values(data, fields["rgb"])    # base colour: mean reflectance per channel at normal incidence
        _phi, _theta, channels, height, width = shape
        plane = height * width
        colour = []
        for channel in range(channels):
            start = channel * plane
            chunk = rgb[start:start + plane]
            colour.append(round(max(0.0, sum(chunk) / len(chunk)), 5))    # clamped at zero ▸r/rgl-values

        ndf, ndf_shape = bsdf_reader.values(data, fields["ndf"])    # GGX alpha from the NDF ▸r/rgl-values
        columns = ndf_shape[-1]
        alphas = []
        for start in range(0, len(ndf), columns):    # a profile per direction; isotropic repeats one
            profile = ndf[start:start + columns]
            half = max(profile) / 2.0 if profile else 0.0
            index = next(
                (i for i, v in enumerate(profile) if v <= half), columns - 1
            )
            theta = (index / max(columns - 1, 1)) ** 2 * (math.pi / 2)    # the file's grid is u squared
            alphas.append(min(1.0, math.tan(theta) / 0.6436) if theta < math.pi / 2 else 1.0)
        alpha = math.sqrt(max(alphas) * min(alphas))    # an anisotropic lobe as the one of equal peak
        theta_half = math.atan(alpha * 0.6436)
        roughness = round(max(0.001, min(1.0, math.sqrt(alpha))), 5)    # Standard Surface squares it

        mirror = [max(0.0, sum(rgb[c * plane + row * width] for row in range(height)) / height)
                  for c in range(channels)]    # each channel down column s.x = 0, the mirror
        tint = [round(m / max(max(mirror), 1e-9), 5) for m in mirror]
        painted = uid.startswith("satin_") and min(tint) < 0.8    # a pearl film's colour, on satin materials only
        metal = cls.infer_metal(uid, description, colour)
        values = {
            "color": [round(0.75 * t, 5) for t in tint] if painted else colour,
            "roughness": roughness,
            "metalness": 1.0 if metal else 0.0,
        }
        if painted:
            values["specularColor"] = tint
            base = ("Base colour %s = 0.75 x the colour it reflects at the mirror direction, "
                    "which is also its specular colour; its mean reflectance at normal "
                    "incidence is %s" % (values["color"], colour))
        else:
            base = "Base colour = mean reflectance per channel at normal incidence %s" % colour
        note = (
            "%s\n\nMeasured by EPFL RGL (CC0). %s; specular "
            "roughness %.4f = the square root of GGX alpha %.4f, from the "
            "measured NDF half-width (%.1f degrees). Metalness %s was "
            "inferred from the material's name and description - the "
            "measurement itself does not state it."
            % (description, base, roughness, alpha, math.degrees(theta_half),
               "1" if metal else "0")
        )
        return values, note


def _find_mtlx(root):
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if f.lower().endswith(".mtlx"):
                return os.path.join(dirpath, f)
    return None


RANGED_BLOCK = 1 << 16


class RangedFile:
    """A seekable, read-only, block-cached file over `get_range(start, end) -> bytes`."""

    def __init__(self, size: int, get_range):
        self.size = int(size)
        self._get = get_range
        self._blocks = {}
        self._pos = 0

    def copy(self) -> "RangedFile":
        """Its own reader over the same bytes: the blocks fetched so far and its own position."""
        twin = RangedFile(self.size, self._get)
        twin._blocks = dict(self._blocks)
        return twin

    def seed_tail(self, tail: bytes) -> None:
        """Cache the bytes already read from the end - every block, when the tail is the whole file."""
        if len(tail) == self.size:
            for n in range(0, self.size, RANGED_BLOCK):
                self._blocks[n // RANGED_BLOCK] = tail[n:n + RANGED_BLOCK]
            return
        last = (self.size - 1) // RANGED_BLOCK
        self._blocks[last] = tail[-(self.size - last * RANGED_BLOCK):]

    def prefetch(self, start: int, end: int, on_bytes=None) -> None:
        """The blocks under start..end in ONE request; on_bytes streams it so a UI can process events."""
        first, last = start // RANGED_BLOCK, min(end, self.size - 1) // RANGED_BLOCK
        missing = [i for i in range(first, last + 1) if i not in self._blocks]
        if not missing:
            return
        lo = missing[0] * RANGED_BLOCK
        hi = min(self.size, (missing[-1] + 1) * RANGED_BLOCK) - 1
        data = self._get(lo, hi) if on_bytes is None else self._get(lo, hi, on_bytes)
        for n in range(0, len(data), RANGED_BLOCK):
            self._blocks[(lo + n) // RANGED_BLOCK] = data[n:n + RANGED_BLOCK]

    def forget(self, start: int, end: int) -> None:
        """Drop the cached blocks lying wholly inside start..end; a block shared at an edge stays."""
        for index in range(-(-start // RANGED_BLOCK), (end + 1) // RANGED_BLOCK):
            self._blocks.pop(index, None)

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        self._pos = (offset if whence == 0
                     else self._pos + offset if whence == 1
                     else self.size + offset)
        return self._pos

    def tell(self):
        return self._pos

    def _block(self, index: int) -> bytes:
        if index not in self._blocks:
            start = index * RANGED_BLOCK
            end = min(self.size, start + RANGED_BLOCK) - 1
            self._blocks[index] = self._get(start, end)
        return self._blocks[index]

    def read(self, n=-1) -> bytes:
        if n < 0:
            n = self.size - self._pos
        out = []
        while n > 0 and self._pos < self.size:
            index, at = divmod(self._pos, RANGED_BLOCK)
            chunk = self._block(index)[at:at + n]
            if not chunk:
                break
            out.append(chunk)
            self._pos += len(chunk)
            n -= len(chunk)
        return b"".join(out)


END_OF_ARCHIVE = b"PK\x05\x06"


def remote_size(url: str) -> int:
    """A ranged object's whole size, from the Content-Range of a request for its first byte."""
    with _request(url, {"Range": "bytes=0-0"}) as resp:
        found = re.search(r"/(\d+)\s*$", str(resp.headers.get("Content-Range") or ""))
    if not found:
        raise ValueError("no size in the answer for " + url)
    return int(found.group(1))


def open_remote_zip(parts):
    """(ZipFile, RangedFile) over an archive published in parts [(url, size)]. ▸r/simready-release"""
    starts, total = [], 0
    for _url, size in parts:
        starts.append(total)
        total += int(size)
    get_range = spanned_reader(parts)
    tail = get_range(max(0, total - RANGED_BLOCK), total - 1)    # an explicit range: a suffix range returns HTTP 501
    remote = RangedFile(total, get_range)
    remote.seed_tail(tail)
    at = tail.rfind(END_OF_ARCHIVE)
    if at < 0 or len(tail) - at < 22:
        raise zipfile.BadZipFile("no end-of-archive record in the last block")
    disk, cd_disk, _here, _all, _size, cd_offset = struct.unpack(
        "<HHHHII", tail[at + 4:at + 20])
    last = len(parts) - 1
    if 0xFFFF in (disk, cd_disk) or cd_offset == 0xFFFFFFFF:
        if last:
            raise zipfile.BadZipFile("a split ZIP64 archive")
    elif (disk, cd_disk) != (last, last):
        raise zipfile.BadZipFile("its directory is not in its last part")
    else:
        remote.prefetch(starts[last] + cd_offset, total - 1)    # the whole directory, one request
    bundle = zipfile.ZipFile(remote)
    for info in bundle.infolist():    # zipfile counts every entry from the last part
        info.header_offset += starts[info.volume] - starts[last]
    if last:
        end = starts[last] + cd_offset
        for info in sorted(bundle.infolist(), key=lambda i: i.header_offset, reverse=True):
            if hasattr(info, "_end_offset"):    # zipfile's overlap check, set to the next member ▸r/simready-release
                info._end_offset = end
            end = info.header_offset
    return bundle, remote


def member_share(before: int, size: int, read: int, span: int) -> float:
    """`before` plus the bytes of a `size` member that `read` of its `span` covers, at most `size`."""
    return before + size * min(1.0, read / span) if span else before


def _member_range(info) -> tuple:
    """The first and last byte of a zip member in its archive, its own header included."""
    start = info.header_offset
    return start, start + 30 + len(info.filename.encode()) + 1024 + info.compress_size    # 1024: the extra field


def prefetch_members(bundle, names, progress=None) -> None:
    """Fetch those of `names` a ranged bundle holds, so reading them later makes no request."""
    held = set(bundle.namelist())
    infos = [bundle.getinfo(name) for name in dict.fromkeys(names) if name in held]
    total, done = max(1, sum(info.compress_size for info in infos)), 0
    for info in infos:
        on_bytes = None if progress is None else (
            lambda read, span, before=done, size=info.compress_size:
            progress(member_share(before, size, read, span) / total))
        if on_bytes is not None:
            on_bytes(0, 0)    # a stop is read before each request
        bundle.fp.prefetch(*_member_range(info), on_bytes)
        done += info.compress_size


def extract_member(bundle, remote, name: str, target: str, on_bytes=None) -> None:
    """One member into `target`: fetched in one streamed request, written a piece at a time."""
    info = bundle.getinfo(name)
    start, end = _member_range(info)
    remote.prefetch(start, end, on_bytes)
    try:
        with bundle.open(info) as source, open(target, "wb") as handle:    # zipfile checks its CRC
            shutil.copyfileobj(source, handle)
    finally:
        remote.forget(start, end)    # the file holds the member now


class AmazeSource(MatxSource):
    """The Amaze store: every entry of every `.amazepkg` one tile, its folder the category."""

    name = "Amaze"
    licence = ""
    kind = "amazepkg"
    PACKAGES_ROOT = "packages"    # the store's folder whose subfolders are the categories

    def __init__(self):
        self._lock = threading.Lock()    # the reader caches are shared with worker threads
        self.refresh()    # declares every cache; add new ones there

    def _package_files(self) -> list:
        """(category, filename, url) of each `packages/<category>/<file>.amazepkg` in the store."""
        rows = []
        for path in store_files(self.PACKAGES_ROOT):
            parts = path.split("/")
            if len(parts) == 3 and parts[2].endswith(".amazepkg"):
                rows.append((parts[1], parts[2], store_url(path)))
        return rows

    def _open_package(self, url: str):
        """A zipfile over ranged reads of the hosted package, cached until Refresh - one per url."""
        with self._lock:
            bundles, remotes = self._bundles, self._remotes
            bundle = bundles.get(url)
        if bundle is None:    # the network runs outside the lock; the first to finish is kept
            checked = _checked_url(url)
            with _request(checked, headers={"Range": "bytes=-%d" % RANGED_BLOCK}) as response:
                tail = response.read()    # a package smaller than the range comes whole
                spread = str(response.headers.get("Content-Range") or "")
            size = int(spread.rsplit("/", 1)[-1]) if "/" in spread else len(tail)
            remote = RangedFile(size, ranged_reader(checked))
            remote.seed_tail(tail)
            bundle = zipfile.ZipFile(remote)
            with self._lock:
                if url not in bundles:
                    bundles[url], remotes[url] = bundle, remote
                bundle = bundles[url]
        return bundle

    def import_reader(self, url: str):
        """A separate reader over one package, so no worker's block download can delay the caller."""
        shared = self._open_package(url)
        with self._lock:
            remote = (self._remotes.get(url)
                      if self._bundles.get(url) is shared else None)
        if remote is None:
            return shared    # no RangedFile behind it to copy
        return zipfile.ZipFile(remote.copy())

    def _manifest(self, url: str) -> dict:
        if url not in self._manifests:
            from amaze.core import packages
            self._manifests[url] = packages.manifest_from(    # PackageError on a newer format, as for a local file
                self._open_package(url), url)
        return self._manifests[url]

    def refresh(self):
        with self._lock:    # reset together, so no reader mixes a new cache with an old one
            self._paths = None
            self._manifests = {}
            self._bundles = {}
            self._remotes = {}    # url -> the RangedFile under each bundle, which import_reader copies

    def list_materials(self, search="", offset=0, limit=60) -> list:
        if self._paths is None:
            self._paths = self._package_files()
        from amaze.core import packages
        rows, failed = [], []
        for folder, filename, url in self._paths:
            try:
                entries = self._manifest(url).get("entries", ())
            except Exception as exc:                      # noqa: BLE001
                debug.event("online", "package manifest unreadable",
                            url=url, error=str(exc))
                if not isinstance(exc, packages.PackageTooNew):    # that one no listing here can read
                    failed.append(filename)
                continue
            for n, entry in enumerate(entries):
                record = entry.get("record") or {}
                title = str(record.get("name")
                            or entry.get("name") or "")
                if search and search.lower() not in title.lower():
                    continue
                payload = {"package": url, "entry": entry,
                           "section": str(entry.get("section") or "")}
                colors = [str(c.get("hex") or "")
                          for c in (record.get("colors") or ())
                          if isinstance(c, dict)]
                if colors:
                    payload["colors"] = colors
                files = entry.get("files") or {}
                thumb = files.get("tile_icon") or files.get("thumbnail")    # the CHOSEN icon before the render, the same order as in every local section
                if thumb:
                    payload["thumb_member"] = thumb
                rows.append(MatxRecord(
                    source=self.name,
                    uid="%s/%s#%s" % (folder, filename,
                                      entry.get("id") or n),
                    title=title,
                    category=self._cat(folder),
                    kind="amazepkg",
                    payload=payload))
        if failed:    # a short list must not replace a whole one in the catalogue cache
            raise RuntimeError("could not read the store package%s %s"
                               % ("" if len(failed) == 1 else "s", ", ".join(failed)))
        return rows[offset:offset + limit]

    def read_thumb_to(self, record, path: str) -> None:
        """One tile's thumbnail member into `path` - a single ranged member read."""
        member = str(record.payload.get("thumb_member") or "")
        if not member:
            raise ValueError("no thumbnail member for " + record.title)
        bundle = self._open_package(record.payload["package"])
        write_preview(path, bundle.read(member))


class SimReadySource(MatxSource):
    """NVIDIA's SimReady materials: a release zip per category, each .usda a tile. ▸r/simready-release"""

    name = "SimReady"
    licence = "MIT-0 (MIT No Attribution)"    # quoted from the release's own LICENSE.md
    RELEASE = ("https://api.github.com/repos/NVIDIA-Omniverse/"
               "PhysicalAI-SimReady-Materials/releases/latest")
    HOME = "https://github.com/NVIDIA-Omniverse/PhysicalAI-SimReady-Materials"
    PREVIEWS = store_url("previews/simready-previews.zip")    # Amaze's renders ▸r/simready-release
    BASE_CLASS = "open_pbr_uber_base_class.usda"
    MATERIAL = re.compile(r"Materials/([^/]+)/([^/]+)\.usda")
    PART = re.compile(r"(.+)\.(zip|z\d\d)")

    def __init__(self):
        self.refresh()

    def refresh(self):
        self._names = {}    # archive parts ((url, size), ...) -> [(folder, name)], kept on success
        super().refresh()

    def remember(self, records) -> None:
        """Reuse an archive's last listing while its parts are unchanged. ▸r/simready-release"""
        names = {}
        for record in records:
            payload = record.payload if isinstance(record.payload, dict) else {}
            parts = tuple(tuple(part) for part in payload.get("parts") or ())
            folder, _, name = str(record.uid).partition("/")
            if parts and name:
                names.setdefault(parts, []).append((folder, name))
        self._names.update(names)

    def page_url(self, record) -> str:
        return self.HOME    # no per-material page

    def picks_resolution(self, record) -> bool:
        return False    # one texture set per material

    @classmethod
    def _archives(cls, release) -> dict:
        """category -> its parts [(url, size)]: `.z01`... first, the `.zip` last."""
        found = {}
        for asset in release.get("assets") or ():
            part = cls.PART.fullmatch(str(asset.get("name") or ""))
            if part:
                found.setdefault(part.group(1), []).append(
                    (part.group(2) == "zip", part.group(2),
                     str(asset.get("browser_download_url") or ""),
                     int(asset.get("size") or 0)))
        return {category: [(url, size) for _last, _n, url, size in sorted(parts)]
                for category, parts in found.items()}

    def _release_materials(self) -> list:
        """(category, name, parts) for every material of the latest release."""
        rows, failed = [], []
        for category, parts in sorted(self._archives(get_json(self.RELEASE)).items()):
            key = tuple(parts)    # url AND size: a re-uploaded part keeps its url
            names = self._names.get(key)
            if names is None:
                try:
                    bundle, _remote = open_remote_zip(parts)
                except Exception as exc:                      # noqa: BLE001
                    debug.event("online", "SimReady archive unreadable",
                                category=category, error=str(exc))
                    failed.append(category)
                    continue
                names = [m.groups() for m in map(self.MATERIAL.fullmatch,
                                                 bundle.namelist()) if m]
                self._names[key] = names
            rows.extend((folder, name, parts) for folder, name in names)
        if failed:    # a short list must not replace a whole one in the catalogue cache
            raise RuntimeError("could not read the SimReady %s archive%s"
                               % (", ".join(failed), "" if len(failed) == 1 else "s"))
        return rows

    def list_materials(self, search="", offset=0, limit=60):
        out = []
        for folder, name, parts in self._release_materials():
            title = name.replace("_", " ")
            if search and search.lower() not in title.lower():
                continue
            out.append(MatxRecord(
                source=self.name, uid="%s/%s" % (folder, name), title=title,
                author="NVIDIA", category=self._cat(folder), licence=self.licence,
                kind="package",
                payload={"parts": [list(part) for part in parts],
                         "member": "Materials/%s/%s.usda" % (folder, name)}))
        return self.with_previews(out)[offset:offset + limit]

    @staticmethod
    def _extract(bundle, remote, name: str, dest_dir: str, on_bytes=None) -> str:
        target = hostos.contained_join(dest_dir, *name.split("/"))    # member names come from the network, `/`-separated whatever the OS
        if name not in bundle.NameToInfo:
            raise RuntimeError("%s is not in the SimReady archive" % name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        extract_member(bundle, remote, name, target, on_bytes)
        return target

    def fetch(self, record, resolution, dest_dir, progress=None):
        parts = [tuple(part) for part in record.payload.get("parts") or ()]
        member = str(record.payload.get("member") or "")
        if not parts or not self.MATERIAL.fullmatch(member):
            raise RuntimeError("no archive is known for " + record.title)
        bundle, remote = open_remote_zip(parts)
        usda = self._extract(bundle, remote, member, dest_dir)
        self._extract(bundle, remote, self.BASE_CLASS, dest_dir)    # extracted at NVIDIA's relative path
        made = conversion.convert_one(conversion.MATERIAL_FILE, conversion.Item(
            usda, conversion.USD, record.title), conversion.MTLX, {})
        folder, held = posixpath.dirname(member), set(bundle.namelist())
        textures, unsafe = [], []
        for ref in made.textures:
            name = posixpath.normpath(posixpath.join(folder, ref.replace("\\", "/")))
            try:
                hostos.contained_join(dest_dir, name)
            except hostos.PathOutsideBase:
                unsafe.append(ref)
                continue
            if name in held:    # a texture missing from the archive is skipped here
                textures.append(name)
        report_unsafe("texture", unsafe)
        from amaze.core import packages
        if sum(bundle.getinfo(name).file_size for name in textures) > packages.MAX_UNPACKED_BYTES:
            raise DownloadTooLarge(packages.MAX_UNPACKED_BYTES)    # before a byte of it is read
        total = sum(bundle.getinfo(name).compress_size for name in textures) or 1
        done = 0
        for name in textures:
            size = bundle.getinfo(name).compress_size

            def on_bytes(read, span, before=done, size=size):
                if progress:
                    progress(min(1.0, member_share(before, size, read, span) / total))
            self._extract(bundle, remote, name, dest_dir, on_bytes)
            done += size
        if made.unread:
            debug.event("online", "SimReady inputs not translated",
                        material=record.title, inputs=made.unread)
            debug.note(
                "left %d input%s of %s at the default value: %s. The material "
                "was built, but may not look exactly like the original."
                % (len(made.unread), "" if len(made.unread) == 1 else "s",
                   record.title, "; ".join(made.unread)))
        if not record.tags:
            record.tags = made.labels    # the material's own labels become the library asset's tags
        if progress:
            progress(1.0)
        return {"mtlx": made.path}


SOURCES = (PolyHavenSource, SimReadySource, PhysicallyBasedSource,    # the Online tabs' order
           RGLSource, AmazeSource)    # GPUOpenSource is not offered: its site refuses every request


def all_sources():
    return [cls() for cls in SOURCES]
