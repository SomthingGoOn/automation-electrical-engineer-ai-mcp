"""Conservative, read-only window boundary recovery for emtp-toolkit 1.0.4.

Only the inspector opts in. Build/audit/serialize retain the strict upstream
loader. No bytes, reader position, class map or project file are patched to
resynchronize at a guessed offset.
"""
from __future__ import annotations

import inspect
import re
import struct
import traceback

from .errors import EngineeringError
from .native_tail import archive_reader, clone_function, port_reader, recover_draw_suffix, structured_group_reader

_MARKER = b"\x01\x00\x00\x00\xff\xfe\xff"
_U16 = struct.Struct("<H")
_U32 = struct.Struct("<I")
_PARSE_ERRORS = (ValueError, IndexError, OverflowError, struct.error)
_BOUNDARY_SECTION = 9


def peek_window(buf, pos, remaining_slots):
    """Find a plausible next occupied slot *at* pos, allowing only empty slots.

    Confirm the title encoding, plausible dimensions, first layer, bounded
    object count and its native window-background class before accepting.
    Pass no remaining slots when outside the window table.
    """
    n = len(buf)
    if pos < 0 or remaining_slots < 1:
        return None
    for _ in range(remaining_slots):
        if pos + 4 > n:
            return None
        if _U32.unpack_from(buf, pos)[0] != 0:
            break
        pos += 4
    else:
        return None
    if pos + 30 > n or buf[pos:pos + 7] != _MARKER:
        return None
    chars = buf[pos + 7]
    if chars > 127:
        return None
    fields = pos + 8 + chars * 2
    if fields + 46 > n:
        return None
    try:
        title = bytes(buf[pos + 8:fields]).decode("utf-16-le")
        if not all(ch.isprintable() for ch in title):
            return None
        width, height = struct.unpack_from("<II", buf, fields)
        layers = _U32.unpack_from(buf, fields + 18)[0]
        if not (40 <= width <= 8192 and 40 <= height <= 8192 and 1 <= layers <= 64):
            return None
        layer = fields + 22
        layer_name_size = _U16.unpack_from(buf, layer + 18)[0]
        count_pos = layer + 20 + layer_name_size
        if layer_name_size > 256 or count_pos + 7 > n:
            return None
        layer_name = bytes(buf[layer + 20:count_pos]).decode("utf-8")
        if not all(ch.isprintable() for ch in layer_name):
            return None
        count = _U32.unpack_from(buf, count_pos)[0]
        if not 1 <= count <= 2048:
            return None
        # Occupied CMTP windows start with the existing CPartObject class
        # reference and a Window Background object. Reject generic tag hits.
        obj = count_pos + 4
        tag = _U16.unpack_from(buf, obj)[0]
        if tag in (0xFFFF, 0x8000) or not (tag & 0x8000) or buf[obj + 2] != 0x2D:
            return None
    except (UnicodeError, struct.error):
        return None
    return pos, title, tag & 0x7FFF


def _next_window(ar, pos, remaining_slots):
    verified = peek_window(ar._buf, pos, remaining_slots)
    if verified:
        _, _, class_id = verified
        if class_id < len(ar.load_array) and getattr(ar.load_array[class_id], "class_name", None) == "CPartObject":
            return verified
    return None


def _drawing_suffix(ar, control, slots_left, class_id):
    """Only accept a complete chain ending exactly at the current cursor."""
    payload = getattr(control, "_raw_payload", None)
    if (not payload or slots_left <= 0 or class_id is None
            or getattr(control, "part_type", None) not in (0x4A, 0x55)
            or payload[0] != control.part_type):
        return []
    # One extra record detects a chain too long for the layer. Do not
    # silently absorb its first drawing or spill it into the next window.
    found = recover_draw_suffix(ar, control, ar.pos, class_id, ar.load_array, slots_left + 1)
    if not found or len(found) > slots_left:
        return []
    return found


