#!/usr/bin/env python3
"""Convert the uploaded Tacitus EPUBs into reader JSON."""

from __future__ import annotations

import html
import json
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "sources" / "tacitus"
BOOKS = ROOT / "books"

CHURCH = [
    {
        "id": "tacitus-agricola",
        "file": "church-brodribb/Tacitus-Agricola-Church-Brodribb.epub",
        "title": "Agricola",
        "blurb": "The life of Agricola, and the Roman war in Britain.",
        "accent": "#3e4f3a",
        "unit": "chapters",
        "mode": "sections",
    },
    {
        "id": "tacitus-germania",
        "file": "church-brodribb/Tacitus-Germania-Church-Brodribb.epub",
        "title": "Germania",
        "blurb": "The peoples, customs, and lands beyond the Rhine.",
        "accent": "#3d4a38",
        "unit": "chapters",
        "mode": "sections",
    },
    {
        "id": "tacitus-dialogue",
        "file": "church-brodribb/Tacitus-Dialogue-on-Orators-Church-Brodribb.epub",
        "title": "Dialogue on Orators",
        "blurb": "A conversation on why eloquence declined under the empire.",
        "accent": "#4a3d55",
        "unit": "chapters",
        "mode": "sections",
    },
    {
        "id": "tacitus-histories",
        "file": "church-brodribb/Tacitus-Histories-Church-Brodribb.epub",
        "title": "The Histories",
        "blurb": "The year of four emperors, from Galba to Vespasian.",
        "accent": "#5c3b32",
        "unit": "books",
        "mode": "books",
    },
    {
        "id": "tacitus-annals",
        "file": "church-brodribb/Tacitus-Annals-Church-Brodribb.epub",
        "title": "The Annals",
        "blurb": "Rome from Tiberius to Nero, in the books that survive.",
        "accent": "#3c3348",
        "unit": "books",
        "mode": "books",
    },
]

OLDER = [
    {
        "id": "tacitus-germany-gordon",
        "file": "older-gutenberg/Tacitus-on-Germany-Thomas-Gordon-Gutenberg-2995.epub",
        "title": "Tacitus on Germany",
        "translator": "Thomas Gordon",
        "blurb": "Gordon’s Germania, with a short introductory note.",
        "accent": "#4d4634",
        "unit": "sections",
        "source": "Project Gutenberg #2995",
        "sourceUrl": "https://www.gutenberg.org/ebooks/2995",
    },
    {
        "id": "tacitus-tiberius-gordon",
        "file": "older-gutenberg/Tacitus-Reign-of-Tiberius-Thomas-Gordon-Gutenberg-7959.epub",
        "title": "The Reign of Tiberius",
        "translator": "Thomas Gordon",
        "blurb": "Annals I–VI, with Germania and Agricola, in Gordon’s translation.",
        "accent": "#4a3a32",
        "unit": "sections",
        "source": "Project Gutenberg #7959",
        "sourceUrl": "https://www.gutenberg.org/ebooks/7959",
    },
    {
        "id": "tacitus-dialogue-murphy",
        "file": "older-gutenberg/Tacitus-Dialogue-Concerning-Oratory-Arthur-Murphy-Gutenberg-15017.epub",
        "title": "A Dialogue Concerning Oratory",
        "translator": "Arthur Murphy",
        "blurb": "Murphy’s Dialogue, with his notes on the causes of corrupt eloquence.",
        "accent": "#3f3a52",
        "unit": "sections",
        "source": "Project Gutenberg #15017",
        "sourceUrl": "https://www.gutenberg.org/ebooks/15017",
    },
    {
        "id": "tacitus-germany-agricola-oxford",
        "file": "older-gutenberg/Tacitus-Germany-and-Agricola-Oxford-Translation-Brooks-Gutenberg-7524.epub",
        "title": "Germany and Agricola",
        "translator": "Oxford translation, revised",
        "byline": "Oxford translation, revised",
        "blurb": "Germania and Agricola, with Edward Brooks’s introduction.",
        "accent": "#354850",
        "unit": "sections",
        "source": "Project Gutenberg #7524",
        "sourceUrl": "https://www.gutenberg.org/ebooks/7524",
    },
    {
        "id": "tacitus-histories-fyfe",
        "file": "older-gutenberg/Tacitus-Histories-W-Hamilton-Fyfe-1912-Gutenberg-16927.epub",
        "title": "The Histories",
        "translator": "W. Hamilton Fyfe",
        "blurb": "Fyfe’s 1912 Histories, divided into the edition’s named sections.",
        "accent": "#54362e",
        "unit": "sections",
        "source": "Project Gutenberg #16927",
        "sourceUrl": "https://www.gutenberg.org/ebooks/16927",
    },
]

