"""Pinned local gallery-dl metadata adapter. Never starts the CLI or imports its user site."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pickletools
import re
import sqlite3
import sys
import time

from .daily import digest


def paths():
    return (Path(os.environ["APPDATA"]) / "Python/Python313/site-packages/gallery_dl",
            Path(sys.prefix) / "Lib/site-packages")


def inventory():
    gallery, packages = paths()
    roots = {"gallery_dl": gallery, **{n: packages / n for n in (
        "requests", "urllib3", "idna", "certifi", "charset_normalizer", "colorama")}}
    files = {}
    for name, root in roots.items():
        if root.is_symlink() or root.resolve(strict=True) != root:
            raise RuntimeError("changed_dependency")
        for file in root.rglob("*"):
            if file.is_symlink() or getattr(file.lstat(), "st_file_attributes", 0) & 0x400:
                raise RuntimeError("linked_dependency")
            if file.suffix.lower() in (".py", ".pyd", ".dll", ".pem", ".pth") or (
                    file.suffix == ".pyc" and file.parent.name != "__pycache__"):
                files[name + "/" + file.relative_to(root).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
    system = Path(sys.base_prefix) / "Lib/site-packages"
    cfg = Path(sys.prefix) / "pyvenv.cfg"
    if (not sys.flags.no_user_site or system in map(Path, sys.path)
            or "include-system-site-packages = false" not in cfg.read_text(encoding="utf-8").lower()):
        raise RuntimeError("system_site_not_isolated")
    files["runtime/pyvenv.cfg"] = hashlib.sha256(cfg.read_bytes()).hexdigest()
    for folder in {packages, Path(sys.base_prefix)/"Lib",
                   Path(sys.executable).parent, Path(sys.base_prefix)}:
        for pattern in ("*.pth", "*customize.*", "*._pth"):
            for path in folder.glob(pattern):
                if path.name != "coloredlogs.pth" or folder != packages:
                    raise RuntimeError("unreviewed_python_startup")
                files["startup/" + path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    for f in [Path(sys.executable), Path(sys.base_prefix) / ("python%d%d.dll" % sys.version_info[:2])]:
        files["runtime/" + f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    return files


def read_refresh():
    """Read only the gallery-dl Pixiv credential. Never unpickle executable input."""
    path = Path(os.environ["APPDATA"]) / "gallery-dl/cache.sqlite3"
    if path.resolve(strict=True) != path or path.is_symlink():
        raise RuntimeError("credential_store_changed")
    conn = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=1)
    try:
        result = conn.execute("SELECT value FROM data WHERE key=? AND (expires=0 OR expires>?)",
            ("gallery_dl.extractor.pixiv._refresh_token_cache-None", int(time.time()))).fetchone()
    finally:
        conn.close()
    if not result or not isinstance(result[0], bytes) or len(result[0]) > 2048:
        raise RuntimeError("credential_unavailable")
    tokens = list(pickletools.genops(result[0]))
    if [t[0].name for t in tokens] != ["PROTO","FRAME","SHORT_BINUNICODE","MEMOIZE","STOP"]:
        raise RuntimeError("credential_format")
    return tokens[2][1]


class ChannelError(Exception):
    def __init__(self, reason, delay=0):
        super().__init__(reason)
        self.reason = reason
        self.delay = delay


def checked_proxy(endpoint):
    """Use the recorded Windows loopback route only while it is still selected.

    Do not inherit environment proxies, netrc, trust stores or redirects. Never
    quietly fall back to direct or to a new system proxy on a configuration change.
    """
    if endpoint is None:
        return None
    if (not isinstance(endpoint, str) or
            not re.fullmatch(r"http://127[.]0[.]0[.]1:[1-9][0-9]{0,4}", endpoint)
            or int(endpoint.rsplit(":", 1)[-1]) > 65535):
        raise ChannelError("provider_identity")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as key:
            if (winreg.QueryValueEx(key, "ProxyEnable")[0] != 1 or
                    winreg.QueryValueEx(key, "ProxyServer")[0] != endpoint.removeprefix("http://")):
                raise ChannelError("provider_identity")
            try:
                if winreg.QueryValueEx(key, "AutoConfigURL")[0]:
                    raise ChannelError("provider_identity")
            except FileNotFoundError:
                pass
    except (ImportError, OSError):
        raise ChannelError("provider_identity") from None
    return endpoint


class Gallery:
    """Use the installed 1.32.1 work extractor's authenticated detail method.

    No default config, image URL request, browser cookies, fallback, redirects,
    unregistered proxy, web search, download or retry. One persistent login.
    """
    origin = "gallery-dl"

    def __init__(self, policy):
        if (policy.get("owner_existing_token") is not True or policy.get("rotation") is not False or
                policy.get("policy") != "v276" or digest(inventory()) != policy["dependencies"] or
                os.getenv("PYTHONPATH") or not sys.flags.no_user_site or os.getenv("COLOREDLOGS_AUTO_INSTALL")):
            raise ChannelError("provider_identity")
        gallery, packages = paths()
        if "gallery_dl" not in sys.modules:
            spec = importlib.util.spec_from_file_location("gallery_dl", gallery / "__init__.py",
                                                        submodule_search_locations=[str(gallery)])
            module = importlib.util.module_from_spec(spec)
            sys.modules["gallery_dl"] = module
            spec.loader.exec_module(module)
        import gallery_dl
        from gallery_dl.extractor.pixiv import PixivWorkExtractor
        import requests
        if gallery_dl.__version__ != "1.32.1":
            raise ChannelError("provider_version")
        for name, module in tuple(sys.modules.items()):
            top = name.partition(".")[0]
            file = getattr(module, "__file__", None)
            if not file or top not in {"gallery_dl", "requests", "urllib3", "idna", "certifi", "charset_normalizer"}:
                continue
            p = Path(file).resolve()
            roots = [gallery] if top == "gallery_dl" else [packages / t for t in ("requests", "urllib3", "idna", "certifi", "charset_normalizer")]
            if not any(p.is_relative_to(root) for root in roots):
                raise ChannelError("provider_import")
        self.proxy = checked_proxy(policy.get("system_proxy"))
        self.allowed = None
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.proxies.clear()
        if self.proxy:
            self.session.proxies["https"] = self.proxy
        self.extractor = PixivWorkExtractor
        self.login_cache = None
        self.refresh = read_refresh()
        self.last = 0
        self.calls = []
        self.started = 0
        self.detail = None

    def close(self):
        self.session.close()
        self.refresh = self.login_cache = None

    def _auth_cache(self, function, *args, **kwargs):
        if function.__name__ == "_login_impl":
            if not self.login_cache or time.monotonic() - self.started > 3000:
                self.login_cache = function(*args)
                self.started = time.monotonic()
            return self.login_cache
        raise ChannelError("unexpected_auth_operation")

    def _request(self, url, method="GET", **kwargs):
        from email.utils import parsedate_to_datetime
        auth = url == "https://oauth.secure.pixiv.net/auth/token" and method == "POST"
        detail = (url == "https://app-api.pixiv.net/v1/illust/detail" and method == "GET"
                  and kwargs.get("params") == {"illust_id": self.detail})
        kind = "login" if auth else "metadata"
        if not (auth or detail) or any(x["kind"] == kind for x in self.calls):
            raise ChannelError("unexpected_route")
        wait = self.last + 2.05 - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        checked_proxy(self.proxy)
        if self.allowed is not None and not self.allowed():
            raise ChannelError("paused", 60)
        self.last = time.monotonic()
        event = {"kind": kind, "utc": time.time(), "status": None}
        self.calls.append(event)
        if auth:
            self.session.headers.pop("Authorization", None)
        from requests import RequestException
        try:
            response = self.session.request(method, url, params=kwargs.get("params"), data=kwargs.get("data"),
                headers=kwargs.get("headers"), allow_redirects=False, timeout=(6, 18), verify=True)
        except RequestException as exc:
            event["error"] = type(exc).__name__
            raise ChannelError("transport", 180) from None
        event["status"] = code = response.status_code
        if code == 429 or (code >= 400 and "rate limit" in response.text.lower()):
            retry = response.headers.get("Retry-After", "300")
            try:
                seconds = int(retry) if retry.isdigit() else int(parsedate_to_datetime(retry).timestamp()-time.time())+1
            except Exception:
                seconds = 300
            raise ChannelError("rate_limited", max(seconds, 300))
        if code >= 500:
            raise ChannelError("transport", 120)
        if code == 401 or (auth and code != 200):
            raise ChannelError("authentication")
        if code == 403:
            raise ChannelError("private")
        if code in (404, 410):
            raise ChannelError("remote_unavailable")
        if code != 200 or len(response.content) > 4_000_000:
            raise ChannelError("provider_response", 300)
        if not auth and "error" in response.json():
            raise ChannelError("rate_limited" if "rate limit" in response.text.lower()
                               else "provider_response", 300)
        return response

    def fetch(self, work, *, allowed=None):
        self.allowed = allowed
        try:
            return self._fetch(work)
        finally:
            self.allowed = None

    def _fetch(self, work):
        if not re.fullmatch(r"[1-9][0-9]{5,11}", work):
            raise ChannelError("work_not_authorized")
        self.calls = []
        self.detail = work
        extractor = self.extractor.from_url("https://www.pixiv.net/artworks/" + work)
        extractor.session = self.session
        extractor.cache = self._auth_cache
        extractor.request = self._request
        options = {"refresh-token": self.refresh, "retries": 0, "proxy-env": False,
                   "sanity": False, "related": False, "tags": "original"}
        extractor.config = options.get
        extractor.initialize()
        # This method requests precisely one work; never iterate image downloads.
        art = extractor.api.illust_detail(work)
        if str(art.get("id")) != work:
            raise ChannelError("identity_mismatch")
        author = art.get("user") or {}
        count = art.get("page_count")
        if (not author.get("id") or art.get("visible") is False or art.get("is_muted")
                or any("limit_" in str(x) for x in (art.get("meta_single_page") or {}).values())):
            raise ChannelError("private")
        if (type(count) is not int or not 1 <= count <= 1000 or
                (count > 1 and len(art.get("meta_pages", [])) != count)):
            raise ChannelError("page_mismatch")
        return [dict(id=art["id"], num=i, page_count=count, category="pixiv", title=art.get("title"),
                     width=art.get("width") if i==0 else None, height=art.get("height") if i==0 else None,
                     user={k: author.get(k) for k in ("name", "id", "account")},
                     tags=[{k:t.get(k) for k in ("name","translated_name") if k in t}
                           for t in art.get("tags", []) if t.get("name")])
                for i in range(count)]
