#!/usr/bin/env python3
"""Download public-domain epics and write reader JSON into books/."""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOKS = ROOT / "books"
CACHE = Path("/tmp/gutenberg")

SOURCES = [
    {
        "id": "iliad",
        "title": "The Iliad",
        "author": "Homer",
        "translator": "Samuel Butler",
        "form": "prose",
        "year": "c. 8th century BCE",
        "blurb": "The anger of Achilles, and the war that gathers around Troy.",
        "accent": "#8c3a2f",
        "gutenberg": 2199,
        "url": "https://www.gutenberg.org/cache/epub/2199/pg2199.txt",
        "heading": re.compile(r"^BOOK ([IVXLC]+)\.?$", re.I),
        "stop": None,
    },
    {
        "id": "odyssey",
        "title": "The Odyssey",
        "author": "Homer",
        "translator": "Samuel Butler",
        "form": "prose",
        "year": "c. 8th century BCE",
        "blurb": "Odysseus tries to reach Ithaca, and the house he left behind.",
        "accent": "#1f4e5f",
        "gutenberg": 1727,
        "url": "https://www.gutenberg.org/cache/epub/1727/pg1727.txt",
        "heading": re.compile(r"^BOOK ([IVXLC]+)\.?$", re.I),
        "stop": re.compile(r"^FOOTNOTES:?$", re.I),
    },
    {
        "id": "aeneid",
        "title": "The Aeneid",
        "author": "Virgil",
        "translator": "John Dryden",
        "form": "verse",
        "year": "19 BCE",
        "blurb": "Aeneas carries the remnant of Troy toward a new city.",
        "accent": "#6b4c2a",
        "gutenberg": 228,
        "url": "https://www.gutenberg.org/cache/epub/228/pg228.txt",
        "heading": re.compile(r"^BOOK\s+([IVXLC]+)$", re.I),
        "stop": None,
    },
    {
        "id": "beowulf",
        "title": "Beowulf",
        "author": "Anonymous",
        "translator": "J. Lesslie Hall",
        "form": "verse",
        "year": "c. 700–1000",
        "blurb": "A Geat crosses the sea to fight Grendel, and later a dragon.",
        "accent": "#2f4a3a",
        "gutenberg": 16328,
        "url": "https://www.gutenberg.org/cache/epub/16328/pg16328.txt",
        "heading": re.compile(r"^([IVXLC]+)\.$"),
        "stop": re.compile(r"^ADDENDA\.?$", re.I),
        "start_after": "BEOWULF.",
    },
    {
        "id": "paradise-lost",
        "title": "Paradise Lost",
        "author": "John Milton",
        "translator": None,
        "form": "verse",
        "year": "1667",
        "blurb": "The fall of Satan, and of Adam and Eve, told in blank verse.",
        "accent": "#3d3358",
        "gutenberg": 26,
        "url": "https://www.gutenberg.org/cache/epub/26/pg26.txt",
        "heading": re.compile(r"^Book ([IVXLC]+)$"),
        "stop": re.compile(r"^Transcriber.?s Notes$", re.I),
    },
    {
        "id": "song-of-roland",
        "title": "The Song of Roland",
        "author": "Anonymous",
        "translator": "C. K. Scott Moncrieff",
        "form": "verse",
        "year": "c. 1100",
        "blurb": "Roland holds the pass at Roncevaux while Charles marches home.",
        "accent": "#7a3030",
        "gutenberg": 391,
        "url": "https://www.gutenberg.org/cache/epub/391/pg391.txt",
        "heading": re.compile(r"^([IVXLC]+)$"),
        "stop": None,
        "keep_tail": "SO ENDS THE TALE WHICH TUROLD HATH CONCEIVED.",
    },
]

ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_to_int(value: str) -> int:
    total = 0
    prev = 0
    for char in reversed(value.upper()):
        current = ROMAN[char]
        if current < prev:
            total -= current
        else:
            total += current
            prev = current
    return total


