"""Bounded durable event journal under the persistent /data volume."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path


def record_event(event: str, details=None, *, directory="/data/events", max_bytes=1024*1024, archives=4):
    if not event or len(event) > 128 or any(ord(c) < 32 for c in event):
        raise ValueError("invalid event name")
    root=Path(directory)
    root.mkdir(parents=True,exist_ok=True)
    path=root/'events.jsonl'
    row={"time_utc":datetime.now(timezone.utc).isoformat(),"event":event,"details":details or {}}
    data=(json.dumps(row,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
    if len(data)>max_bytes:raise ValueError("event exceeds journal size limit")
    if path.exists() and path.stat().st_size+len(data)>max_bytes:
        oldest=root/f"events.{archives}.jsonl"
        oldest.unlink(missing_ok=True)
        for index in range(archives-1,0,-1):
            source=root/f"events.{index}.jsonl"
            if source.exists():source.replace(root/f"events.{index+1}.jsonl")
        if path.exists():path.replace(root/'events.1.jsonl')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
    try:
        os.write(fd,data)
        os.fsync(fd)
    finally:
        os.close(fd)
    return path
