"""
File-based history storage for Sketch Studio v3.
Atomic folder saves, listing, reads, and deletion.
Supports v3 metadata keys (style, palette, canvas, resolution_tier, batch_id).
"""

import json
import os
import re
import shutil
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

KEY_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}/[0-9a-f]{32}$")


def safe_record_dir(base_dir, record_key):
    if not KEY_PATTERN.fullmatch(str(record_key)):
        raise ValueError("Invalid history record ID.")
    base = Path(base_dir).resolve()
    date, identifier = record_key.split("/")
    for p in (base / date, base / date / identifier):
        if p.is_symlink():
            raise ValueError("Symlink records are not supported.")
    target = (base / date / identifier).resolve()
    if not target.is_relative_to(base) or target == base:
        raise ValueError("Unsafe history path.")
    return target


def save_result(base_dir, result, inputs, original_name):
    base = Path(base_dir).resolve()
    date = datetime.now(timezone.utc).date().isoformat()
    identifier = uuid4().hex
    key = f"{date}/{identifier}"
    final = safe_record_dir(base, key)
    final.parent.mkdir(parents=True, exist_ok=True)
    temp = final.parent / (".pending-" + identifier)
    temp.mkdir()
    try:
        (temp / "output.png").write_bytes(result["image"])
        (temp / "original.png").write_bytes(inputs[0])
        references = []
        for index, data in enumerate(inputs[1:], 1):
            name = f"reference_{index:02d}.png"
            (temp / name).write_bytes(data)
            references.append(name)
        metadata = dict(result["metadata"])
        metadata.update(
            record_key=key, original_name=original_name,
            files={"output": "output.png", "original": "original.png", "references": references},
        )
        (temp / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(temp, final)
    except Exception:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    return metadata


def list_records(base_dir):
    base = Path(base_dir).resolve()
    if not base.exists():
        return []
    records = []
    for p in base.glob("????-??-??/*/metadata.json"):
        try:
            key = p.parent.relative_to(base).as_posix()
            folder = safe_record_dir(base, key)
            if p.is_symlink() or (folder / "output.png").is_symlink():
                continue
            meta = json.loads(p.read_text(encoding="utf-8"))
            if (folder / "output.png").is_file():
                meta["record_key"] = key
                records.append(meta)
        except (OSError, ValueError, TypeError):
            continue
    return sorted(records, key=lambda m: m.get("created_at", ""), reverse=True)


def read_file(base_dir, key, filename):
    if not re.fullmatch(r"(?:output|original|reference_\d{2})\.png|metadata\.json", filename):
        raise ValueError("Invalid history filename.")
    path = safe_record_dir(base_dir, key) / filename
    if path.is_symlink():
        raise ValueError("Symlink files are not supported.")
    return path.read_bytes()


def delete_record(base_dir, key):
    folder = safe_record_dir(base_dir, key)
    if not folder.is_dir():
        raise FileNotFoundError("Record no longer exists.")
    shutil.rmtree(folder)
    try:
        folder.parent.rmdir()
    except OSError:
        pass


def delete_batch(base_dir, batch_id):
    """Delete all records with a matching batch_id."""
    base = Path(base_dir).resolve()
    if not base.exists():
        return 0
    deleted = 0
    for p in base.glob("????-??-??/*/metadata.json"):
        try:
            meta = json.loads(p.read_text(encoding="utf-8"))
            if meta.get("batch_id") == batch_id:
                key = p.parent.relative_to(base).as_posix()
                delete_record(base_dir, key)
                deleted += 1
        except (OSError, ValueError, TypeError):
            continue
    return deleted