def fetch(url: str, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists() or dest.stat().st_size < 1000:
        req = urllib.request.Request(url, headers={"User-Agent": "epic-reader-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as response:
            dest.write_bytes(response.read())
    return dest.read_text(encoding="utf-8", errors="replace")


def gutenberg_body(text: str) -> str:
    start = re.search(r"\*\*\* START OF .+ \*\*\*", text)
    end = re.search(r"\*\*\* END OF .+ \*\*\*", text)
    if not start or not end:
        raise RuntimeError("Gutenberg markers missing")
    return text[start.end() : end.start()]


def clean_inline(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = text.replace("_", "")
    text = re.sub(r"\[Illustration[^\]]*\]", "", text)
    text = re.sub(r"\[(\d+)\]", "", text)
    # Footnote markers glued to punctuation: "abode.12 Telemachus"
    text = re.sub(r"([A-Za-z\"'”’\)\]])([.,;:!?])(\d{1,3})\b", r"\1\2", text)
    text = re.sub(r"([A-Za-z])(\d{1,3})\b", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def body_lines(raw: str, spec: dict) -> list[str]:
    lines = [line.rstrip() for line in gutenberg_body(raw).splitlines()]
    if spec.get("start_after"):
        marker = spec["start_after"]
        for index, line in enumerate(lines):
            if line.strip() == marker:
                lines = lines[index + 1 :]
                break
    if spec.get("stop"):
        stop_at = None
        for index, line in enumerate(lines):
            if spec["stop"].match(line.strip()):
                stop_at = index
        if stop_at is not None:
            lines = lines[:stop_at]
    return lines


def heading_indexes(lines: list[str], pattern: re.Pattern[str]) -> list[int]:
    hits = [i for i, line in enumerate(lines) if pattern.match(line.strip())]
    # Drop a table of contents: headings packed a few lines apart.
    kept = []
    for index, line_no in enumerate(hits):
        nxt = hits[index + 1] if index + 1 < len(hits) else None
        if nxt is not None and nxt - line_no <= 6:
            continue
        kept.append(line_no)
    # The body starts at the first chapter heading that is not part of the contents.
    # A few source headings are misnumbered, so keep document order after that point.
    numbered = []
    for line_no in kept:
        match = pattern.match(lines[line_no].strip())
        numbered.append((line_no, roman_to_int(match.group(1))))
    start = next((i for i, item in enumerate(numbered) if item[1] == 1), None)
    if start is None:
        return []
    return [line_no for line_no, _number in numbered[start:]]


def chapter_title(spec: dict, number: int, lines: list[str], start: int, end: int) -> tuple[str, str]:
    if spec["id"] == "song-of-roland":
        label = f"Laisse {number}"
    elif spec["id"] == "beowulf":
        label = f"Chapter {number}"
    else:
        label = f"Book {number}"

    subtitle = ""
    window = lines[start + 1 : end]
    index = 0
    while index < len(window) and not window[index].strip():
        index += 1
    if index >= len(window):
        return label, subtitle
    first = window[index].strip()
    if spec["id"] == "beowulf" and first.isupper() and len(first) < 90:
        subtitle = first.rstrip(".")
        return label, subtitle
    if spec["form"] == "prose" and not first.startswith(("“", '"')):
        chunk = []
        cursor = index
        while cursor < len(window) and window[cursor].strip():
            chunk.append(window[cursor].strip())
            cursor += 1
        candidate = clean_inline(" ".join(chunk))
        following = ""
        look = cursor
        while look < len(window) and not window[look].strip():
            look += 1
        follow_bits = []
        while look < len(window) and window[look].strip():
            follow_bits.append(window[look].strip())
            look += 1
        following = clean_inline(" ".join(follow_bits))
        dashed = "—" in candidate and 12 < len(candidate) < 800
        short_heading = 12 < len(candidate) < 280 and len(following) > max(80, len(candidate))
        caps_heading = candidate.isupper() and 8 < len(candidate) < 140
        if (dashed or short_heading or caps_heading) and not candidate.startswith("Sing,"):
            subtitle = candidate
    return label, subtitle


def prose_blocks(lines: list[str]) -> list[dict]:
    blocks: list[dict] = []
    paragraph: list[str] = []

    def flush() -> None:
        if not paragraph:
            return
        text = clean_inline(" ".join(paragraph))
        paragraph.clear()
        if text:
            blocks.append({"type": "p", "text": text})

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped in {"THE ARGUMENT.", "THE ARGUMENT"}:
            flush()
            continue
        paragraph.append(stripped)
    flush()
    return blocks


def verse_blocks(lines: list[str], spec: dict) -> list[dict]:
    blocks: list[dict] = []
    stanza: list[str] = []
    note: list[str] = []

    def flush_stanza() -> None:
        if not stanza:
            return
        cleaned = []
        for line in stanza:
            text = line.strip()
            text = re.sub(r"^\d+\s+", "", text)
            text = text.replace("_", "")
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                cleaned.append(text)
        stanza.clear()
        if cleaned:
            blocks.append({"type": "verse", "lines": cleaned})

    def flush_note() -> None:
        if not note:
            return
        text = clean_inline(" ".join(note))
        note.clear()
        if text:
            blocks.append({"type": "note", "text": text})

    in_note = False
    for line in lines:
        stripped = line.strip()
        if spec["id"] == "beowulf" and (stripped.startswith("{") or in_note):
            flush_stanza()
            in_note = not stripped.endswith("}")
            note.append(stripped.strip("{} "))
            if stripped.endswith("}"):
                flush_note()
                in_note = False
            continue
        if not stripped:
            flush_stanza()
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            continue
        if re.fullmatch(r"\d+", stripped):
            continue
        if stripped.upper() in {"THE ARGUMENT.", "THE ARGUMENT"}:
            flush_stanza()
            continue
        stanza.append(line)
    flush_stanza()
    flush_note()
    return blocks


def lift_leading_summary(lines: list[str], subtitle: str) -> tuple[list[str], str]:
    collected: list[str] = []
    index = 0
    target = subtitle.rstrip(".")
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            if collected and clean_inline(" ".join(collected)).rstrip(".") == target:
                return lines[index:], subtitle
            if collected:
                break
            index += 1
            continue
        collected.append(stripped)
        joined = clean_inline(" ".join(collected)).rstrip(".")
        index += 1
        if joined == target:
            return lines[index:], subtitle
        if not target.startswith(joined):
            break
    return lines, ""


def argument_blocks(lines: list[str]) -> tuple[list[dict], list[str]]:
    """Pull a Dryden or Butler argument off the front of a chapter."""
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines):
        return [], lines
    head = lines[index].strip().upper().rstrip(".")
    if head != "THE ARGUMENT":
        return [], lines
    index += 1
    collected: list[str] = []
    while index < len(lines):
        if not lines[index].strip() and collected:
            # arguments are one paragraph; a blank line ends them
            # but Gutenberg sometimes wraps with blanks inside. Stop at first blank
            # after text, which matched the samples.
            break
        if lines[index].strip():
            collected.append(lines[index].strip())
        index += 1
    text = clean_inline(" ".join(collected))
    blocks = [{"type": "note", "text": text}] if text else []
    return blocks, lines[index:]


def build_book(spec: dict) -> dict:
    raw = fetch(spec["url"], CACHE / f"{spec['id']}.txt")
    lines = body_lines(raw, spec)
    starts = heading_indexes(lines, spec["heading"])
    if not starts:
        raise RuntimeError(f"No chapters found for {spec['id']}")

    chapters = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(lines)
        number = index + 1
        title, subtitle = chapter_title(spec, number, lines, start, end)
        chunk = lines[start + 1 : end]
        # Drop a repeated caption line already used as the subtitle.
        if subtitle and chunk:
            lead = 0
            while lead < len(chunk) and not chunk[lead].strip():
                lead += 1
            if lead < len(chunk):
                probe = clean_inline(chunk[lead]).rstrip(".")
                if probe.lower() == subtitle.rstrip(".").lower():
                    chunk = chunk[lead + 1 :]
        notes, chunk = argument_blocks(chunk)
        if subtitle and not notes:
            chunk, lifted = lift_leading_summary(chunk, subtitle)
            if lifted:
                notes = [{"type": "note", "text": lifted}]

        if spec["form"] == "prose":
            blocks = notes + prose_blocks(chunk)
        else:
            blocks = notes + verse_blocks(chunk, spec)
        if spec.get("keep_tail") and index == len(starts) - 1:
            tail = spec["keep_tail"]
            if not any(tail in json.dumps(block) for block in blocks):
                blocks.append({"type": "note", "text": tail.title() if tail.isupper() else tail})
        if not blocks:
            raise RuntimeError(f"{spec['id']} chapter {number} is empty")
        chapters.append(
            {
                "id": str(number),
                "number": number,
                "title": title,
                "subtitle": subtitle,
                "blocks": blocks,
            }
        )

    words = 0
    for chapter in chapters:
        for block in chapter["blocks"]:
            if block["type"] == "verse":
                words += sum(len(line.split()) for line in block["lines"])
            else:
                words += len(block["text"].split())

    return {
        "id": spec["id"],
        "title": spec["title"],
        "author": spec["author"],
        "translator": spec["translator"],
        "form": spec["form"],
        "year": spec["year"],
        "blurb": spec["blurb"],
        "accent": spec["accent"],
        "source": f"Project Gutenberg #{spec['gutenberg']}",
        "sourceUrl": f"https://www.gutenberg.org/ebooks/{spec['gutenberg']}",
        "words": words,
        "chapters": chapters,
    }


def main() -> None:
    BOOKS.mkdir(parents=True, exist_ok=True)
    catalog_path = BOOKS / "catalog.json"
    previous = json.loads(catalog_path.read_text(encoding="utf-8")) if catalog_path.exists() else []
    epic_ids = {spec["id"] for spec in SOURCES}
    catalog = []
    for spec in SOURCES:
        book = build_book(spec)
        path = BOOKS / f"{spec['id']}.json"
        path.write_text(json.dumps(book, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        catalog.append(
            {
                "id": book["id"],
                "title": book["title"],
                "author": book["author"],
                "translator": book["translator"],
                "form": book["form"],
                "year": book["year"],
                "blurb": book["blurb"],
                "accent": book["accent"],
                "chapters": len(book["chapters"]),
                "words": book["words"],
                "source": book["source"],
                "group": "Epics",
                "unit": "laisses" if book["id"] == "song-of-roland" else "chapters" if book["id"] == "beowulf" else "books",
            }
        )
        first = book["chapters"][0]
        last = book["chapters"][-1]
        print(
            f"{book['id']}: {len(book['chapters'])} chapters, {book['words']} words, "
            f"first={first['title']!r} last={last['title']!r} file={path.stat().st_size}"
        )
        sample = first["blocks"][0]
        print("  open:", json.dumps(sample, ensure_ascii=False)[:180])
    catalog.extend(item for item in previous if item.get("id") not in epic_ids)
    (BOOKS / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
