# Security model

Scenet is a compiler. It reads documents and the files they name, and writes SVG, PDF and
JSON. It runs no code a document supplies, and the compiler never reaches the network. This
page says what can go wrong when the input comes from someone you do not trust, what Scenet
guarantees, and what whoever runs it must add. Each guarantee names the test that holds it:
a guarantee no test holds is a hope, and is not on this page.

[`SECURITY.md`](https://github.com/creatoan/scenet/blob/main/SECURITY.md) says how to report a
vulnerability.

## What is worth protecting

- **The files of the account that runs Scenet.** A document names files by path; a path that
  reached any file the account can read would let a document's author read them back,
  through a picture embedded in a PDF, a font's digest in Panel Core, or a message.
- **The machine's time and memory.** One document should not occupy a server, or a
  terminal, for longer than a document takes.
- **Whoever opens the output.** An SVG is opened in browsers; one that carried a script, an
  event handler or a link out would run it there.
- **A server's other clients**, when Scenet serves a model over MCP.

## Who the attacker is, in each use

| Use | The attacker | What Scenet guarantees | What you must add |
|---|---|---|---|
| `scenet build` or `scenet check` on a document someone sent you | Its author | It reads only inside the document's root, only regular files, each up to a bound; it runs nothing it is sent; the output is escaped | Build it in a folder of its own, with `--root` that folder; never `--root /`, and no `scenet.toml` above it |
| A program compiling documents its users send, through the Python API | Each user | The same, for files sent in a mapping or read inside `root=` | Send their files as a mapping, or pass `root=` a folder of theirs alone; enforce time and memory limits on the process because the Python API does not enforce them |
| `scenet mcp`, over stdio or HTTP | The client, and any web page in a browser on the same machine | No file system is read, unless the server was started on stdio with `--root`, and then only inside that folder; none is written, unless it was started with `--output`, and then only new files there, never over other contents; each call is stopped after `--timeout`; over HTTP, only its own `Host` and `Origin` are answered and a large body is refused, and neither folder is accepted | Over HTTP beyond the machine: authentication, encryption and a limit on requests, in front of it. With `--root`, a folder holding nothing the client must not read; with `--output`, one nobody else relies on |
| A playground link someone shares | Its author | The document is compiled on the page, in your browser, under a strict Content Security Policy; from 0.17.0, the editor's workers, which that policy does not reach, ask for nothing a document names; and a link holds at most 512 KB | Nothing; a hostile link can make the tab stop answering, and closing it ends that |

## What is guaranteed

| Guarantee | Held by |
|---|---|
| No `eval`, `exec`, `pickle`, `marshal`, `subprocess` or shell anywhere in the compiler. `scenet mcp` runs tool calls in worker processes of its own, which `multiprocessing` hands the call's arguments and the result over a pipe it made | [`tests/test_security_model.py::TestNothingRunsWhatItReads`](https://github.com/creatoan/scenet/blob/main/tests/test_security_model.py) |
| YAML is read with a strict profile of PyYAML's safe loader: no tag, so no Python object is ever built; no anchor or alias, so nothing expands without bound; no key written twice; no document nested past a fixed depth | [`tests/test_yaml_profile.py::TestRefusals`](https://github.com/creatoan/scenet/blob/main/tests/test_yaml_profile.py), [`tests/test_safe_yaml.py::TestNestingTooDeep`](https://github.com/creatoan/scenet/blob/main/tests/test_safe_yaml.py) |
| No XML is parsed: SVG is written, never read | [`tests/test_security_model.py::TestNothingRunsWhatItReads`](https://github.com/creatoan/scenet/blob/main/tests/test_security_model.py) |
| Text in an SVG is escaped, an identifier cannot open an element or an attribute, and no SVG holds a script, an event handler or a link outside itself: a picture is a relative path or a `data:` URI | [`tests/test_pipeline.py::TestIdentifiersCannotInjectMarkup`](https://github.com/creatoan/scenet/blob/main/tests/test_pipeline.py), [`tests/test_security_model.py::TestTheOutput`](https://github.com/creatoan/scenet/blob/main/tests/test_security_model.py) |
| A print PDF holds no JavaScript, no link, no action run on opening, and no external content | [`tests/test_pdf_x_checklist.py::test_x4_requirements_are_not_broken`](https://github.com/creatoan/scenet/blob/main/tests/test_pdf_x_checklist.py), [`tests/test_security_model.py::TestTheOutput`](https://github.com/creatoan/scenet/blob/main/tests/test_security_model.py) |
| A Panel Core read back by `PanelCore.from_json` is refused where it holds a string no output can hold -- a control character, a digest that is not 64 hexadecimal digits -- and every other string it holds is written as a value in every SVG, export and PDF drawn from it | [`tests/test_core_hostile_outputs.py::test_a_hostile_string_is_refused_or_drawn_as_a_value`](https://github.com/creatoan/scenet/blob/main/tests/test_core_hostile_outputs.py), [`tests/test_core_hostile.py::test_a_digest_is_sixty_four_lowercase_hex_digits`](https://github.com/creatoan/scenet/blob/main/tests/test_core_hostile.py) |
| Every file a document names is inside its root, `..` and symbolic links followed, and one that is not is refused before anything outside the root is opened or looked at | [`tests/test_file_reads.py::TestTheDefaultRoot`](https://github.com/creatoan/scenet/blob/main/tests/test_file_reads.py), [`tests/test_file_reads.py::TestANamedRoot`](https://github.com/creatoan/scenet/blob/main/tests/test_file_reads.py) |
| Only regular files are read, each up to its bound, and a PNG is inflated no further than its header says | [`tests/test_file_reads.py::TestOnlyRegularFiles`](https://github.com/creatoan/scenet/blob/main/tests/test_file_reads.py), [`tests/test_file_reads.py::TestABoundOnSize`](https://github.com/creatoan/scenet/blob/main/tests/test_file_reads.py), [`tests/test_file_reads.py::TestADecompressionBomb`](https://github.com/creatoan/scenet/blob/main/tests/test_file_reads.py) |
| No message quotes what a file the document names holds, when it was read from disk. This is said of an error's message, never of a Python traceback: the exception an error was raised from (`__cause__`) can hold the file's values, so a host relays the message and never a traceback. `load_puppet(path)`, for a file the program itself chose, gives the full reason, values included | [`tests/test_file_reads.py::TestNoContentQuoted`](https://github.com/creatoan/scenet/blob/main/tests/test_file_reads.py) |
| No absolute path, and no path of the machine it ran on, reaches any output | [`tests/test_golden.py::TestThePathChangesNothing`](https://github.com/creatoan/scenet/blob/main/tests/test_golden.py) |
| For any bytes, every entry point answers with findings or a `ScenetError`, in bounded time and memory, and never prints a traceback | [`tests/test_fuzz_regressions.py::test_it_passes_the_oracle`](https://github.com/creatoan/scenet/blob/main/tests/test_fuzz_regressions.py), [`tests/test_last_resort.py::TestAnUnexpectedException`](https://github.com/creatoan/scenet/blob/main/tests/test_last_resort.py) |
| `scenet mcp` started with neither `--root` nor `--output` opens no file but the package's own during a call, and writes none; both are refused over HTTP, and each names an existing folder | [`tests/test_mcp_http.py::TestNoFileIsOpened`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_http.py), [`tests/test_mcp_http.py::TestNoFileIsRead`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_http.py), [`tests/test_mcp_http.py::TestTheFoldersAreRefused`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_http.py) |
| With `--root`, `scenet mcp` reads only inside that folder: `..`, an absolute path and a symbolic link out of it are refused before anything outside is opened, as for every other entry point, and `files` and the folder are never both used in one call | [`tests/test_mcp_folders.py::TestReadingUnderTheRoot`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py) |
| With `--output`, `scenet mcp`'s `build` writes only new files inside that folder: it never replaces a file with other contents, checks every file before it writes any, writes through no link (a symbolic link or a Windows junction where a folder or a file goes is refused, and so is a folder that becomes one, or that resolves outside the folder), refuses two files a file system could take for one name, writes each file whole under its name or not at all, writes one build at a time and only once the document is compiled, so a call stopped by `--timeout` or cancelled has written nothing or finishes writing, and takes back only the files it wrote when a later one fails; no message names a path outside the folder; `render` and the other tools never write | [`tests/test_mcp_folders.py::TestBuild`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py), [`tests/test_mcp_folders.py::TestAllOrNothing`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py), [`tests/test_mcp_folders.py::TestTwoFilesOneName`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py), [`tests/test_mcp_folders.py::TestAWriterAtTheSameTime`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py), [`tests/test_mcp_folders.py::TestOneBuildAtATime`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py), [`tests/test_mcp_folders.py::TestJunctions`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py), [`tests/test_mcp_folders.py::TestTheTemporaryFile`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py), [`tests/test_mcp_folders.py::TestTheCommand`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_folders.py) |
| `scenet mcp` stops a tool call after `--timeout`, killing its worker, and goes on serving | [`tests/test_mcp_http.py::TestTheBudget`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_http.py) |
| Over HTTP, `scenet mcp` listens on this machine unless told `--allow-remote`, answers only its own `Host` (else 421) and `Origin` (else 403), refuses a body over 16 MiB (413), and keeps no session | [`tests/test_mcp_http.py::TestListening`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_http.py), [`tests/test_mcp_http.py::TestOverARealPort`](https://github.com/creatoan/scenet/blob/main/tests/test_mcp_http.py) |
| The playground's page runs no script but its own and loads no plug-in, and a shared link that inflates past 512 KB is refused | [`tests/test_security_model.py::TestThePlayground`](https://github.com/creatoan/scenet/blob/main/tests/test_security_model.py) |
| From 0.17.0, opening a document in the playground makes neither its page nor its workers request another site: the editor is handed the two schemas it uses and may request none (`playground/e2e/requests.spec.ts` checks the built site). The playgrounds of earlier releases, which the site still serves under `/vX.Y/`, are as they were built | [`tests/test_security_model.py::TestThePlayground::test_no_editor_worker_may_request_a_schema`](https://github.com/creatoan/scenet/blob/main/tests/test_security_model.py) |

## What is not guaranteed

- **Bounded work in the compiler itself.** Over MCP, each call is stopped after its time; on
  the command line and through the API, a document whose balloons hold hundreds of words can
  take minutes to place, and one that asks for a page of enormous size can take memory to
  match. A picture whose artwork contract has the 100,000 corners it may have costs seconds for
  each panel lettered over it, and a document may hold many panels. Run a compile of documents you do not trust in a process with a time and a memory
  limit of its own.
- **Authentication, encryption, and rate limits** for `scenet mcp` over HTTP: put them in
  front of it.
- **A picture's contents.** A PNG or JPEG named by a document is embedded as it is, into the
  PDF and into an SVG built with `--embed-images`. Scenet reads its header. It checks a PNG's
  image data against that header; in a JPEG it looks for the end marker and nothing more. It
  does not look at what either shows.
- **A responsive playground tab.** The compiler runs on the page's own thread, so a hostile
  shared link can make the tab stop answering until it is closed.
- **The default root, for a document you did not write.** It is the document's folder, or the
  folder of a `scenet.toml` above it: a document saved below someone's project reads within
  that project. Pass `--root` a folder of the document's alone.
