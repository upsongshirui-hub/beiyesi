"""Read a reference ZIP as data; inventory its HTML without running bundled programs."""
import argparse
from collections import Counter
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
from zipfile import ZipFile


class CourseInventory(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.headings = []
        self.controls = Counter()
        self.external_scripts = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"h1", "h2", "h3", "h4", "h5", "title"}:
            self.current = {"tag": tag, "text": "", "id": values.get("id", "")}
        if tag in {"input", "select", "textarea", "canvas", "button"}:
            self.controls[tag + (":" + values.get("type", "text") if tag == "input" else "")] += 1
        if tag == "script" and values.get("src"):
            self.external_scripts.append(values["src"])

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data

    def handle_endtag(self, tag):
        if self.current is not None and tag == self.current["tag"]:
            self.current["text"] = " ".join(self.current["text"].split())
            self.headings.append(self.current)
            self.current = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        documents = [entry for entry in archive.infolist() if entry.filename.lower().endswith(".html")]
        if len(documents) != 1 or documents[0].file_size > 10_000_000:
            parser.error("Expected one HTML reference under 10 MB")
        content = archive.read(documents[0])
    inventory = CourseInventory()
    inventory.feed(content.decode("utf-8-sig"))
    report = {"source_archive": str(args.archive), "html_entry": documents[0].filename,
              "html_sha256": hashlib.sha256(content).hexdigest(), "html_bytes": len(content),
              "headings": inventory.headings, "controls": dict(inventory.controls),
              "external_scripts": inventory.external_scripts,
              "experiments": [h["text"] for h in inventory.headings if h["tag"] == "h5" and (h["text"].startswith("实验 ") or "习题验算实验室" in h["text"])]}
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "reference.html").write_bytes(content)
    (args.output / "inventory.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"controls": report["controls"], "experiments": report["experiments"],
                      "report": str(args.output / "inventory.json")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
