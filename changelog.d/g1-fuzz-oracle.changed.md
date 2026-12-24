- **For contributors: fuzzing fails on a wrong answer, not only on a crash or a blown budget**
  (#378): a finding placed outside its document, a message longer than sixteen echo lengths, two
  findings with one fingerprint, and a PNG whose pixels or mask in the PDF differ from what
  Pillow decodes each fail the oracle. The run on every pull request also draws whole PNGs of
  every shape.
