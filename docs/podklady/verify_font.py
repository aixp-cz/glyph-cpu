#!/usr/bin/env python3
"""Independent acceptance checks for the GSUB glyph CPU experiment.

Usage: python verify_font.py [path/to/font.ttf] [--harfbuzz-library path/to/harfbuzz.dll]

Uses uharfbuzz by default, or a HarfBuzz shared library through the
--harfbuzz-library ctypes fallback. The expected machine is implemented here
as a small reference interpreter; the tested result is produced by HarfBuzz.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path


HEX = "0123456789ABCDEF"
TOKEN_RE = re.compile(r"(?:=[0-9A-F]|\+[0-9A-F]|\^[0-9A-F]|\?)\Z")


@dataclass(frozen=True)
class Step:
    token: str
    accumulator: int
    skipped: bool
    waiting: bool

    @property
    def trace_name(self) -> str:
        if self.skipped:
            return "trace_skip"
        if self.waiting:
            return "trace_wait"
        return f"trace_{HEX[self.accumulator]}"


def tokenize(program: str) -> list[str]:
    if not program:
        return []
    tokens = program.split(" ")
    if any(not t or not TOKEN_RE.fullmatch(t) for t in tokens):
        raise ValueError(
            "program must use uppercase hexadecimal tokens (=H, +H, ^H, ?), "
            "separated by exactly one ASCII space"
        )
    return tokens


def interpret(program: str) -> list[Step]:
    """Reference machine: ACC starts at 0; a zero-test skips one next token."""
    tokens = tokenize(program)
    acc = 0
    skip_next = False
    trace: list[Step] = []
    for token in tokens:
        if skip_next:
            trace.append(Step(token, acc, skipped=True, waiting=False))
            skip_next = False
            continue

        if token[0] == "=":
            acc = int(token[1], 16)
        elif token[0] == "+":
            acc = (acc + int(token[1], 16)) & 0xF
        elif token[0] == "^":
            acc ^= int(token[1], 16)
        else:  # ?
            waiting = acc == 0
            trace.append(Step(token, acc, skipped=False, waiting=waiting))
            skip_next = waiting
            continue
        trace.append(Step(token, acc, skipped=False, waiting=False))
    return trace


def shape_names(hb, font, text: str, features=None) -> list[str]:
    if isinstance(hb, HarfBuzzC):
        return hb.shape_names(text, features)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.direction = "ltr"
    buf.script = "Latn"
    buf.language = "en"
    hb.shape(font, buf, features or {})
    return [font.glyph_to_string(info.codepoint) for info in buf.glyph_infos]


def trace_names(names: list[str]) -> list[str]:
    # Other glyphs may carry the source text or be internal intermediates.
    # The observable trace glyphs must still match in order, exactly once.
    return [name for name in names if name.startswith("trace_")]


def assert_program(hb, font, program: str, context: str) -> None:
    expected_steps = interpret(program)
    expected = [step.trace_name for step in expected_steps]
    actual_all = shape_names(hb, font, program)
    actual = trace_names(actual_all)
    if actual != expected:
        raise AssertionError(
            f"{context}: {program!r}\n"
            f"  expected trace: {expected}\n"
            f"  actual trace:   {actual}\n"
            f"  all glyphs:     {actual_all}"
        )


def programs_to_check():
    # Fixed visible example, all loads, and every prior state/operand pair for
    # addition and XOR. A leading load establishes each prior state.
    yield "=F +1 ? +7 ^3", "required example"
    for h in HEX:
        yield f"={h}", f"load {h}"
        yield f"+{h}", f"initial add {h}"
        yield f"^{h}", f"initial xor {h}"
    yield "?", "initial zero-test"
    for prior in HEX:
        for operand in HEX:
            yield f"={prior} +{operand}", f"addition {prior}+{operand}"
            yield f"={prior} ^{operand}", f"xor {prior}^{operand}"

    # Exercise both conditional paths and every skipped opcode, including ?.
    for prior in HEX:
        for skipped in ("=0", "+F", "^A", "?"):
            yield f"={prior} ? {skipped} +1", f"zero-test {prior}, skip {skipped}"

    # Longer mixtures stress interactions across state changes and skips.
    rng = random.Random(0x47535542)
    atoms = [f"={h}" for h in HEX] + [f"+{h}" for h in HEX] + [f"^{h}" for h in HEX] + ["?"]
    for case in range(24):
        tokens = [rng.choice(atoms) for _ in range(80)]
        yield " ".join(tokens), f"long deterministic program {case + 1}"


def check_source_preserved_when_feature_off(hb, font) -> None:
    sample = "=F +1 ? +7 ^3"
    # Execution is carried by contextual alternates. With calt disabled, the
    # source glyphs should remain literal.
    names = shape_names(hb, font, sample, {"calt": False})
    if trace_names(names):
        raise AssertionError(f"calt-disabled shaping still emitted trace glyphs: {names}")
    if isinstance(hb, HarfBuzzC):
        expected = [hb.nominal_glyph_name(ord(ch)) for ch in sample]
    else:
        expected = [font.glyph_to_string(font.get_nominal_glyph(ord(ch))) for ch in sample]
    if names != expected:
        raise AssertionError(
            "with calt disabled, source glyphs were not preserved\n"
            f"  expected: {expected}\n  actual:   {names}"
        )


class _GlyphInfo(ctypes.Structure):
    _fields_ = [("codepoint", ctypes.c_uint32), ("mask", ctypes.c_uint32),
                ("cluster", ctypes.c_uint32), ("var1", ctypes.c_uint32),
                ("var2", ctypes.c_uint32)]


class _Feature(ctypes.Structure):
    _fields_ = [("tag", ctypes.c_uint32), ("value", ctypes.c_uint32),
                ("start", ctypes.c_uint32), ("end", ctypes.c_uint32)]


class HarfBuzzC:
    """Small direct binding for a HarfBuzz shared library; needs fontTools."""
    def __init__(self, library: str, font_path: Path):
        from fontTools.ttLib import TTFont

        self._dll_dir = os.add_dll_directory(str(Path(library).resolve().parent)) if os.name == "nt" else None
        self.lib = ctypes.CDLL(str(Path(library).resolve()))
        L = self.lib
        voidp = ctypes.c_void_p
        L.hb_blob_create.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.c_int, voidp, voidp]
        L.hb_blob_create.restype = voidp
        L.hb_blob_destroy.argtypes = [voidp]
        L.hb_face_create.argtypes = [voidp, ctypes.c_uint]
        L.hb_face_create.restype = voidp
        L.hb_face_get_upem.argtypes = [voidp]
        L.hb_face_get_upem.restype = ctypes.c_uint
        L.hb_face_destroy.argtypes = [voidp]
        L.hb_font_create.argtypes = [voidp]
        L.hb_font_create.restype = voidp
        L.hb_font_destroy.argtypes = [voidp]
        L.hb_ot_font_set_funcs.argtypes = [voidp]
        L.hb_font_set_scale.argtypes = [voidp, ctypes.c_int, ctypes.c_int]
        L.hb_font_get_glyph_name.argtypes = [voidp, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint]
        L.hb_font_get_glyph_name.restype = ctypes.c_int
        L.hb_font_get_nominal_glyph.argtypes = [voidp, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        L.hb_font_get_nominal_glyph.restype = ctypes.c_int
        L.hb_buffer_create.restype = voidp
        L.hb_buffer_destroy.argtypes = [voidp]
        L.hb_buffer_add_utf8.argtypes = [voidp, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.c_int]
        L.hb_buffer_set_direction.argtypes = [voidp, ctypes.c_int]
        L.hb_buffer_set_script.argtypes = [voidp, ctypes.c_uint32]
        L.hb_buffer_set_language.argtypes = [voidp, voidp]
        L.hb_buffer_get_length.argtypes = [voidp]
        L.hb_buffer_get_length.restype = ctypes.c_uint
        L.hb_buffer_get_glyph_infos.argtypes = [voidp, ctypes.POINTER(ctypes.c_uint)]
        L.hb_buffer_get_glyph_infos.restype = ctypes.POINTER(_GlyphInfo)
        L.hb_language_from_string.argtypes = [ctypes.c_char_p, ctypes.c_int]
        L.hb_language_from_string.restype = ctypes.c_void_p
        L.hb_shape.argtypes = [voidp, voidp, ctypes.POINTER(_Feature), ctypes.c_uint]
        with TTFont(str(font_path)) as ttfont:
            self.glyph_order = ttfont.getGlyphOrder()
        self.data = font_path.read_bytes()
        # MEMORY_MODE_DUPLICATE makes HarfBuzz own a copy of the input bytes.
        self.blob = self.face = self.font = None
        try:
            self.blob = L.hb_blob_create(self.data, len(self.data), 0, None, None)
            self.face = L.hb_face_create(self.blob, 0)
            self.font = L.hb_font_create(self.face)
            L.hb_ot_font_set_funcs(self.font)
            upem = L.hb_face_get_upem(self.face)
            L.hb_font_set_scale(self.font, upem, upem)
            self.language = L.hb_language_from_string(b"en", 2)
        except Exception:
            self.close()
            raise

    def close(self):
        if getattr(self, "font", None):
            self.lib.hb_font_destroy(self.font)
            self.font = None
        if getattr(self, "face", None):
            self.lib.hb_face_destroy(self.face)
            self.face = None
        if getattr(self, "blob", None):
            self.lib.hb_blob_destroy(self.blob)
            self.blob = None
        if getattr(self, "_dll_dir", None):
            self._dll_dir.close()
            self._dll_dir = None

    @staticmethod
    def _tag(tag: str) -> int:
        return int.from_bytes(tag.encode("ascii"), "big")

    def _glyph_name(self, glyph_id: int) -> str:
        if glyph_id < len(self.glyph_order):
            return self.glyph_order[glyph_id]
        buf = ctypes.create_string_buffer(128)
        if self.lib.hb_font_get_glyph_name(self.font, glyph_id, buf, len(buf)):
            return buf.value.decode("ascii", errors="replace")
        return f"gid{glyph_id}"

    def nominal_glyph_name(self, codepoint: int) -> str:
        glyph_id = ctypes.c_uint32()
        if not self.lib.hb_font_get_nominal_glyph(self.font, codepoint, ctypes.byref(glyph_id)):
            return ".notdef"
        return self._glyph_name(glyph_id.value)

    def shape_names(self, text: str, features=None) -> list[str]:
        L = self.lib
        buf = L.hb_buffer_create()
        try:
            encoded = text.encode("utf-8")
            L.hb_buffer_add_utf8(buf, encoded, len(encoded), 0, len(encoded))
            L.hb_buffer_set_direction(buf, 4)  # HB_DIRECTION_LTR
            L.hb_buffer_set_script(buf, self._tag("Latn"))
            L.hb_buffer_set_language(buf, self.language)
            feature_list = []
            for tag, enabled in (features or {}).items():
                feature_list.append(_Feature(self._tag(tag), int(bool(enabled)), 0, 0xFFFFFFFF))
            if feature_list:
                array = (_Feature * len(feature_list))(*feature_list)
                L.hb_shape(self.font, buf, array, len(feature_list))
            else:
                L.hb_shape(self.font, buf, None, 0)
            length = ctypes.c_uint()
            infos = L.hb_buffer_get_glyph_infos(buf, ctypes.byref(length))
            return [self._glyph_name(infos[i].codepoint) for i in range(length.value)]
        finally:
            L.hb_buffer_destroy(buf)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", nargs="?", default="docs/glyphcpu.ttf", help="font to verify")
    parser.add_argument("--harfbuzz-library", help="HarfBuzz shared library path (direct ctypes backend)")
    args = parser.parse_args()
    font_path = Path(args.font)
    if not font_path.is_absolute():
        font_path = (Path(__file__).resolve().parent / font_path).resolve()
    if not font_path.is_file():
        print(f"FAIL: font not found: {font_path}", file=sys.stderr)
        return 1
    try:
        if args.harfbuzz_library:
            hb = HarfBuzzC(args.harfbuzz_library, font_path)
            font = None
        else:
            import uharfbuzz as hb
            data = font_path.read_bytes()
            face = hb.Face(data)
            font = hb.Font(face)
            hb.ot_font_set_funcs(font)
            font.scale = (face.upem, face.upem)
    except ImportError as exc:
        print(f"FAIL: {exc}; install uharfbuzz or pass --harfbuzz-library", file=sys.stderr)
        return 2
    except (OSError, RuntimeError) as exc:
        print(f"FAIL: could not initialize HarfBuzz backend: {exc}", file=sys.stderr)
        return 2

    try:
        count = 0
        for program, context in programs_to_check():
            assert_program(hb, font, program, context)
            count += 1
        check_source_preserved_when_feature_off(hb, font)
    except (AssertionError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    finally:
        if isinstance(hb, HarfBuzzC):
            hb.close()
    print(f"PASS: {count} HarfBuzz shaping cases; calt-off preserves source glyphs ({font_path})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
