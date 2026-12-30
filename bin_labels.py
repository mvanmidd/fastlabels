"""Make labels for one multi-compartment bin: python bin_labels.py bins/m2-m3.csv

The bin CSV lists what goes in each compartment (row, col, span + item columns). Every item must exist in the
inventory (final-csv/). Rows sharing a row/col share a compartment but still get individual labels.

Writes to final-labels/, as PNG and as a PDF (print the PDF at 100% / "actual size"):
  page 1: individual labels, 3 per cell of an Avery 5160 sheet (2.625 x 1 in, 30 per sheet)
  page 2: bin label in two sizes, and a compartment map
"""
import csv
import glob
import os
import sys

from PIL import Image, ImageDraw, ImageFont

from render_parts import render

DPI = 600
FIELDS = ("category", "subcat", "style", "gauge", "length")
OUTDIR = "final-labels"
ICON_DIR = "img/rendered"

# Avery 5160 geometry, inches
SHEET_MARGIN = (0.1875, 0.5)
CELL = (2.625, 1.0)
CELL_PITCH = (2.75, 1.0)
SHEET_CELLS = (3, 10)
LABELS_PER_CELL = 3

BLACK, GREY, CUT = "#000000", "#444444", "#b5b5b5"


def px(inches):
    return round(inches * DPI)


def font(size_in, bold=False):
    return ImageFont.truetype("SourceSansPro-%s.ttf" % ("Semibold" if bold else "Regular"), px(size_in))


def fit_text(draw, xy, text, width, size, bold=False, fill=BLACK, anchor="ma"):
    """Draw text at xy, shrinking it if needed to fit within width inches."""
    f = font(size, bold)
    if f.getlength(text) > px(width):
        f = font(size * px(width) / f.getlength(text) * 0.99, bold)
    draw.text((px(xy[0]), px(xy[1])), text, font=f, fill=fill, anchor=anchor)


