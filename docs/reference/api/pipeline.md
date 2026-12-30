# Compiling

The compiler itself. Source or IR in, Panel Core out.

Every function that compiles takes `library=` and `font=` as optional keyword arguments, so
the character set and the font are both injectable, and neither is read from the
environment. The other arguments differ from one to the next: see each signature.

## `scenet.pipeline`

```{eval-rst}
.. automodule:: scenet.pipeline
```

## `scenet.compose`

```{eval-rst}
.. automodule:: scenet.compose
```
