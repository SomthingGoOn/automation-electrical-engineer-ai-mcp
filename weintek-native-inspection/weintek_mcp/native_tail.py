"""Read-only extensions for verified structure and CODESYS table variants.

The normal writer and strict toolkit parser are not modified. These helpers
correct only anchored references and exposed control metadata, not guessed
records or hidden macro/credential data.
"""
from __future__ import annotations

from collections import Counter
import inspect
import struct
import sys
from types import FunctionType

_CODESYS_DRIVER = 277
_CODESYS_VERSION = 0x1EC
_CODESYS_PREFIX = b"\x01\x00\x00\x00\x00\x00\x00"
_CODESYS_PORT_TRAILER = b"\x00\x6e\x00\x00\x00"
_U16 = struct.Struct("<H")
_HOLE = object()


def clone_function(fn, changes):
    clone = FunctionType(fn.__code__, {**fn.__globals__, **changes}, fn.__name__,
                         fn.__defaults__, fn.__closure__)
    clone.__kwdefaults__ = fn.__kwdefaults__
    return clone


class ReferenceGap(list):
    """Preserve logical IDs without inventing definitions for omitted objects."""
    def __init__(self, values, at, length, error_type):
        super().__init__([*values[:at], *[_HOLE] * length, *values[at:]])
        self.error_type = error_type

    def __getitem__(self, key):
        value = super().__getitem__(key)
        if value is _HOLE:
            raise self.error_type(f"Native reference points to an omitted object (index {key}).")
        return value


def _class_anchor_id(tag, entries, omitted, recent):
    """Recognize an explicit unique UDT type declaration and its next mapped use."""
    if tag == 0xFFFF or not tag & 0x8000 or not 1 <= omitted <= 64 or recent is None:
        return None
    index = tag & 0x7FFF
    if recent != len(entries) - 1 or index != recent + omitted:
        return None
    actual = [i for i, v in enumerate(entries) if getattr(v, "class_name", None) == "stABStructInfo"]
    return recent if actual == [recent] else None


def archive_reader(sections, issues, diagnostics):
    from emtp_toolkit.resources import StABStructInfo

    native = sections.CArchiveReader
    udt_reader = StABStructInfo.read_from.__func__.__code__

    class InspectionArchiveReader(native):
        _explicit_udt_class = None

        def read_class(self):
            frame = sys._getframe(1)
            is_udt = frame.f_code is udt_reader
            del frame
            if not is_udt or not self.is_cmt_model:
                return super().read_class()
            tag = _U16.unpack_from(self._buf, self.pos)[0]
            before = len(self.load_array)
            try:
                out = super().read_class()
            except sections.CArchiveError:
                omitted = sum(issue["missing"] for issue in issues)
                found = _class_anchor_id(tag, self.load_array, omitted, self._explicit_udt_class)
                if found is None or isinstance(self.load_array, ReferenceGap):
                    raise
                self.load_array = ReferenceGap(self.load_array, found, omitted, sections.CArchiveError)
                diagnostics["type_reference_recovery"] = dict(code="EXPLICIT_UDT_CLASS_REANCHORED",
                    omitted_prior_records=omitted, previously_missing_references_still_unknown=True)
                return self.load_array[tag & 0x7FFF]
            if (tag == 0xFFFF and out.class_name == "stABStructInfo"
                    and len(self.load_array) == before + 1):
                self._explicit_udt_class = before
            return out

    return InspectionArchiveReader


def _decode_symbol_str(value):
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("gb18030")