def paste_icon(im, icon, box):
    """Scale icon to fit and center it in box = (x, y, w, h) inches."""
    x, y, w, h = (px(v) for v in box)
    s = min(w / icon.width, h / icon.height)
    icon = icon.resize((round(icon.width * s), round(icon.height * s)), Image.LANCZOS)
    im.paste(icon, (x + (w - icon.width) // 2, y + (h - icon.height) // 2), icon)


def load_inventory():
    """Map item key -> notes"""
    keys = {}
    for path in glob.glob("final-csv/*.csv"):
        with open(path, newline="") as f:
            keys.update((tuple(r[k] for k in FIELDS), r["notes"]) for r in csv.DictReader(f))
    return keys


def load_bin(path):
    with open(path, newline="") as f:
        items = list(csv.DictReader(f))
    inventory = load_inventory()
    missing = [i for i in items if tuple(i[k] for k in FIELDS) not in inventory]
    if missing:
        sys.exit("Not in inventory: %s" % missing)
    for i in items:
        i["notes"] = inventory[tuple(i[k] for k in FIELDS)]
    return items


def icon_for(item):
    os.makedirs(ICON_DIR, exist_ok=True)
    name = " ".join(item[k] for k in ("gauge", "length", "style", "subcat", "category") if item[k])
    path = os.path.join(ICON_DIR, name + ".png")
    if not os.path.exists(path):
        im = render(item)
        im.thumbnail((700, 700), Image.LANCZOS)
        im.save(path)
    return Image.open(path).convert("RGBA")


def header(item):
    return " x ".join(filter(None, (item["gauge"], item["length"])))


def describe(item):
    """Two short lines: what it is, what it's made of."""
    cat, sub, style = item["category"], item["subcat"], item["style"]
    if not style and "stainless" in item["notes"]:
        style = "stainless"
    if cat == "misc":
        return "misc", ""
    if sub == "assorted":
        return {"washer": "washers", "machine screw": "assorted screws"}[cat], style
    if cat == "heat set insert":
        return cat, "brass"
    if cat == "standoff":
        return f"{sub} standoff", style
    if cat == "machine screw":
        return ("socket head screw" if sub == "socket" else f"{sub} screw"), style
    if "nylon" in sub:
        return "flat washer", style or "white nylon"
    return f"{sub} {cat}", style


def draw_label(im, item, x, y, w, h):
    d = ImageDraw.Draw(im)
    cx, tw = x + w / 2, w - 0.1
    fit_text(d, (cx, y + 0.06), header(item), tw, 0.155, bold=True)
    paste_icon(im, icon_for(item), (x + 0.07, y + 0.255, w - 0.14, 0.37))
    kind, material = describe(item)
    fit_text(d, (cx, y + 0.655), kind, tw, 0.105)
    fit_text(d, (cx, y + 0.77), material, tw, 0.105, fill=GREY)


def label_sheets(items):
    per_sheet = SHEET_CELLS[0] * SHEET_CELLS[1] * LABELS_PER_CELL
    w, h = CELL[0] / LABELS_PER_CELL, CELL[1]
    for start in range(0, len(items), per_sheet):
        im = Image.new("RGB", (px(8.5), px(11)), "white")
        d = ImageDraw.Draw(im)
        for n, item in enumerate(items[start : start + per_sheet]):
            cell, slot = divmod(n, LABELS_PER_CELL)
            row, col = divmod(cell, SHEET_CELLS[0])
            x = SHEET_MARGIN[0] + col * CELL_PITCH[0] + slot * w
            y = SHEET_MARGIN[1] + row * CELL_PITCH[1]
            draw_label(im, item, x, y, w, h)
            # Cut ticks at the label's corners
            for cx in (x, x + w):
                for y0, y1 in ((y, y + 0.05), (y + h - 0.05, y + h)):
                    d.line([px(cx), px(y0), px(cx), px(y1)], fill=CUT, width=2)
            for cy in (y, y + h):
                for x0, x1 in ((x, x + 0.05), (x + w - 0.05, x + w)):
                    d.line([px(x0), px(cy), px(x1), px(cy)], fill=CUT, width=2)
        yield im


def item_types(items):
    """Group items into the kinds shown on the bin label: [(name, icon item, [gauges])]"""
    groups = {}
    for i in items:
        cat = i["category"]
        if cat == "machine screw" and i["subcat"] == "assorted":
            name = "misc"
        elif cat == "machine screw":
            name = "socket screws" if i["subcat"] == "socket" else "pan head screws"
        elif cat == "standoff":
            name = i["style"].split()[-1] + " standoffs"
        elif cat == "heat set insert":
            name = "heat set inserts"
        else:
            name = {"nut": "hex nuts", "washer": "washers"}.get(cat, cat)
        groups.setdefault(name, []).append(i)
    out = []
    for name, members in groups.items():
        gauges = sorted({m["gauge"] for m in members}, key=lambda g: float(g[1:]))
        # A mid-length male-female standoff / screw makes the most recognizable icon
        pool = [m for m in members if m["subcat"] == "M-F"] or members
        out.append((name, pool[len(pool) // 2] if members[0]["length"] else pool[0], gauges))
    return out


def draw_bin_label(im, items, title, x, y, w):
    """Bin label, 2:1 aspect, w inches wide."""
    s = w / 4
    d = ImageDraw.Draw(im)
    d.rectangle([px(x), px(y), px(x + w), px(y + w / 2)], outline=CUT, width=2)
    fit_text(d, (x + w / 2, y + 0.0 * s), title, w - 0.2, 0.42 * s, bold=True)
    types = item_types(items)
    rows = 1 if len(types) <= 4 else 2
    cols = -(-len(types) // rows)
    icon_h = 0.38 if rows == 2 else 0.8
    top = 0.53 if rows == 2 else 0.68
    cw = (w - 0.1 * s) / cols
    for n, (name, icon_item, gauges) in enumerate(types):
        row, col = divmod(n, cols)
        cx, cy = x + 0.05 * s + col * cw, y + (top + row * 0.73) * s
        paste_icon(im, icon_for(icon_item), (cx + 0.12 * s, cy, cw - 0.24 * s, icon_h * s))
        fit_text(d, (cx + cw / 2, cy + icon_h * s), name, cw - 0.06 * s, 0.13 * s, bold=True)
        fit_text(d, (cx + cw / 2, cy + (icon_h + 0.13) * s), " · ".join(gauges), cw - 0.06 * s, 0.12 * s, fill=GREY)


def draw_map(im, items, x, y, w, row_h):
    d = ImageDraw.Draw(im)
    ncols = max(int(i["col"]) + int(i["span"]) - 1 for i in items)
    cw = w / ncols
    comps = {}
    for row in range(1, max(int(i["row"]) for i in items) + 1):  # outline every compartment, used or not
        for col in range(1, ncols + 1):
            if not any(int(i["row"]) == row and int(i["col"]) <= col < int(i["col"]) + int(i["span"]) for i in items):
                comps[row, col, 1] = []
    for i in items:
        comps.setdefault((int(i["row"]), int(i["col"]), int(i["span"])), []).append(i)
    for (row, col, span), members in comps.items():
        x0, y0, bw = x + (col - 1) * cw, y + (row - 1) * row_h, cw * span
        d.rectangle([px(x0), px(y0), px(x0 + bw), px(y0 + row_h)], outline=GREY, width=3)
        n = len(members)
        h = (row_h - 0.06) / max(n, 2)
        top = y0 + 0.03 + (row_h - 0.06 - n * h) / 2
        for k, item in enumerate(members):
            cy = top + k * h
            icon_h = h - 0.25
            fit_text(d, (x0 + bw / 2, cy), header(item), bw - 0.08, 0.11, bold=True)
            paste_icon(im, icon_for(item), (x0 + 0.1, cy + 0.125, bw - 0.2, icon_h))
            kind, material = describe(item)
            short = " ".join(filter(None, (material.replace("black ", "blk ").replace("white ", "wht "),
                                            kind.replace("head screw", "head").replace("socket head", "socket")
                                            .replace("flat washer", "washer").replace("hex nut", "nut")
                                            .replace("heat set insert", "insert"))))
            fit_text(d, (x0 + bw / 2, cy + h - 0.12), short, bw - 0.08, 0.08, fill=GREY)


def bin_page(items, title):
    im = Image.new("RGB", (px(8.5), px(11)), "white")
    draw_bin_label(im, items, title, 1.25, 0.4, 6)
    draw_bin_label(im, items, title, 2.25, 3.6, 4)
    draw_map(im, items, 0.3, 5.85, 7.9, 1.15)
    return im


def main(path):
    items = load_bin(path)
    name = os.path.splitext(os.path.basename(path))[0]
    title = name.upper().replace("-", " – ") + " hardware"  # m2-m3.csv -> "M2 – M3 hardware"
    sheets = list(label_sheets(items))
    pages = [(f"{name} labels" + (f" {n + 1}" if len(sheets) > 1 else ""), s) for n, s in enumerate(sheets)]
    pages.append((f"{name} bin label", bin_page(items, title)))
    for label, im in pages:
        im.save(f"{OUTDIR}/final - {label}.png", dpi=(DPI, DPI))
    ims = [im for _, im in pages]
    ims[0].save(f"{OUTDIR}/final - {name}.pdf", save_all=True, append_images=ims[1:], resolution=DPI, quality=95)
    print(f"{len(items)} labels, {len({(i['row'], i['col']) for i in items})} compartments, {len(pages)} pages")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
