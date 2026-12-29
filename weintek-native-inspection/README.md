# Weintek MCP native inspection adapter

Read-only compatibility layer for emtp-toolkit 1.0.4. Use Python 3.11+.
From this directory run `python -m pip install -r requirements.txt` and
`python -m pytest -q`. The tests construct synthetic records in memory.

In a Weintek MCP checkout, place native_inspection.py and native_tail.py
beside the existing weintek_mcp/errors.py. The inspector can call:

```python
from pathlib import Path
from weintek_mcp.native_inspection import read_document

def inspect_approved_file(source: Path):
    # The MCP host validates workspace and file size before calling.
    doc, coverage = read_document(source.read_bytes(), hint_cmt=source.suffix.lower() == ".cmtp")
    return {"window_records": len(doc.windows), "alarm_records": len(doc.eventlogs),
            "coverage": coverage}
```

Some opaque controls (0x4A, 0x55) can absorb trailing native drawing
records. On supported CMT final layers the reader now checks the suffix
immediately, before decoding the next widget. It requires a known drawing
class, exact size, shape, style marker, geometry, map growth and enough
declared slots. A match is registered in archive order. No input bytes or
global toolkit functions are changed.

Check boundary_recoveries for widget_index (zero-based), archive_offset
and drawing_offsets (uncompressed archive bytes). Check missing separately.
A completed document scan does not imply all control addresses are decoded.
Keep the strict loader for writes, round trips and audits. Never serialize
the inspection document. Only inspect trusted local files. This directory
contains the adapter and tests, not a full MCP distribution.
