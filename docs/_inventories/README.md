# Inventories of other projects' documentation

Sphinx links a name such as `dict` or `ValidationError` to the documentation that describes
it by reading that site's inventory, `objects.inv`. These are copies of five of them, so that
building Scenet's documentation reaches no other site. `docs/conf.py` names them,
`scripts/refresh_inventories.py` downloads them again, and
[the maintainer's guide](../maintainer/dependencies.md#the-inventories-of-other-projects) says
when.

`linked.txt` is not a copy: it lists the addresses Scenet's pages link through these
inventories. The documentation build holds it to its pages.

An inventory is a list of names, each with the page that documents it, generated from that
project's documentation. It is copied unchanged, under that project's licence, whose text is in
[LICENSES.txt](LICENSES.txt). None of them is part of the `scenet` package.

| File | Copied from | Licence | Copyright |
|---|---|---|---|
| `python.inv` | <https://docs.python.org/3/objects.inv> | PSF-2.0 | 2001 Python Software Foundation |
| `pydantic.inv` | <https://pydantic.dev/docs/validation/latest/objects.inv> | MIT | Pydantic Services Inc. and contributors |
| `shapely.inv` | <https://shapely.readthedocs.io/en/stable/objects.inv> | BSD-3-Clause | Sean C. Gillies, Casper van der Wel, Shapely Contributors |
| `numpy.inv` | <https://numpy.org/doc/stable/objects.inv> | BSD-3-Clause | NumPy Developers |
| `mcp.inv` | <https://py.sdk.modelcontextprotocol.io/objects.inv> | MIT | Anthropic, PBC |