def _layer_tag(ar, pos, limit):
    """Check short and extended MFC class references within this layer."""
    if pos < 0 or pos + 2 > limit:
        return False
    tag = _U16.unpack_from(ar._buf, pos)[0]
    if tag == 0x7FFF:
        if pos + 6 > limit:
            return False
        ref = _U32.unpack_from(ar._buf, pos + 2)[0]
        index = ref & 0x7FFFFFFF
        return bool(ref & 0x80000000 and 0 < index < len(ar.load_array)
                    and getattr(ar.load_array[index], "class_name", None))
    return tag != 0x8000 and bool(tag & 0x8000)


def _layer_reader(sections, issues):
    original = sections._read_layer_objects_resilient

    def read_layer(ar, count, *, remaining_layers=0, remaining_win_slots=0):
        # The older EMTP record layout is not handled by this guard.
        if not ar.is_cmt_model or ar.archive_version < 0xDF or remaining_layers:
            return original(ar, count, remaining_layers=remaining_layers, remaining_win_slots=remaining_win_slots)
        f = inspect.currentframe().f_back
        window_id = f.f_locals.get("slot_idx")
        window_title = f.f_locals.get("w_title")
        layer_id = f.f_locals.get("l_idx")
        del f
        result = []
        draw_id = None
        # Bound speculative reads without advancing to an inferred offset.
        limit = getattr(ar, "_len", len(ar._buf))
        if remaining_win_slots:
            for hit in re.compile(re.escape(_MARKER)).finditer(ar._buf, ar.pos, limit):
                if _next_window(ar, hit.start(), remaining_win_slots):
                    limit = hit.start()
                    break
        while len(result) < count:
            i = len(result)
            offset = ar.pos
            # Trust the reader cursor after a preceding valid record, not an
            # arbitrary byte search through an opaque control's payload.
            if i and (next_window := _next_window(ar, offset, remaining_win_slots)):
                issues.append(dict(code="WINDOW_BOUNDARY_RECOVERED", window=window_id, title=window_title,
                                   layer=layer_id, declared=count, consumed=i,
                                   missing=count-i, next_window_title=next_window[1]))
                return result
            old_map_size = len(ar.load_array)
            try:
                if not _layer_tag(ar, offset, limit):
                    raise sections.CArchiveError("Non-class tag in a window layer")
                old_length = getattr(ar, "_len", None)
                try:
                    if old_length is not None:
                        ar._len = limit
                    widget = ar.read_object()
                    if ar.pos > limit:
                        raise sections.CArchiveError("Window overrun")
                finally:
                    if old_length is not None:
                        ar._len = old_length
                if widget is None or ar.pos <= offset:
                    raise sections.CArchiveError("Invalid window record")
                if i + 1 < count and not (
                    _layer_tag(ar, ar.pos, limit)
                    or _next_window(ar, ar.pos, remaining_win_slots)
                ):
                    raise sections.CArchiveError("Unexpected object boundary in a window layer")
                result.append(widget)
            except sections.CArchiveError:
                ar.pos = offset
                del ar.load_array[old_map_size:]
                control = sections._read_exotic_cpart_with_map_sync(
                    ar, remaining_in_layer=count - 1 - i, remaining_layers=remaining_layers,
                    remaining_win_slots=remaining_win_slots,
                )
                if not offset < ar.pos <= limit:
                    raise sections.CArchiveError("Opaque widget crosses the window boundary")
                result.append(control)
                if (len(ar.load_array) != old_map_size + 1
                        or ar.load_array[-1] is not control
                        or getattr(control, "part_type", None) not in (0x4A, 0x55)):
                    continue
                if draw_id is None:
                    draw_id = next((j for j, entry in enumerate(ar.load_array)
                                    if getattr(entry, "class_name", None) == "CDrawObject"), None)
                drawings = _drawing_suffix(ar, control, count - len(result), draw_id)
                if not drawings:
                    continue
                # Register before the next native record consumes a class ID.
                # Never mutate the input bytes or seek into the next window.
                start = ar.pos - len(control._raw_payload)
                control._raw_payload = control._raw_payload[:drawings[0][0] - start]
                for _, drawing in drawings:
                    ar.load_array.append(drawing)
                    result.append(drawing)
                issues.append(dict(code="DRAW_SUFFIX_RECOVERED", window=window_id,
                                   title=window_title, layer=layer_id, declared=count,
                                   widget_index=i, widget_type=f"0x{control.part_type:02X}",
                                   archive_offset=offset, drawing_offsets=[p for p, _ in drawings],
                                   restored_drawings=len(drawings), missing=0))
        return result

    return read_layer


