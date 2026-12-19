"""Standard lossless compressors on the exported 8M-token archives. Offline, needs Python 3.14 for Zstandard.

  python3.12 -B -m competition.context_scale --target 8000000 --export DIR     needs tiktoken
  python3.14 -B -m competition.compressor_baselines DIR
"""
import bz2
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
import lzma
from pathlib import Path
import sys

WINDOW = 27     # 2**27 bytes, larger than any input, so distant repeats are in reach
FILTERS = [{"id": lzma.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME, "dict_size": 1 << WINDOW}]


def zstandard(data):
    from compression import zstd
    p, d = zstd.CompressionParameter, zstd.DecompressionParameter
    packed = zstd.compress(data, options={p.compression_level: 19, p.window_log: WINDOW, p.enable_long_distance_matching: 1})
    return packed, zstd.decompress(packed, options={d.window_log_max: WINDOW})


METHODS = {
    "gzip": lambda d: ((c := gzip.compress(d, 9)), gzip.decompress(c)),
    "bzip2": lambda d: ((c := bz2.compress(d, 9)), bz2.decompress(c)),
    "zstd": zstandard,
    "xz": lambda d: ((c := lzma.compress(d, filters=FILTERS)), lzma.decompress(c)),
}


def measure(job):
    path, method = job
    data = Path(path).read_bytes()
    packed, restored = METHODS[method](data)
    if restored != data:
        raise ValueError(f"{method} did not restore {path}")
    return Path(path).parent.name, Path(path).stem, method, len(data), len(packed)


def main(folder):
    jobs = [(str(p), m) for p in sorted(Path(folder).glob("*/*.jsonl")) for m in METHODS]
    report = {}
    with ProcessPoolExecutor(4) as pool:
        for profile, form, method, size, packed in pool.map(measure, jobs):
            report.setdefault(profile, {}).setdefault(form, {"readable": size})[method] = packed
    return report


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), indent=1))
