# The fonts the lettering face is completed from

`scripts/build_lettering_face.py` adds to Comic Neue the letters and signs it lacks, and takes them
from the fonts here (#389). They are read by that script and by its test only: none is in the
`scenet` package. Each is committed as it was published, unaltered, so that anyone can build the
lettering face again without fetching anything, and so that a pull request can check that the
faces in the package are what the script makes of them.

They are the files of [google/fonts](https://github.com/google/fonts/tree/8b4437f3c0cb803ab2d1a36c7fcebadee3b1a5d4/ofl)
at commit `8b4437f`. The script refuses a file whose SHA-256 is not the one below.

| File | Version | Folder there, and name | SHA-256 |
|---|---|---|---|
| `playpen-sans/PlaypenSans-wght.ttf` | 2.000 | `playpensans`, `PlaypenSans[wght].ttf` | `e083f9da8be210e08ea982ab510894641aab37590e70620d6db73f8de881ec4a` |
| `shantell-sans/ShantellSans-BNCE-INFM-SPAC-wght.ttf` | 1.011 | `shantellsans`, `ShantellSans[BNCE,INFM,SPAC,wght].ttf` | `d98a7913853f78d71aa0b86daf66b5eddb5a3266c07bfd51ef70632b88c41084` |
| `comic-relief/ComicRelief-Regular.ttf` | 1.200 | `comicrelief`, the same name | `9ef4958ab06385d91f635f83a15569786b243f9d010cfb3f9a5cdda593c7bc22` |
| `comic-relief/ComicRelief-Bold.ttf` | 1.200 | `comicrelief`, the same name | `33aee007212b696afd57d50c901135cd723cd188f7ad98f3a1c572ea64e8f0d5` |

Comic Neue itself is in `examples/gallery/fonts/`, where a gallery example letters in it.

## Licences

All are under the [SIL Open Font License 1.1](https://openfontlicense.org/), with the licence beside
each as `OFL.txt`. None of them, and no `OFL.txt`, declares a Reserved Font Name, so a font made
of them may be called Comic Neue. What the licence asks of it is kept in
`src/scenet/fonts/comic-neue/`: every copyright line and the licence in `OFL.txt`, and what was
changed, by whom, in `FONTLOG.txt`.
