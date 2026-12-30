- **A long-running process keeps less of the documents it has checked**: to say where a fault is
  written, Scenet kept what it had read of the last eight documents or files, up to about 2 GiB for
  one of 8 MiB. It now keeps two. A document is still read once however many findings it has, and no
  message changes.
