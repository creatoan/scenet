"""Every output picture opens at full size (#393).

The documentation draws Scenet's own output: pages, strips and panels, as SVG, which is
exactly the kind of picture that is too small in a column and sharp at any size. Each one the
build puts under `_images/` is wrapped in a plain link to itself, so a click -- or a keyboard
Enter -- opens it whole in the browser, with no script. The stylesheet finds it by the classes
set here: `scenet-picture` on the link, `scenet-output` on the image, and `scenet-strip` on a
strip, which scrolls sideways at a readable height instead of shrinking to the column.

A mask or a depth map is said to be an exact export: `shape-rendering="crispEdges"` is on
purpose (`src/scenet/emit/conditioning.py`), so its edges are staircases when enlarged.

It works on each page's finished HTML, so it treats alike what Markdown, reStructuredText and
a directive that writes raw HTML (`scenet-example`) produce. A picture already inside a link --
a thumbnail on the Gallery page -- is left as that link has it.
"""

import re

from sphinx.application import Sphinx

#: A link, or an image: matched in order, so an image inside a link is seen as the link.
_TOKEN = re.compile(r"<a\b[^>]*>.*?</a>|<img\b[^>]*>", re.DOTALL)
_SRC = re.compile(r'\bsrc="([^"]*_images/[^"]*\.svg)"')
_CLASS = re.compile(r'\bclass="([^"]*)"')

#: What a mask or a depth map says of itself.
CAPTION = (
    "An exact, unsmoothed export: its edges are drawn square on purpose, so they show as steps "
    "when enlarged."
)


def _marked(image: str) -> str:
    """The image with `scenet-output` among its classes, once."""
    found = _CLASS.search(image)
    if found is None:
        return image.replace("<img", '<img class="scenet-output"', 1)
    if "scenet-output" in found.group(1).split():
        return image
    return _CLASS.sub(f'class="{found.group(1)} scenet-output"', image, count=1)


def _replace(found: re.Match[str]) -> str:
    token = found.group(0)
    if token.startswith("<a"):
        # Already a link: its pictures are marked, and it keeps its own address.
        return _IMG.sub(
            lambda image: (
                _marked(image.group(0)) if _SRC.search(image.group(0)) else image.group(0)
            ),
            token,
        )
    source = _SRC.search(token)
    if source is None:
        return token
    address = source.group(1)
    name = address.rsplit("/", 1)[-1]
    classes = "scenet-picture scenet-strip" if name.endswith(".strip.svg") else "scenet-picture"
    link = f'<a class="{classes}" href="{address}">{_marked(token)}</a>'
    if re.search(r"(?:^|\.)(?:mask|depth)\.svg$", name):
        link += f'<span class="scenet-caption">{CAPTION}</span>'
    return link


_IMG = re.compile(r"<img\b[^>]*>")


def link_pictures(html: str) -> str:
    """The page's HTML with every output picture opening at full size."""
    return _TOKEN.sub(_replace, html)


def _page(
    app: Sphinx, pagename: str, templatename: str, context: dict[str, object], doctree: object
) -> None:
    body = context.get("body")
    if isinstance(body, str):
        context["body"] = link_pictures(body)


def setup(app: Sphinx) -> dict[str, object]:
    """Wrap the pictures of every HTML page."""
    app.connect("html-page-context", _page)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
