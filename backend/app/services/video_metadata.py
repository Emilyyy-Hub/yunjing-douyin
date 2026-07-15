import struct
from pathlib import Path


class VideoMetadataError(ValueError):
    pass


CONTAINER_BOXES = {"moov", "trak", "mdia", "minf", "stbl", "edts", "udta", "meta"}


def _iter_boxes(data: bytes, start: int, end: int):
    offset = start
    while offset + 8 <= end:
        size = struct.unpack(">I", data[offset : offset + 4])[0]
        box_type = data[offset + 4 : offset + 8].decode("latin-1", errors="replace")
        header_size = 8

        if size == 1:
            if offset + 16 > end:
                break
            size = struct.unpack(">Q", data[offset + 8 : offset + 16])[0]
            header_size = 16
        elif size == 0:
            size = end - offset

        if size < header_size or offset + size > end:
            break

        yield box_type, offset + header_size, offset + size
        offset += size


def _find_mvhd(data: bytes, start: int, end: int) -> bytes | None:
    for box_type, payload_start, payload_end in _iter_boxes(data, start, end):
        if box_type == "mvhd":
            return data[payload_start:payload_end]
        if box_type in CONTAINER_BOXES:
            nested_start = payload_start + 4 if box_type == "meta" else payload_start
            nested = _find_mvhd(data, nested_start, payload_end)
            if nested is not None:
                return nested
    return None


def read_mp4_duration(path: Path) -> float:
    data = path.read_bytes()
    mvhd = _find_mvhd(data, 0, len(data))

    if mvhd is None:
        raise VideoMetadataError("无法读取 MP4 时长信息。")

    version = mvhd[0]
    if version == 0:
        if len(mvhd) < 20:
            raise VideoMetadataError("MP4 时长信息不完整。")
        timescale = struct.unpack(">I", mvhd[12:16])[0]
        duration = struct.unpack(">I", mvhd[16:20])[0]
    elif version == 1:
        if len(mvhd) < 32:
            raise VideoMetadataError("MP4 时长信息不完整。")
        timescale = struct.unpack(">I", mvhd[20:24])[0]
        duration = struct.unpack(">Q", mvhd[24:32])[0]
    else:
        raise VideoMetadataError("不支持的 MP4 时长信息版本。")

    if timescale <= 0:
        raise VideoMetadataError("MP4 时长单位无效。")

    return round(duration / timescale, 3)