SKIP_HEADINGS = {
    "contents",
    "the full project gutenberg license",
    "the full project gutenberg™ license",
}
FRONT_TITLES = re.compile(
    r"^(works|cornelius tacitus|an essay|on his life|notes, supplements|arthur murphy|"
    r"a new edition|in eight volumes|vol\.|a dialogue concerning oratory,?$|"
    r"or the causes|translated by\b|by tacitus|with an introduction|"
    r"the oxford translation|the germany and the agricola|"
    r"the reign of tiberius|with his account|being an history|"
    r"tacitus the histories|vol\.\s)",
    re.I,
)


class BlockParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.parts: list[str] = []
        self.kind = "p"
        self.skip = 0
        self.in_sup = False
        self.stop = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.stop:
            return
        attrs_d = {k: v or "" for k, v in attrs}
        classes = attrs_d.get("class", "")
        if tag in {"script", "style"} or "pg-boilerplate" in classes or attrs_d.get("id") in {
            "pg-header",
            "pg-footer",
            "pg-footer-heading",
        }:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in {"h1", "h2", "h3", "h4"}:
            self.flush()
            self.kind = "h"
        elif tag in {"p", "li", "blockquote", "div"}:
            if tag != "div" or not self.parts:
                if tag != "div":
                    self.flush()
                    self.kind = "note" if "note" in classes else "p"
        elif tag == "br":
            self.parts.append(" ")
        elif tag == "sup":
            self.in_sup = True

    def handle_endtag(self, tag: str) -> None:
        if self.stop:
            return
        if self.skip:
            if tag in {"script", "style", "header", "footer", "div", "section"}:
                self.skip = max(0, self.skip - 1)
            return
        if tag == "sup":
            self.in_sup = False
        if tag in {"h1", "h2", "h3", "h4", "p", "li", "blockquote"}:
            self.flush()

    def handle_data(self, data: str) -> None:
        if self.stop or self.skip:
            return
        self.parts.append(data)

    def flush(self) -> None:
        text = html.unescape(re.sub(r"\s+", " ", "".join(self.parts))).strip()
        self.parts = []
        if not text:
            self.kind = "p"
            return
        if text.lower().startswith("the full project gutenberg"):
            self.stop = True
            self.kind = "p"
            return
        self.blocks.append({"type": self.kind, "text": text})
        self.kind = "p"


def parse_xhtml(raw: str) -> list[dict]:
    parser = BlockParser()
    parser.feed(raw)
    parser.flush()
    return parser.blocks


