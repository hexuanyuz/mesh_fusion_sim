from __future__ import annotations

MAX_CODE = 4095
FIRST_CODE = 256
MAX_WIDTH = 12


class BitWriter:
    def __init__(self) -> None:
        self._out = bytearray()
        self._buf = 0
        self._bits = 0

    def write(self, code: int, width: int) -> None:
        if code >= (1 << width):
            raise ValueError(f"code {code} does not fit in {width} bits")
        # MSB-first bit packing, easy to inspect and deterministic.
        self._buf = (self._buf << width) | code
        self._bits += width
        while self._bits >= 8:
            shift = self._bits - 8
            self._out.append((self._buf >> shift) & 0xFF)
            self._buf &= (1 << shift) - 1
            self._bits -= 8

    def finish(self) -> bytes:
        if self._bits:
            self._out.append((self._buf << (8 - self._bits)) & 0xFF)
            self._buf = 0
            self._bits = 0
        return bytes(self._out)


class BitReader:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0
        self._buf = 0
        self._bits = 0

    def read(self, width: int) -> int | None:
        while self._bits < width:
            if self._pos >= len(self._data):
                return None
            self._buf = (self._buf << 8) | self._data[self._pos]
            self._pos += 1
            self._bits += 8
        shift = self._bits - width
        code = (self._buf >> shift) & ((1 << width) - 1)
        self._buf &= (1 << shift) - 1
        self._bits -= width
        return code


def compress(data: bytes) -> bytes:
    """Compress bytes with a lightweight variable-width LZW encoder.

    Dictionary starts with all single-byte symbols. Code width grows from 9 to 12 bits.
    When the dictionary is full, we keep emitting existing codes without adding new entries.
    That avoids CLEAR_CODE complexity and is sufficient for small LoRa payloads.
    """
    if not data:
        return b""

    dictionary: dict[bytes, int] = {bytes([i]): i for i in range(256)}
    next_code = FIRST_CODE
    width = 9
    writer = BitWriter()

    w = bytes([data[0]])
    for b in data[1:]:
        c = bytes([b])
        wc = w + c
        if wc in dictionary:
            w = wc
            continue

        writer.write(dictionary[w], width)
        if next_code <= MAX_CODE:
            dictionary[wc] = next_code
            next_code += 1
            if next_code >= (1 << width) and width < MAX_WIDTH:
                width += 1
        w = c

    writer.write(dictionary[w], width)
    return writer.finish()


def decompress(data: bytes, expected_len: int | None = None) -> bytes:
    if not data:
        return b""

    dictionary: dict[int, bytes] = {i: bytes([i]) for i in range(256)}
    next_code = FIRST_CODE
    width = 9
    reader = BitReader(data)

    first = reader.read(width)
    if first is None:
        return b""
    if first not in dictionary:
        raise ValueError("invalid first LZW code")

    w = dictionary[first]
    out = bytearray(w)
    if expected_len is not None and len(out) >= expected_len:
        return bytes(out[:expected_len])

    while True:
        code = reader.read(width)
        if code is None:
            break

        if code in dictionary:
            entry = dictionary[code]
        elif code == next_code:
            entry = w + w[:1]
        else:
            raise ValueError(f"invalid LZW code: {code}")

        out.extend(entry)
        if expected_len is not None and len(out) >= expected_len:
            return bytes(out[:expected_len])

        if next_code <= MAX_CODE:
            dictionary[next_code] = w + entry[:1]
            next_code += 1
            if next_code >= (1 << width) and width < MAX_WIDTH:
                width += 1
        w = entry

    return bytes(out)
