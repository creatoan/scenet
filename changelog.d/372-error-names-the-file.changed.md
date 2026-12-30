- **A fault inside a puppet file or an artwork contract is the same finding from
  `scenet.compile` as from `scenet check`**
  ([#372](https://github.com/creatoan/scenet/issues/372)). For a document on disk, the `findings`
  of the error now name the puppet or the contract as `source`, and the place in it as `region`.
  The error's own `loc` and `source` still say where the document names the file. Such a finding
  has an empty `path`, where `scenet.check` used to give the keys of that file: its line is still
  there, and the error `scenet.compile` raises keeps those keys as `inner`. No fingerprint changes.