def epub_spine_html(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        container = archive.read("META-INF/container.xml").decode("utf-8")
        opf_path = re.search(r'full-path="([^"]+)"', container).group(1)
        opf = archive.read(opf_path).decode("utf-8")
        base = str(Path(opf_path).parent)
        manifest = dict(re.findall(r'<item [^>]*id="([^"]+)" [^>]*href="([^"]+)"', opf))
        # href may appear before id
        for item in re.findall(r"<item\b[^>]*>", opf):
            ident = re.search(r'\bid="([^"]+)"', item)
            href = re.search(r'\bhref="([^"]+)"', item)
            if ident and href:
                manifest[ident.group(1)] = href.group(1)
        spine = re.findall(r'<itemref [^>]*idref="([^"]+)"', opf)
        htmls = []
        for ident in spine:
            href = manifest.get(ident)
            if not href or href.endswith((".png", ".jpg", ".css", ".ncx")):
                continue
            full = str(Path(base) / href) if base != "." else href
            full = full.replace("\\", "/")
            if "cover" in full or full.endswith("toc.xhtml") or "wrap" in Path(full).name:
                continue
            htmls.append(archive.read(full).decode("utf-8", "replace"))
        return htmls


def words_in(blocks: list[dict]) -> int:
    return sum(len(block.get("text", "").split()) for block in blocks)


def chapter(number: int, title: str, blocks: list[dict], subtitle: str = "") -> dict:
    return {
        "id": str(number),
        "number": number,
        "title": title,
        "subtitle": subtitle,
        "blocks": blocks,
    }


def church_metadata(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
    def dc(tag: str) -> str:
        match = re.search(rf"<dc:{tag}>(.*?)</dc:{tag}>", opf)
        return html.unescape(match.group(1)).strip() if match else ""
    return {
        "title": dc("title"),
        "author": "Tacitus",
        "translator": dc("contributor") or "Alfred John Church and William Jackson Brodribb",
        "year": dc("date"),
        "rights": dc("rights"),
    }


def build_church(spec: dict) -> dict:
    path = SOURCE / spec["file"]
    meta = church_metadata(path)
    blocks: list[dict] = []
    for raw in epub_spine_html(path):
        blocks.extend(parse_xhtml(raw))

    chapters: list[dict] = []
    if spec["mode"] == "sections":
        current_title = None
        current: list[dict] = []
        for block in blocks:
            if block["type"] == "h" and block["text"] not in {meta["title"], spec["title"], "Agricola", "Germania", "Dialogue on Orators"}:
                if current_title and current:
                    chapters.append(chapter(len(chapters) + 1, current_title, current))
                current_title = "Notes" if block["text"] == "Notes" else f"Chapter {block['text']}"
                current = []
            elif block["type"] != "h":
                current.append(block)
        if current_title and current:
            chapters.append(chapter(len(chapters) + 1, current_title, current))
    else:
        current_title = None
        current = []
        notes: list[dict] = []
        in_notes = False
        for block in blocks:
            if block["type"] == "h" and block["text"] == "Notes":
                if current_title and current:
                    chapters.append(chapter(len(chapters) + 1, current_title, current))
                    current_title = None
                    current = []
                in_notes = True
                continue
            if block["type"] == "h" and block["text"].startswith("Book "):
                in_notes = False
            elif in_notes:
                if block["type"] != "h":
                    notes.append({"type": "note", "text": block["text"]})
                continue
            if block["type"] == "h" and block["text"].startswith("Book "):
                if current_title and current:
                    chapters.append(chapter(len(chapters) + 1, current_title, current))
                current_title = block["text"]
                current = []
            elif block["type"] == "h":
                current.append({"type": "h", "text": f"Section {block['text']}"})
            else:
                current.append(block)
        if current_title and current:
            chapters.append(chapter(len(chapters) + 1, current_title, current))
        if notes:
            chapters.append(chapter(len(chapters) + 1, "Notes", notes))

    if not chapters:
        raise RuntimeError(f"No chapters in {spec['id']}")
    return finish(spec, meta, chapters, group="Tacitus, Church and Brodribb")


def strip_gutenberg_shell(blocks: list[dict]) -> list[dict]:
    start = 0
    for index, block in enumerate(blocks):
        if block["text"].startswith("*** START OF THE PROJECT GUTENBERG"):
            start = index + 1
            break
    end = len(blocks)
    for index, block in enumerate(blocks):
        if "PROJECT GUTENBERG" in block["text"].upper() and "LICENSE" in block["text"].upper():
            end = index
            break
        if block["text"].startswith("*** END OF THE PROJECT GUTENBERG"):
            end = index
            break
    cleaned = []
    for block in blocks[start:end]:
        text = block["text"]
        text = re.sub(r"(^|(?<=\s))\d{1,3}(?=[A-Za-z\[])", "", text)
        text = re.sub(r"([A-Za-z\]\)])(\d{1,3})\b", r"\1", text)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            cleaned.append({**block, "text": text})
    return cleaned


def useful_heading(text: str) -> bool:
    key = text.strip().lower().rstrip(".")
    if key in SKIP_HEADINGS or "project gutenberg" in key:
        return False
    if FRONT_TITLES.match(text.strip()):
        return False
    if FRONT_TITLES.match(text.strip().rstrip(".")):
        return False
    if len(text) < 3:
        return False
    return True


def build_older(spec: dict) -> dict:
    path = SOURCE / spec["file"]
    blocks: list[dict] = []
    for raw in epub_spine_html(path):
        blocks.extend(parse_xhtml(raw))
    blocks = strip_gutenberg_shell(blocks)

    chapters: list[dict] = []
    title = "Opening"
    current: list[dict] = []
    in_notes = False

    def close() -> None:
        nonlocal current, title
        body = [block for block in current if block["type"] != "h"]
        if in_notes:
            body = [{"type": "note", "text": block["text"]} for block in body]
        if body and (in_notes or words_in(body) >= 40):
            chapters.append(chapter(len(chapters) + 1, title, body))
        elif body and chapters:
            chapters[-1]["blocks"].extend(body)
        current = []

    started = False
    for block in blocks:
        if block["type"] == "h":
            heading = block["text"].rstrip(".")
            if heading.lower().startswith("footnote"):
                close()
                title = "Notes"
                in_notes = True
                started = True
                continue
            if in_notes:
                continue
            if not useful_heading(block["text"]):
                continue
            if started or words_in(current) >= 40:
                close()
            title = heading
            started = True
            continue
        if not started:
            continue
        current.append(block)
    close()

    cleaned = []
    seen_summary = False
    for item in chapters:
        key = item["title"].lower()
        if key.startswith("index") or key == "opening" or key.isdigit():
            continue
        if key.startswith("summary of chief events"):
            if seen_summary:
                continue
            seen_summary = True
        cleaned.append(item)
    for index, item in enumerate(cleaned, start=1):
        item["id"] = str(index)
        item["number"] = index

    if not cleaned:
        raise RuntimeError(f"No chapters in {spec['id']}")
    meta = {
        "title": spec["title"],
        "author": "Tacitus",
        "translator": spec["translator"],
        "year": "",
    }
    return finish(spec, meta, cleaned, group="Tacitus, older editions")


def finish(spec: dict, meta: dict, chapters: list[dict], group: str) -> dict:
    words = sum(words_in(chapter["blocks"]) for chapter in chapters)
    return {
        "id": spec["id"],
        "title": spec["title"],
        "author": "Tacitus",
        "translator": meta.get("translator") or spec.get("translator"),
        "form": "prose",
        "year": meta.get("year") or "",
        "blurb": spec["blurb"],
        "accent": spec["accent"],
        "group": group,
        "byline": spec.get("byline") or "",
        "unit": spec["unit"],
        "source": spec.get("source") or "Church and Brodribb translation",
        "sourceUrl": spec.get("sourceUrl") or "",
        "words": words,
        "chapters": chapters,
    }


def catalog_entry(book: dict) -> dict:
    return {
        "id": book["id"],
        "title": book["title"],
        "author": book["author"],
        "translator": book["translator"],
        "byline": book.get("byline") or "",
        "form": book["form"],
        "year": book["year"],
        "blurb": book["blurb"],
        "accent": book["accent"],
        "group": book["group"],
        "unit": book["unit"],
        "chapters": len(book["chapters"]),
        "words": book["words"],
        "source": book["source"],
    }


def main() -> None:
    BOOKS.mkdir(parents=True, exist_ok=True)
    catalog_path = BOOKS / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog = [item for item in catalog if not str(item["id"]).startswith("tacitus-")]
    for item in catalog:
        item["group"] = "Epics"
        item["unit"] = {
            "song-of-roland": "laisses",
            "beowulf": "chapters",
        }.get(item["id"], "books")

    built = [build_church(spec) for spec in CHURCH] + [build_older(spec) for spec in OLDER]
    for book in built:
        path = BOOKS / f"{book['id']}.json"
        path.write_text(json.dumps(book, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        catalog.append(catalog_entry(book))
        first = book["chapters"][0]
        opening = first["blocks"][0]["text"][:90]
        print(
            f"{book['id']}: {len(book['chapters'])} {book['unit']}, {book['words']} words, "
            f"opens {first['title']!r}: {opening}"
        )
        print("  last:", book["chapters"][-1]["title"])
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
