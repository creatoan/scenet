- **A SARIF report of many findings is written far faster.** Each file is now looked up once, and
  no longer twice for every finding in it, which asked the system about every folder above the
  file each time. The report is the same to the byte, fingerprints included.
