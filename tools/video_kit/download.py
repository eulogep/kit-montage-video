"""Téléchargements vérifiés : fichier temporaire unique, taille + SHA-256, remplacement atomique."""
from __future__ import annotations

import hashlib
import os
import time
import urllib.request
from pathlib import Path
from typing import Optional

from . import __version__


class IntegrityError(Exception):
    pass


def verified_download(url: str, dest: Path, sha256: str, size: Optional[int] = None,
                      tmp_dir: Optional[Path] = None, retries: int = 2, timeout: int = 60) -> Path:
    """Télécharge `url` vers `dest` seulement si l'empreinte correspond. Ne laisse jamais de fichier partiel."""
    if not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        raise ValueError(f"URL refusée (HTTPS obligatoire) : {url}")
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
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as out:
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
        except IntegrityError:
            _unlink(tmp)
            raise  # un fichier corrompu ne s'arrange pas en réessayant : arrêt immédiat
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
