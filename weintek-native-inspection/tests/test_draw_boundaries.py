"""Synthetic native records only. No project files required."""
from types import SimpleNamespace
import struct

import pytest
from emtp_toolkit.carchive import (
    CArchiveError, CArchiveReader, CArchiveWriter, CRuntimeClassInfo,
)
from emtp_toolkit.objects import CDrawObject
from weintek_mcp.native_inspection import _drawing_suffix, _layer_reader, _layer_tag


def drawing():
    writer = CArchiveWriter()
    writer.is_cmt_model = True
    writer.class_map["CDrawObject"] = 1
    writer.map_count = 2
    writer.write_object(CDrawObject())
    raw = writer.to_bytes()
    assert len(raw) == 192
    return raw[:68] + b"\xf0\0\0\0" + raw[72:]


def reader(raw):
    ar = CArchiveReader(raw, archive_version=0x1EC)
    ar.is_cmt_model = True
    ar.load_array = [None, CRuntimeClassInfo("CDrawObject", 1),
                     CRuntimeClassInfo("CPartObject", 1)]
    return ar


@pytest.mark.parametrize("kind", [0x55, 0x4A])
def test_mapping_is_ready_before_next_widget(kind):
    payload = bytes([kind]) + bytes(95) + drawing() * 2
    control = SimpleNamespace(part_type=kind, _raw_payload=payload)
    ar = reader(b"\x02\x80" + payload + b"\x02\x80")
    issues = []

    def fallback(stream, **kwargs):
        assert stream.pos == 0 and len(stream.load_array) == 3
        stream.pos += 2 + len(payload)
        stream.load_array.append(control)
        return control

    def read_object():
        if not ar.pos:
            ar.load_array.append(None)
            raise CArchiveError("unsupported part")
        assert len(ar.load_array) == 6
        assert all(isinstance(o, CDrawObject) for o in ar.load_array[-2:])
        ar.pos += 2
        return object()

    ar.read_object = read_object
    api = SimpleNamespace(CArchiveError=CArchiveError, _read_layer_objects_resilient=None,
                          _read_exotic_cpart_with_map_sync=fallback)
    objects = _layer_reader(api, issues)(ar, 4)
    assert len(objects) == 4 and ar.remaining == 0
    assert len(control._raw_payload) == 96
    assert issues[0]["drawing_offsets"] == [98, 290]
    assert issues[0]["missing"] == 0


@pytest.mark.parametrize("case", ["wrong-type", "marker", "truncated", "overflow", "bad-id", "extra"])
def test_reject_unproven_suffix(case):
    record = drawing()
    tail = {"marker": record[:68] + bytes(4) + record[72:],
            "truncated": record[:-1], "overflow": record * 2,
            "extra": record + bytes(1)}.get(case, record)
    kind = 3 if case == "wrong-type" else 0x55
    payload = bytes([kind]) + bytes(95) + tail
    ar = reader(payload)
    ar.pos = len(payload)
    control = SimpleNamespace(part_type=kind, _raw_payload=payload)
    assert not _drawing_suffix(ar, control, 1, 2 if case == "bad-id" else 1)
    assert ar.remaining == 0 and len(ar.load_array) == 3


def test_bounded_extended_tag():
    ar = reader(struct.pack("<HIHH", 0x7FFF, 0x80000001, 0x8000, 0xFFFF))
    assert _layer_tag(ar, 0, 6)
    assert not _layer_tag(ar, 0, 5)
    assert not _layer_tag(ar, 6, 8)
    assert _layer_tag(ar, 8, 10)