def read_document(data, *, hint_cmt=False):
    """Use a per-call native reader; never monkeypatch global library state."""
    from emtp_toolkit import sections

    base = sections.EmtpDocument
    raw = base.from_archive_stream.__func__
    issues = []
    diagnostics = {}
    phases = []
    try:
        lines, line0 = inspect.getsourcelines(raw)
        phases = [(line0 + i, int(m.group(1)), m.group(2).strip())
                  for i, line in enumerate(lines)
                  if (m := re.match(r"\s*# ---- Section (\d+): (.+?) ----\s*$", line))]
        compatible = (bool(phases) and "_read_layer_objects_resilient" in raw.__code__.co_names
                      and all(callable(getattr(sections, name, None)) for name in (
                          "_read_layer_objects_resilient", "_read_exotic_cpart_with_map_sync")))
        if compatible:
            parser = clone_function(raw, {
                "_read_layer_objects_resilient": _layer_reader(sections, issues),
                "CArchiveReader": archive_reader(sections, issues, diagnostics),
                "CPortObject": port_reader(sections, diagnostics),
                "StructuredTagGroupTable": structured_group_reader(sections, diagnostics),
            })
            def from_archive_stream(cls, *args, **kwargs):
                kwargs["hint_cmt"] = kwargs.get("hint_cmt", False) or hint_cmt
                return parser(cls, *args, **kwargs)

            reader = type("InspectionDocument", (base,), {"from_archive_stream": classmethod(from_archive_stream)})
        else:
            parser, reader = raw, base
        doc = reader.load(data)
        return doc, dict(window_table_complete=True, document_complete=True,
                         plc_struct_table_counts=[len(table) for table in doc.ab_struct_tables_8],
                         boundary_recoveries=issues, **diagnostics)
    except _PARSE_ERRORS as exc:
        tb = exc.__traceback__
        for frame, line in traceback.walk_tb(tb):
            if frame.f_code is not raw.__code__:
                continue
            doc = frame.f_locals.get("doc")
            if not doc or not doc.windows:
                break
            preceding = [(number, name) for pos, number, name in phases if pos <= line]
            phase, name = preceding[-1] if preceding else (None, None)
            fail = dict(section=phase, stage=name or "native archive", error=type(exc).__name__)
            if phase == _BOUNDARY_SECTION:
                fail["window"] = frame.f_locals.get("slot_idx")
                fail["layer"] = frame.f_locals.get("l_idx")
                cursor = frame.f_locals.get("ar")
                if cursor is not None:
                    fail["archive_offset"] = cursor.pos
                for inner, _ in traceback.walk_tb(tb):
                    if inner.f_code.co_name == "read_layer" and inner.f_locals.get("ar") is cursor:
                        fail["widget_index"] = inner.f_locals.get("i")
                        fail["archive_offset"] = inner.f_locals.get("offset", cursor.pos)
            return doc, dict(window_table_complete=phase is not None and phase > _BOUNDARY_SECTION,
                             document_complete=False, boundary_recoveries=issues, stopped_at=fail,
                             **({"plc_struct_table_counts": [len(t) for t in doc.ab_struct_tables_8]}
                                if phase is not None and phase > 18 else {}), **diagnostics)
        raise EngineeringError("NATIVE_READ_FAILED", "The native project header or window table could not be read.",
                               details={"coverage": {"complete": False, "window_table_complete": False}}) from exc

