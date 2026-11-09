"""Locate source/build inputs independently of the installed console-script path."""
import os
from pathlib import Path

def workspace():
    configured=os.environ.get('ZYNQFLASH_WORKSPACE')
    if configured:return Path(configured).expanduser().resolve()
    cwd=Path.cwd().resolve()
    for candidate in [cwd,*cwd.parents,Path(__file__).resolve().parents[1]]:
        if (candidate/'buildroot/external/external.desc').is_file():return candidate
    return cwd
