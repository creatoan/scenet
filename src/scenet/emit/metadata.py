"""What a file says of itself: its language, its title, its makers and its rights.

One reading of a Book Core's `language` and `meta`, and one way to write it, so the SVG of a
page, the PDF's Info dictionary and its XMP packet cannot say three things. The words are
Dublin Core's, in RDF: what `<metadata>` holds by SVG's own example, and what XMP is made of.

A Book Core's `meta` is anything, so only a key holding what a document's `meta:` may hold
is read, and any other is passed over: it was never promised to mean something.

No date is taken from the clock or the environment. The document's own `date` is written as
`dc:date`, and never as the date a file was created or changed, which it does not say.
"""

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape, quoteattr

from pydantic import ValidationError

from scenet.core import BookCore
from scenet.namespace import Creator, Meta

__all__ = ["Said", "in_language", "packet", "rdf", "said_of"]

#: The id every XMP packet has, which marks it as one: a constant of the XMP specification
#: (ISO 16684-1, 7.3.2), and nothing of this file.
PACKET_ID = "W5M0MpCehiHzreSzNTczkc9d"

_LINES = re.compile(r"[\t\r\n]+")


@dataclass(frozen=True, slots=True, kw_only=True)
class Said:
    """What a document says of itself, each text on one line; what it does not say is empty.

    Attributes:
        title: Its title.
        creators: Who made it, by name, each once, in the order given. Their roles stay in
            the Book Core: neither Dublin Core nor the PDF has a place for one.
        rights: Who holds which rights in it.
        identifier: What identifies it.
        date: When it was made or published.
        language: The language its words are in.
    """

    title: str = ""
    creators: tuple[str, ...] = ()
    rights: str = ""
    identifier: str = ""
    date: str = ""
    language: str = ""

    @property
    def of_the_work(self) -> bool:
        """Whether it says anything of the work besides its language."""
        return bool(self.title or self.creators or self.rights or self.identifier or self.date)


def said_of(book: BookCore) -> Said:
    """What a book says of itself, from its `language` and the keys of `meta` it can read.

    Example:
        >>> from scenet import BookCore
        >>> from scenet.emit.metadata import said_of
        >>> said = said_of(BookCore(panels=(), meta={"title": "The wait", "rights": ["odd"]}))
        >>> said.title, said.rights
        ('The wait', '')
    """
    said = {key: _read(key, book.meta.get(key)) for key in ("title", "rights", "identifier")}
    return Said(
        **said,
        creators=_names(book.meta.get("creators")),
        date=_read("date", book.meta.get("date")),
        language=book.language or "",
    )


def _read(key: str, value: object) -> str:
    """One text of `meta`, or nothing when it is not what a document may write there."""
    try:
        return _line(getattr(Meta.model_validate({key: value}), key))
    except ValidationError:
        return ""


def _names(creators: object) -> tuple[str, ...]:
    """Each creator's name, once, in order.

    Read by the name alone, whatever else a hand-made Core says of one, so that nobody's
    name is dropped for a key beside it, or for a fault in another's.
    """
    names: dict[str, None] = {}
    for creator in creators if isinstance(creators, list | tuple) else ():
        if not isinstance(creator, dict):
            continue
        try:
            names[_line(Creator.model_validate({"name": creator.get("name")}).name)] = None
        except ValidationError:
            continue
    return tuple(names)


def _line(text: str | None) -> str:
    """A text on one line, where YAML or JSON may write it on several. Other spaces are kept."""
    return _LINES.sub(" ", text or "").strip(" ")


def in_language(tag: str | None) -> str:
    """The attributes that say which language an element's words are in, or nothing.

    Both: SVG 2 (5.11.3) reads `lang`, and an XML tool or an SVG 1.1 reader `xml:lang`.

    Example:
        >>> from scenet.emit.metadata import in_language
        >>> in_language("fr"), in_language(None)
        (' lang="fr" xml:lang="fr"', '')
    """
    return f" lang={quoteattr(tag)} xml:lang={quoteattr(tag)}" if tag else ""


def rdf(said: Said, *also: str) -> list[str]:
    """What a document says of itself, in Dublin Core, as the lines of one RDF element.

    Args:
        said: What it says.
        also: More properties, each a whole element, for the format it is written in.
    """
    alternative = '<rdf:Alt><rdf:li xml:lang="x-default">{}</rdf:li></rdf:Alt>'
    properties = [
        ("title", alternative.format(escape(said.title)) if said.title else ""),
        ("creator", _container("Seq", said.creators)),
        ("rights", alternative.format(escape(said.rights)) if said.rights else ""),
        ("identifier", escape(said.identifier)),
        ("date", _container("Seq", (said.date,) if said.date else ())),
        ("language", _container("Bag", (said.language,) if said.language else ())),
    ]
    return [
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">',
        '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">',
        *(f"<dc:{name}>{value}</dc:{name}>" for name, value in properties if value),
        *also,
        "</rdf:Description>",
        "</rdf:RDF>",
    ]


def _container(kind: str, values: tuple[str, ...]) -> str:
    """Several values as RDF holds them: `Seq` in an order, `Bag` in none. None is nothing."""
    items = "".join(f"<rdf:li>{escape(value)}</rdf:li>" for value in values)
    return f"<rdf:{kind}>{items}</rdf:{kind}>" if items else ""


def packet(said: Said, *also: str) -> bytes:
    """What a document says of itself, as an XMP packet, read-only and so without padding."""
    lines = [
        f'<?xpacket begin="\ufeff" id="{PACKET_ID}"?>',
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">',
        *rdf(said, *also),
        "</x:xmpmeta>",
        '<?xpacket end="r"?>',
    ]
    return "\n".join(lines).encode()
