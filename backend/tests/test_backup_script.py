"""Script de sauvegarde (#25, ADR-0027) : extraction d'archive sûre, sans base ni stockage."""

import importlib.util
import io
import tarfile
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "backup" / "jini_backup.py"


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("jini_backup", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _archive(path: Path, members: list[tarfile.TarInfo]) -> Path:
    with tarfile.open(path, "w") as tar:
        for member in members:
            data = b"x" if member.isfile() else None
            if data is not None:
                member.size = len(data)
            tar.addfile(member, io.BytesIO(data) if data is not None else None)
    return path


def _file(name: str) -> tarfile.TarInfo:
    return tarfile.TarInfo(name)


def _link(name: str, target: str) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = tarfile.SYMTYPE
    info.linkname = target
    return info


def test_regular_backup_is_extracted(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "ok.tar", [_file("jini-backup/manifest.json")])
    destination = tmp_path / "out"
    destination.mkdir()
    _script().extract(archive, destination)
    assert (destination / "jini-backup" / "manifest.json").read_bytes() == b"x"


@pytest.mark.parametrize(
    "member",
    [
        _file("../evil.txt"),
        _file("jini-backup/../../evil.txt"),
        _file("/etc/evil.txt"),
        _file("ailleurs/manifest.json"),
        _link("jini-backup/lien", "/etc/passwd"),
    ],
    ids=["remontee", "remontee-interne", "absolu", "hors-dossier", "lien-symbolique"],
)
def test_trapped_archive_is_refused(tmp_path: Path, member: tarfile.TarInfo) -> None:
    archive = _archive(tmp_path / "piege.tar", [member])
    destination = tmp_path / "out"
    destination.mkdir()
    with pytest.raises(RuntimeError, match="Membre refusé"):
        _script().extract(archive, destination)
    assert not (tmp_path / "evil.txt").exists()
