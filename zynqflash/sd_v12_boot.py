"""Build the tested V1.2 SD boot image from local Zynq boot components."""

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack_into, unpack_from


SD_SHA256 = "7b07d3b6cad1e5644debfcad2142e97dfd94fbb3560e32add1c9d4979dbaeb75"
STOCK_FSBL_SHA256 = "5df32cb2332fb8098a31243aba06d770cebebfdc88e65138361f0fcf2e4cf0ab"
WORD_MASK = 0xffffffff


def word(data, offset):
    return unpack_from("<I", data, offset)[0]


def valid_header(data, start, end):
    return sum(word(data, offset) for offset in range(start, end, 4)) & WORD_MASK == WORD_MASK


def prepare(sd, stock):
    if sha256(sd).hexdigest() != SD_SHA256:
        raise ValueError("Unexpected vendor SD BOOT.BIN")
    for image in (sd, stock):
        if (len(image) < 0x1700 or word(image, 0x20) != 0xaa995566
                or word(image, 0x24) != 0x584c4e58 or not valid_header(image, 0x20, 0x4c)
                or any(word(image, offset) for offset in (0x28, 0x38, 0x3c))
                or word(image, 0x30) != 0x1700 or word(image, 0x34) != word(image, 0x40)):
            raise ValueError("Unsupported Zynq boot header")
    start = word(sd, 0x30)
    old_size, new_size = word(sd, 0x40), word(stock, 0x40)
    fsbl = stock[start:start + new_size]
    if len(fsbl) != new_size or sha256(fsbl).hexdigest() != STOCK_FSBL_SHA256:
        raise ValueError("Factory FSBL differs from the V1.2 hardware-tested input")
    table = word(sd, 0x9c)
    headers = range(table, table + 4 * 0x40, 0x40)
    delta = (new_size - old_size + 63) & ~63
    result = bytearray(sd[:start] + fsbl + bytes(delta - new_size + old_size) + sd[start + old_size:])

    def write(offset, value):
        pack_into("<I", result, offset, value)

    def checksum(start, offset):
        write(offset, ~sum(word(result, item) for item in range(start, offset, 4)) & WORD_MASK)

    write(0x34, new_size)
    write(0x40, new_size)
    checksum(0x20, 0x48)
    for header in headers:
        if not valid_header(sd, header, header + 0x40) or any(
                word(sd, header + offset) for offset in (0x20, 0x28)):
            raise ValueError("Unsupported SD partition header")
        if header == table:
            for offset in (0, 4, 8):
                write(header + offset, new_size // 4)
        else:
            source = word(sd, header + 0x14) * 4
            size = word(sd, header + 8) * 4
            destination = source + delta
            write(header + 0x14, destination // 4)
            if result[destination:destination + size] != sd[source:source + size]:
                raise ValueError("SD partition payload changed")
        checksum(header, header + 0x3c)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vendor_sd_boot", type=Path)
    parser.add_argument("local_factory_prefix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    image = prepare(args.vendor_sd_boot.read_bytes(), args.local_factory_prefix.read_bytes())
    with args.output.open("xb") as stream:
        stream.write(image)
    print(f"{sha256(image).hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
