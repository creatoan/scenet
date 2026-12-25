- **A SARIF report names each file as itself** ([#625](https://github.com/creatoan/scenet/issues/625)):
  two files of one name outside the folder `scenet check` ran in had one `uri` and one
  fingerprint, and a fault in `../puppets/pip.puppet.yaml` was reported in `pip.puppet.yaml`,
  even when the folder held its own. Such a file is now `outside/<digest>/<name>`, where the
  digest tells folders apart without naming them. Every `uri` is percent-encoded, as SARIF asks,
  so a space, a `#` or an accent in a file's name no longer breaks it; `to_sarif` without `root`
  reports paths from the working directory and never an absolute `uri`; a folder typed in another
  case on macOS is still that folder; and a file name that is not Unicode no longer ends the
  report in an error. The fingerprints of findings in files outside that folder change once;
  those of files inside it do not.
  The VS Code extension shows a finding in a file outside on the first line of the document
  checked, with the file's name and line: it was put on a file that did not exist.