def _read_codesys_import(ar, error_type):
    start = ar.pos
    if (ar.remaining < 11 or ar.archive_version != _CODESYS_VERSION
            or not 1 <= struct.unpack_from("<I", ar._buf, start)[0] <= 4096
            or bytes(ar._buf[start+4:start+11]) != _CODESYS_PREFIX):
        return None
    try:
        total = ar.read_u32()
        ar.read_bytes(len(_CODESYS_PREFIX))
        names = set()
        data_types = Counter()
        for _ in range(total):
            if ar.read_u16() != 0:
                raise error_type("Unknown CODESYS symbol record flags.")
            name = _decode_symbol_str(ar.read_cstring_a())
            ar.read_cstring_a()  # comments are not needed for the inspection result
            data_type = _decode_symbol_str(ar.read_cstring_a())
            ar.read_bytes(25)
            if (not name.startswith("Application.") or not name.isprintable()
                    or name in names or not data_type or not data_type.isprintable()):
                raise error_type("Unexpected CODESYS symbol table entry.")
            names.add(name)
            data_types[data_type] += 1
        # This variant has one following stABStructInfo table, not a CObList.
        from emtp_toolkit.resources import read_ab_struct_table_list
        if ar.remaining < 4 or not 1 <= struct.unpack_from("<I", ar._buf, ar.pos)[0] <= 4096:
            raise error_type("Unexpected CODESYS structure table count.")
        definitions = read_ab_struct_table_list(ar, 1)[0]
        if ar.read_bytes(len(_CODESYS_PORT_TRAILER)) != _CODESYS_PORT_TRAILER:
            raise error_type("Unknown CODESYS port trailer; no resynchronization attempted.")
        return dict(symbols_read=len(names), device_structures_read=len(definitions),
                    symbol_datatypes=dict(data_types))
    except UnicodeError as exc:
        raise error_type("Unsupported CODESYS symbol name encoding.") from exc


def port_reader(sections, diagnostics):
    native = sections.CPortObject
    raw = native.deserialize_from
    lines, line0 = inspect.getsourcelines(raw)
    known_calls = [line0+i for i, line in enumerate(lines)
                   if "self.data_blocks = [b for b in read_coblist(ar)" in line]
    if len(known_calls) != 1:
        return native
    stock = raw.__globals__["read_coblist"]
    data_blocks_line = known_calls[0]

    def read_driver_or_blocks(ar):
        f = sys._getframe(1)
        if f.f_code is raw.__code__ and f.f_lineno == data_blocks_line:
            port = f.f_locals.get("self")
            if getattr(port, "driver_id", None) == _CODESYS_DRIVER:
                summary = _read_codesys_import(ar, sections.CArchiveError)
                if summary is not None:
                    diagnostics.setdefault("device_imports", []).append(
                        dict(name=port.device_name, driver_id=port.driver_id, **summary))
                    return []
        return stock(ar)

    return type("InspectionPort", (native,),
        {"deserialize_from": clone_function(raw, {"read_coblist": read_driver_or_blocks})})


def opaque_widget_summary(obj):
    """Report verified WTK prefix geometry only, never infer actions or bindings."""
    payload = getattr(obj, "_raw_payload", None)
    if payload is None:
        return None
    part_type = getattr(obj, "part_type", None)
    out = dict(native_type=f"0x{part_type:02X}" if isinstance(part_type, int) else None,
               decoding_status="unsupported_payload", direct_addresses_verified=False)
    if part_type not in (0x45, 0x47, 0x4A, 0x55) or len(payload) < 20 or payload[0] != part_type:
        return out
    from emtp_toolkit.carchive import CArchiveError, CArchiveReader
    from emtp_toolkit.objects import CPartObject

    ar = CArchiveReader(payload)
    ar.pos = 1
    try:
        wire, appearance = ar.read_u16(), ar.read_u16()
        if (part_type, wire, appearance) not in ((0x45, 1, 6), (0x47, 8, 6),
                                                (0x4A, 1, 6), (0x55, 4, 6)):
            return out
        if _U16.unpack_from(payload, ar.pos)[0] != 4:
            return out
        CPartObject._read_eb_mini_header(ar)
        l, t, r, b = [ar.read_u16() for _ in range(4)]
        if 0 <= l < r <= 8192 and 0 <= t < b <= 8192:
            out.update(rect=[l, t, r, b], geometry_source="native_wtk_header",
                       decoding_status="geometry_only")
    except (CArchiveError, UnicodeError, struct.error):
        pass
    return out




