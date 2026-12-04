#!/usr/bin/env python3
"""Build the original glyphcpu state-tracing OpenType font."""

from __future__ import annotations

from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "glyphcpu.ttf"
UPM = 1000
HEX_DIGITS = "0123456789ABCDEF"

# A compact, original 5x7 bitmap alphabet.  Each set bit is drawn as a small
# filled square, so the resulting font contains only paths made by this script.
PIXELS = {
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "10000", "11110", "00001", "00001", "11110"),
    "6": ("01110", "10000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "=": ("00000", "00000", "11111", "00000", "11111", "00000", "00000"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "^": ("00100", "01010", "10001", "00000", "00000", "00000", "00000"),
    "?": ("01110", "10001", "00001", "00010", "00100", "00000", "00100"),
    "[": ("01110", "01000", "01000", "01000", "01000", "01000", "01110"),
    "]": ("01110", "00010", "00010", "00010", "00010", "00010", "01110"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
}

OPS = {"=": "set", "+": "add", "^": "xor", "?": "skip"}
TRACE_STATES = [*HEX_DIGITS, "wait", "skip"]


def glyph_name(ch: str) -> str:
    return {" ": "space", "=": "equal", "+": "plus", "^": "asciicircum", "?": "question"}.get(ch, "uni%04X" % ord(ch))


def draw_text(pen: TTGlyphPen, text: str, scale: int = 70, gap: int = 18) -> int:
    x = 0
    y_base = 180
    for ch in text:
        rows = PIXELS.get(ch)
        if rows is None:
            x += 5 * scale + gap
            continue
        for row_idx, row in enumerate(rows):
            y = y_base + (6 - row_idx) * scale
            for col_idx, bit in enumerate(row):
                if bit == "1":
                    x0, y0 = x + col_idx * scale, y
                    pen.moveTo((x0, y0))
                    pen.lineTo((x0 + scale - 8, y0))
                    pen.lineTo((x0 + scale - 8, y0 + scale - 8))
                    pen.lineTo((x0, y0 + scale - 8))
                    pen.closePath()
        x += 5 * scale + gap
    return x


def make_glyph(text: str, scale: int = 70, gap: int = 18):
    pen = TTGlyphPen(None)
    advance = draw_text(pen, text, scale, gap)
    return pen.glyph(), advance


def result(acc: int, pending: bool, op: str, value: int) -> str:
    if pending:
        return "skip"
    if op == "set":
        acc = value
    elif op == "add":
        acc = (acc + value) & 15
    elif op == "xor":
        acc ^= value
    elif op == "skip" and acc == 0:
        return "wait"
    return HEX_DIGITS[acc]


def main() -> None:
    token_defs = []
    glyph_order = [".notdef", "space"]
    cmap = {ord(" "): "space"}
    for ch in HEX_DIGITS + "=+^?":
        name = glyph_name(ch)
        glyph_order.append(name)
        cmap[ord(ch)] = name
    for op_char, op_name in OPS.items():
        if op_name == "skip":
            token_defs.append((op_name, "0", "question", "wait"))
            continue
        for digit in HEX_DIGITS:
            token = f"tok_{op_name}_{digit}"
            initial = result(0, False, op_name, int(digit, 16))
            token_defs.append((op_name, digit, token, initial))
            glyph_order.append(token)
            glyph_order.append(f"seed_{token}")
    glyph_order.append("seed_question")
    trace_names = {state: f"trace_{state}" for state in TRACE_STATES}
    glyph_order.extend(trace_names.values())
    glyph_order = list(dict.fromkeys(glyph_order))

    glyphs = {".notdef": TTGlyphPen(None).glyph(), "space": TTGlyphPen(None).glyph()}
    metrics = {".notdef": (500, 0), "space": (300, 0)}
    for ch in HEX_DIGITS + "=+^?":
        name = glyph_name(ch)
        glyph, advance = make_glyph(ch)
        glyphs[name] = glyph
        metrics[name] = (advance, 0)
    # Each token gets an undrawn operand-ID seed. It records which token a
    # state lookup is processing without duplicating token contours.
    # Token glyphs retain the actual operator and operand in their outlines.
    for op_name, digit, token, _ in token_defs:
        glyphs[f"seed_{token}"] = TTGlyphPen(None).glyph()
        metrics[f"seed_{token}"] = (0, 0)
        if token == "question":
            continue
        op_char = next(ch for ch, name in OPS.items() if name == op_name)
        op_glyph, digit_glyph = glyph_name(op_char), glyph_name(digit)
        op_advance = metrics[op_glyph][0]
        pen = TTGlyphPen(glyphs)
        pen.addComponent(op_glyph, (1, 0, 0, 1, 0, 0))
        pen.addComponent(digit_glyph, (1, 0, 0, 1, op_advance, 0))
        glyphs[token] = pen.glyph()
        metrics[token] = (op_advance + metrics[digit_glyph][0], 0)
    for state, name in trace_names.items():
        label = {"wait": "[0?]", "skip": "[0-]"}.get(state, f"[{state}]")
        glyph, advance = make_glyph(label, scale=43, gap=10)
        glyphs[name] = glyph
        metrics[name] = (advance + 24, 0)

    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=850, descent=-220)
    fb.setupNameTable({
        "familyName": "GlyphCPU Trace",
        "styleName": "Regular",
        "uniqueFontIdentifier": "GlyphCPU Trace 1.0",
        "fullName": "GlyphCPU Trace",
        "psName": "GlyphCPUTrace-Regular",
        "version": "Version 1.0",
    })
    fb.setupOS2(sTypoAscender=850, sTypoDescender=-220, usWinAscent=850, usWinDescent=220)
    fb.setupPost()
    fb.setupMaxp()

    fea = ["lookup ParseTokens {"]
    for op_char, op_name in OPS.items():
        if op_name == "skip":
            continue
        for digit in HEX_DIGITS:
            fea.append(f"  sub {glyph_name(op_char)} {glyph_name(digit)} by tok_{op_name}_{digit};")
    fea.append("} ParseTokens;")
    fea.append("lookup InitializeTrace {")
    for _, _, token, _ in token_defs:
        fea.append(f"  sub {token} by {token} seed_{token};")
    fea.append("} InitializeTrace;")
    token_class = " ".join(token for _, _, token, _ in token_defs)
    seed_glyphs = [f"seed_{token}" for _, _, token, _ in token_defs]
    seed_class = " ".join(seed_glyphs)
    fea.append(f"@Tokens = [{token_class}];")
    fea.append(f"@Seeds = [{seed_class}];")
    states = [*HEX_DIGITS, "wait"]
    previous_classes = {}
    for previous in states:
        # A previous seed belongs to the state produced by executing its
        # token from zero. The first token therefore dispatches identically
        # before it is converted to a visible trace glyph.
        acc = int(previous, 16) if previous in HEX_DIGITS else 0
        pending = previous == "wait"
        members = [trace_names[previous]]
        if previous == "0":
            members.append(trace_names["skip"])
        for _, _, token, initial in token_defs:
            if initial == previous:
                members.append(f"seed_{token}")
        class_name = f"@Previous_{previous}"
        previous_classes[previous] = class_name
        fea.append(f"{class_name} = [{' '.join(members)}];")

    for previous in states:
        acc = int(previous, 16) if previous in HEX_DIGITS else 0
        pending = previous == "wait"
        fea.append(f"lookup State_{previous} {{")
        for op_name, digit, token, _ in token_defs:
            new_state = result(acc, pending, op_name, int(digit, 16))
            fea.append(f"  sub seed_{token} by {trace_names[new_state]};")
        fea.append(f"}} State_{previous};")

    # The token class guards each contextual dispatch; State_H replaces the
    # current operand-ID seed in place with its resulting visible trace.
    fea.append("lookup PropagateState {")
    for previous in states:
        fea.append(
            f"  sub {previous_classes[previous]} space @Tokens @Seeds' lookup State_{previous};"
        )
    fea.append("} PropagateState;")
    # The first token has no preceding instruction, so its seed remains here
    # until this final lookup turns it into the initial-from-zero trace.
    fea.append("lookup DefaultTrace {")
    for op_name, digit, token, initial in token_defs:
        fea.append(f"  sub seed_{token} by {trace_names[initial]};")
    fea.append("} DefaultTrace;")
    fea.append("feature calt { lookup ParseTokens; lookup InitializeTrace; lookup PropagateState; lookup DefaultTrace; } calt;")
    addOpenTypeFeaturesFromString(fb.font, "\n".join(fea))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    fb.font.save(OUT)
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
