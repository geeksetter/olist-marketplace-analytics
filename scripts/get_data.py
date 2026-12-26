"""Download and verify the seven CSV inputs listed in the Olist v2 manifest."""
import argparse
import hashlib
import json
from pathlib import Path
import ssl
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile, BadZipFile

import certifi

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
MANIFEST = json.loads((ROOT / "docs/source_manifest.json").read_text())


def verified(path, spec):
    if not path.is_file() or path.stat().st_size != spec["bytes"]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == spec["sha256"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local ZIP from Kaggle")
    args = parser.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    missing = []
    for name, spec in MANIFEST["files"].items():
        target = RAW / name
        if not target.exists():
            missing.append(name)
        elif not verified(target, spec):
            raise SystemExit(f"Файл отличается от версии 2. Проверьте его вручную: {target}")
    if not missing:
        print("Проверены все 7 CSV Olist v2.")
        return
    try:
        with tempfile.TemporaryDirectory(dir=RAW) as temp:
            folder = Path(temp)
            archive = args.archive or (folder / "olist.zip")
            if not args.archive:
                print("Загрузка архива Kaggle (~43 МБ)…", flush=True)
                context = ssl.create_default_context(cafile=certifi.where())
                with urlopen(MANIFEST["download_url"], timeout=180, context=context) as response, archive.open("wb") as out:
                    while block := response.read(1024 * 512):
                        out.write(block)
            with ZipFile(archive) as source:
                for name in missing:
                    path = folder / name
                    spec = MANIFEST["files"][name]
                    if source.getinfo(name).file_size != spec["bytes"]:
                        raise ValueError(f"Другая версия файла {name}")
                    path.write_bytes(source.read(name))
                    if not verified(path, spec):
                        raise ValueError(f"SHA-256 не совпадает для {name}")
            for name in missing:
                (folder / name).rename(RAW / name)
    except (OSError, KeyError, BadZipFile, ValueError, EOFError) as error:
        raise SystemExit(f"Ошибка загрузки Olist ({type(error).__name__}). Скачайте ZIP версии 2 "
                         f"с {MANIFEST['source_url']} и запустите python scripts/get_data.py --archive путь/к/файлу.zip") from error
    print("Семь CSV Olist v2 готовы. Размер и SHA-256 проверены.")


if __name__ == "__main__":
    main()