def recover_draw_suffix(ar, opaque, end, cdraw_class_id, class_map, limit):
    """Recover validated native CDraw records that the old opaque scan absorbed.

    These two forms have fixed record sizes, and a short appearance trailer
    different from the upstream heuristic. Do not guess an interior offset:
    decode at a proven suffix size and require the exact known end position,
    a legal rectangle, and one self-contained new native object registration.
    """
    from emtp_toolkit.carchive import CArchiveError, CArchiveReader
    from emtp_toolkit.objects import CDrawObject

    if getattr(opaque, "part_type", None) not in (0x4A, 0x55) or not 1 <= cdraw_class_id < 0x7FFF:
        return []
    payload = opaque._raw_payload
    if not payload or len(payload) < 208:
        return []
    body_start = end - len(payload)
    found = []
    goal = end
    for _ in range(limit):
        options = []
        for size, shape in ((192, 4), (196, 2)):
            pos = goal - size
            if pos < body_start + 64:
                continue
            if (ar._buf[pos:pos+3] != struct.pack("<HB", 0x8000 | cdraw_class_id, shape)
                    or ar._buf[pos+68:pos+72] != b"\xf0\x00\x00\x00"):
                continue
            bounded = CArchiveReader(ar._buf[:goal], archive_version=ar.archive_version)
            bounded.is_cmt_model = ar.is_cmt_model
            bounded.load_array = list(class_map)
            bounded.pos = pos
            try:
                part = bounded.read_object()
                if (not isinstance(part, CDrawObject) or part.shape_type != shape
                        or bounded.pos != goal or len(bounded.load_array) != len(class_map) + 1):
                    continue
                l,t,r,b = part.rect
                if not (0 <= l < r <= 8192 and 0 <= t < b <= 8192):
                    continue
            except (CArchiveError, struct.error):
                continue
            options.append((pos, part))
        if len(options) != 1:
            break
        pos, part = options[0]
        found.append((pos, part))
        goal = pos
    return found[::-1]




def structured_group_reader(sections, diagnostics):
    """Read the version-2 structured-string array form without rewriting it.

    The stock form has a string/type/count/comment item. Current CMTP variant
    1/2 instead carries flags and a length-prefixed array of UTF-8 strings.
    Only fully validated groups are exposed; no values are guessed or skipped.
    """
    native = sections.StructuredTagGroupTable

    class InspectionStructuredGroups(native):
        @classmethod
        def read_from(cls, ar):
            start = ar.pos
            if ar.archive_version != 0x1EC or ar.remaining < 8:
                return native.read_from(ar)
            outer, count, first_ver = struct.unpack_from("<HIH", ar._buf, start)
            if outer != 1 or first_ver != 2 or not 1 <= count <= 64:
                return native.read_from(ar)
            ar.read_u16()
            ar.read_u32()
            groups = []
            total_values = 0
            for _ in range(count):
                if ar.read_u16() != 2:
                    raise sections.CArchiveError("Unknown structured string group version.")
                name = ar.read_std_wstring()
                n = ar.read_u32()
                if not (name and name.isprintable() and 1 <= n <= 1024):
                    raise sections.CArchiveError("Invalid structured string group header.")
                strings = 0
                for _ in range(n):
                    ver, flags, values = ar.read_u16(), ar.read_u16(), ar.read_u32()
                    if ver != 1 or flags != 0 or not 1 <= values <= 64:
                        raise sections.CArchiveError("Unknown structured string array item.")
                    for __ in range(values):
                        text = ar.read_std_wstring()
                        try:
                            text.encode("utf-8")
                        except UnicodeError as exc:
                            raise sections.CArchiveError("Invalid structured string value.") from exc
                    strings += values
                groups.append(dict(name=name, entries=n, strings=strings))
                total_values += strings
            diagnostics["structured_string_groups"] = dict(
                groups=len(groups), entries=sum(g["entries"] for g in groups),
                strings=total_values, group_headers=groups)
            # This read-only adapter never serializes the v2 arrays as if they
            # were the older, incompatible type/count/comment item structure.
            return cls(outer_ver=outer)

    return InspectionStructuredGroups

