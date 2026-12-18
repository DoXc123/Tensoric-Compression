"""Measure lossless storage of the raw archive and each executable representation."""
import argparse
import bz2
from functools import partial
import gzip
from hashlib import sha256
import json
import lzma
from pathlib import Path
import platform

from compressor import wire
from large_context import DEFAULT_FAMILIES, prepare
from savant_compressor import LAYOUTS, load_corpus, load_json
from savant_reader import write_once


def sizes(data):
    codecs = {
        "gzip_6": (partial(gzip.compress, compresslevel=6, mtime=0), gzip.decompress),
        "bzip2_9": (partial(bz2.compress, compresslevel=9), bz2.decompress),
        "xz_6": (partial(lzma.compress, preset=6), lzma.decompress),
    }
    try:
        from compression import zstd
    except ImportError:
        pass
    else:
        codecs["zstd_3"] = (partial(zstd.compress, level=3), zstd.decompress)
    row = {"plain": len(data), "sha256": sha256(data).hexdigest()}
    for name, (encode, decode) in codecs.items():
        packed = encode(data)
        if decode(packed) != data:
            raise ValueError(f"{name} round trip failed")
        row[name] = len(packed)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--families", type=int)
    inputs.add_argument("--corpus", type=Path, help="single case from the extraction trial")
    parser.add_argument("--artifacts", type=Path, help="matching directory with evidence.json")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if bool(args.corpus) != bool(args.artifacts):
        parser.error("--corpus and --artifacts must be used together")
    if args.families is not None and args.families < 3:
        parser.error("need at least three families")
    if args.corpus:
        records, = load_corpus(args.corpus).values()
        inputs = {"raw": wire(records), "evidence": (args.artifacts / "evidence.json").read_bytes()}
        evidence = load_json(inputs["evidence"])
        if sha256(inputs["raw"]).hexdigest() != evidence["source_sha256"]:
            parser.error("evidence belongs to another corpus")
        for layout in LAYOUTS:
            inputs[layout] = (args.artifacts / f"{layout}.json").read_bytes()
            if sha256(inputs[layout]).hexdigest() != evidence["artifacts"][layout]["sha256"]:
                parser.error(f"{layout} artifact differs from evidence")
        result = {"records": len(records), "unique_texts": len(set(records.values())),
                  "request_sha256": evidence["request_sha256"]}
    else:
        inputs, _, _, source = prepare(args.families or DEFAULT_FAMILIES)
        result = {k: source[k] for k in ("families", "records", "unique_texts", "seed", "symbolic_checks")}
    result["python"] = platform.python_version()
    result["bytes"] = {name: sizes(data) for name, data in inputs.items()}
    data = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    if args.out:
        write_once(args.out / f"storage-{sha256(data).hexdigest()}.json", data)
    print(data.decode(), end="")


if __name__ == "__main__":
    main()
