"""Téléchargements vérifiés : HTTPS, liste blanche de domaines, redirections contrôlées, taille + SHA-256,
fichier temporaire unique et remplacement atomique."""
from __future__ import annotations

import hashlib
import ipaddress
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterable, Optional, Sequence, Tuple

from . import __version__

FALLBACK_ALLOWED_DOMAINS: Tuple[str, ...] = (
    "huggingface.co",
    "cdn-lfs.huggingface.co",
    "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs-eu-1.huggingface.co",
    "cas-bridge.xethub.hf.co",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)


class IntegrityError(Exception):
    pass


def default_allowed_domains() -> Tuple[str, ...]:
    """Domaines autorisés lus depuis manifests/components.json (repli sur la liste de secours)."""
    try:
        from .core import load_components
        doms = load_components().get("allowed_download_domains")
        if isinstance(doms, list) and doms:
            return tuple(str(d).lower().strip(".") for d in doms)
    except Exception:
        pass
    return FALLBACK_ALLOWED_DOMAINS


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _domain_matches(host: str, allowed: Iterable[str]) -> bool:
    h = host.lower().strip(".")
    for dom in allowed:
        d = dom.lower().strip(".")
        if h == d or h.endswith("." + d):
            return True
    return False


def validate_download_url(url: str, allowed_domains: Optional[Sequence[str]] = None, *,
                          allow_loopback: bool = True, forbid_http: bool = False) -> urllib.parse.SplitResult:
    """Vérifie schéma, absence d'identifiants et liste blanche de domaines. Lève ValueError en cas de refus."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if u.scheme not in ("https", "http") or not host:
        raise ValueError(f"URL invalide : {url}")
    if u.username or u.password:
        raise ValueError(f"URL refusée (identifiants interdits dans l'adresse) : {url}")
    loop = _is_loopback(host)
    if u.scheme != "https":
        if forbid_http or not (allow_loopback and loop):
            raise ValueError(f"URL refusée (HTTPS obligatoire) : {url}")
        return u
    if loop and allow_loopback:
        return u
    doms = default_allowed_domains() if allowed_domains is None else tuple(allowed_domains)
    if doms and not _domain_matches(host, doms):
        raise ValueError(f"domaine non autorisé ({host}) : autorisés = {', '.join(doms)}")
    return u


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Contrôle chaque cible de redirection (interdit la rétrogradation HTTPS → HTTP et les domaines hors liste)."""

    def __init__(self, allowed_domains: Sequence[str], allow_loopback: bool, forbid_http: bool):
        super().__init__()
        self._allowed = tuple(allowed_domains)
        self._allow_loopback = allow_loopback
        self._forbid_http = forbid_http

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        validate_download_url(target, self._allowed, allow_loopback=self._allow_loopback,
                              forbid_http=self._forbid_http)
        return super().redirect_request(req, fp, code, msg, headers, target)


def verified_download(url: str, dest: Path, sha256: str, size: Optional[int] = None,
                      tmp_dir: Optional[Path] = None, retries: int = 2, timeout: int = 60,
                      allowed_domains: Optional[Sequence[str]] = None) -> Path:
    """Télécharge `url` vers `dest` seulement si le domaine et l'empreinte correspondent.
    Ne laisse jamais de fichier partiel."""
    doms = default_allowed_domains() if allowed_domains is None else tuple(allowed_domains)
    parsed = validate_download_url(url, doms, allow_loopback=True, forbid_http=False)
    initial_loop = _is_loopback((parsed.hostname or "").lower())
    opener = urllib.request.build_opener(
        _SafeRedirectHandler(doms, allow_loopback=initial_loop, forbid_http=not initial_loop))
    dest.parent.mkdir(parents=True, exist_ok=True)
    work = tmp_dir or dest.parent
    work.mkdir(parents=True, exist_ok=True)
    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        tmp = work / f".{dest.name}.{os.getpid()}.{attempt}.part"
        try:
            h = hashlib.sha256()
            got = 0
            req = urllib.request.Request(url, headers={"User-Agent": f"video-kit/{__version__}"})
            with opener.open(req, timeout=timeout) as resp, open(tmp, "wb") as out:
                while True:
                    block = resp.read(1 << 20)
                    if not block:
                        break
                    out.write(block)
                    h.update(block)
                    got += len(block)
            if size is not None and got != size:
                raise IntegrityError(f"taille inattendue pour {dest.name} : {got} octets au lieu de {size}")
            digest = h.hexdigest()
            if digest != sha256.lower():
                raise IntegrityError(f"empreinte SHA-256 invalide pour {dest.name} : {digest} au lieu de {sha256}")
            os.replace(tmp, dest)
            return dest
        except (IntegrityError, ValueError):
            _unlink(tmp)
            raise  # politique ou corruption : arrêt immédiat sans réessayer
        except Exception as exc:  # réseau : on réessaie
            _unlink(tmp)
            last_exc = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise ConnectionError(f"échec du téléchargement de {url} : {last_exc}")


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass
