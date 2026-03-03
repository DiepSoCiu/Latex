"""
Recolor PDFs by replacing color values in XObject content streams.

Usage:
  recolor_pdf <file> <color>                   # single file
  recolor_pdf <file> <color> <output>
  recolor_pdf <folder> <color>                 # batch folder
  recolor_pdf <folder> <color> <output_folder>

  recolor_pdf theme <name>                     # đổi theme LaTeX project
  recolor_pdf theme <name> --project <dir>     # chỉ định project dir

Themes: green, red, blue, purple, orange, teal, brown
Colors: RGB "108,52,196" hoặc hex "#6c34c4"
"""

import fitz
import re
import os
import sys
import shutil
from pathlib import Path


THEMES = {
    "green":  (34,  77,  68),
    "pink":   (230, 143, 162),
    "red":    (140, 30,  30),
    "blue":   (18,  60, 120),
    "purple": (72,  30, 110),
    "orange": (150, 70,  15),
    "teal":   (15,  90,  90),
    "brown":  (90,  50,  20),
    "black":  (0,   0,   0),
}


def hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i+2], 16) / 255.0 for i in (0, 2, 4))


def csv_to_rgb(csv_color):
    return tuple(int(x.strip()) / 255.0 for x in csv_color.split(","))


def parse_color(color_str):
    if color_str.startswith("#"):
        return hex_to_rgb(color_str)
    return csv_to_rgb(color_str)


def is_white(r, g, b, threshold=0.95):
    return (0.299 * r + 0.587 * g + 0.114 * b) >= threshold


def is_gray(r, g, b, threshold=0.05):
    return max(abs(r-g), abs(g-b), abs(r-b)) <= threshold


def blend_with_theme(r, g, b, dst_rgb: tuple) -> bytes:
    dr, dg, db = dst_rgb
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    nr = dr + (1.0 - dr) * lum
    ng = dg + (1.0 - dg) * lum
    nb = db + (1.0 - db) * lum
    return f"{nr:.5f} {ng:.5f} {nb:.5f}".encode()


def replace_colors_in_stream(data: bytes, dst_rgb: tuple) -> bytes:
    dr, dg, db = dst_rgb
    dst_str = f"{dr:.5f} {dg:.5f} {db:.5f}".encode()

    def replacer(m):
        try:
            r, g, b = float(m.group(1)), float(m.group(2)), float(m.group(3))
        except:
            return m.group(0)
        op = m.group(4)
        if is_white(r, g, b):
            return m.group(0)
        if is_gray(r, g, b):
            return blend_with_theme(r, g, b, dst_rgb) + b" " + op
        return dst_str + b" " + op

    pattern = rb'([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([sS][cCgG]|[rR][gG])'
    data = re.sub(pattern, replacer, data, flags=re.DOTALL)

    # Grayscale g/G → convert sang rg/RG với cùng logic blend_with_theme
    def replacer_gray(m):
        try:
            val = float(m.group(1))
        except:
            return m.group(0)
        op = m.group(2)
        if val >= 0.95:
            return m.group(0)
        new_op = b"rg" if op == b"g" else b"RG"
        return blend_with_theme(val, val, val, dst_rgb) + b" " + new_op

    pattern_gray = rb'([\d.]+)\s+([gG])\b'
    data = re.sub(pattern_gray, replacer_gray, data)

    return data


def process_pdf(input_path: str, output_path: str, theme_rgb: tuple):
    doc = fitz.open(input_path)
    for page in doc:
        for item in page.get_xobjects():
            xref = item[0]
            data = doc.xref_stream(xref)
            if data:
                new_data = replace_colors_in_stream(data, theme_rgb)
                if new_data != data:
                    doc.update_stream(xref, new_data)
        for x in page.get_contents():
            data = doc.xref_stream(x)
            if data:
                new_data = replace_colors_in_stream(data, theme_rgb)
                if new_data != data:
                    doc.update_stream(x, new_data)
    doc.save(output_path, garbage=4, deflate=True)
    doc.close()


def batch(input_folder: str, output_folder: str, theme_rgb: tuple):
    os.makedirs(output_folder, exist_ok=True)
    pdfs = list(Path(input_folder).rglob("*.pdf"))
    print(f"Found {len(pdfs)} PDF files...")
    for i, pdf in enumerate(pdfs, 1):
        rel = pdf.relative_to(input_folder)
        out = Path(output_folder) / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        process_pdf(str(pdf), str(out), theme_rgb)
        print(f"[{i}/{len(pdfs)}] {rel}")

    for f in Path(input_folder).rglob("*"):
        if f.is_file() and f.suffix.lower() not in (".pdf",):
            rel = f.relative_to(input_folder)
            out = Path(output_folder) / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(f), str(out))

    print(f"Done! Output: {output_folder}")


def cmd_theme(theme_name: str, project_dir: str):
    if theme_name not in THEMES:
        print(f"Unknown theme: {theme_name}")
        print(f"Available: {', '.join(THEMES)}")
        sys.exit(1)

    r, g, b = THEMES[theme_name]
    color_rgb = (r / 255.0, g / 255.0, b / 255.0)
    project = Path(project_dir).resolve()
    src = project / "imgs"
    dst = project / "imgs_themed"

    if not src.exists():
        print(f"Error: {src} not found")
        sys.exit(1)

    print(f"Theme : {theme_name} ({r},{g},{b})")
    print(f"Source: {src}")
    print(f"Output: {dst}")

    if dst.exists():
        print("Removing old imgs_themed/ ...")
        shutil.rmtree(dst)

    batch(str(src), str(dst), color_rgb)
    print(f"\nTheme '{theme_name}' applied! Run: pdflatex main.tex")


if __name__ == "__main__":
    args = sys.argv[1:]

    if args and args[0] == "theme":
        if len(args) < 2:
            print("Usage: recolor_pdf theme <name> [--project <dir>]")
            print(f"Themes: {', '.join(THEMES)}")
            sys.exit(1)
        theme_name = args[1]
        project_dir = "."
        if "--project" in args:
            idx = args.index("--project")
            project_dir = args[idx + 1]
        cmd_theme(theme_name, project_dir)
        sys.exit(0)

    if len(args) < 2:
        print(__doc__)
        sys.exit(1)

    path_in  = args[0]
    color    = parse_color(args[1])
    path_out = args[2] if len(args) > 2 else None

    if os.path.isdir(path_in):
        out_folder = path_out or path_in.rstrip("/") + "_themed"
        batch(path_in, out_folder, color)
    elif os.path.isfile(path_in):
        out_file = path_out or path_in.replace(".pdf", "_themed.pdf")
        process_pdf(path_in, out_file, color)
        print(f"Saved: {out_file}")
    else:
        print(f"Error: '{path_in}' not found")
        sys.exit(1)