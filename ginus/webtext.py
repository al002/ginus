"""Extract a title and readable text with the standard HTML parser."""

from html.parser import HTMLParser
from typing import TypedDict

_SKIP = {"script", "style", "noscript", "template", "svg", "math", "iframe"}
_BLOCK = {
    "p", "div", "li", "tr", "br", "section", "article", "header", "footer",
    "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote", "table", "ul", "ol",
}


class WebText(TypedDict):
    title: str
    text: str
    truncated: bool


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.parts: list[str] = []
        self._skipped: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._skipped.append(tag)
        elif not self._skipped:
            if tag == "title":
                self._in_title = True
            elif tag in _BLOCK and not self._in_title:
                self.parts.append("\n")

    def handle_endtag(self, tag):
        if self._skipped:
            if tag == self._skipped[-1]:
                self._skipped.pop()
        elif tag == "title":
            self._in_title = False
        elif tag in _BLOCK and not self._in_title:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skipped:
            (self.title if self._in_title else self.parts).append(data)


def extract_text(html: str, max_chars: int = 12_000) -> WebText:
    parser = _Extractor()
    parser.feed(html)
    parser.close()
    title = " ".join("".join(parser.title).split())
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    text = "\n".join(line for line in lines if line)
    return {
        "title": title[:max_chars],
        "text": text[:max_chars],
        "truncated": len(title) > max_chars or len(text) > max_chars,
    }
