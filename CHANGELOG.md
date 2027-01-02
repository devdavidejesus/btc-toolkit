# Changelog

All notable changes to btc-toolkit. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning follows [SemVer](https://semver.org/). The `--json` output follows the stability policy in
[`docs/json-schema.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/docs/json-schema.md).

## [Unreleased]

### Changed
- `opreturn`: read the outputs from the raw transaction and check that it hashes to the txid asked for, so the API
  cannot alter a message, leave one out or invent one (it can still say that the transaction was not found). It still
  makes one request (`/tx/:txid/hex`), and the `--json` keys do not change; the text output says that the check was done.
- Docs: the README demos were re-recorded with 1.9.1.
- CI: the hash-pinned CI tools moved from `.github/requirements` to `ci/requirements`. GitHub refuses a Dependabot pull
  request that changes them under `.github/`, so their updates failed.

### Fixed
- `tx`: reject transactions with empty `vin` or `vout` as `MempoolAPIError`.
- `inscription`: reject non-list `witness` values (including `0`, `false`, `""`, `{}`) as `MempoolAPIError`.
- `encoding`: validate public key prefixes and bare multisig `m`/`n` counts (up to 20 keys) in `script_type`.
- `tx`, `inscription`: reject non-object coinbase `prevout` values (`""`, `0`, `false`, `[]`), whitespace in `scriptpubkey` and `witness` hex strings, and empty `vin` in `inscription` as `MempoolAPIError`.

## [1.9.1] — 2026-12-23

Three fixes for hostile input: invisible text in on-chain messages, the size limit on redirects, and malformed HTTP
responses. The `--json` output and the exit codes keep their meaning.

### Changed
- Tests: `detect_address_type` is tested with real P2WSH, P2TR, P2A and witness v2 addresses, `script_type` with wrong
  P2PKH and P2SH endings, and the base58 length limit by its message. Contributed by @iyazici00 (#124).
- Tests: `verify` is tested with a SegWit transaction that is 64 bytes long without its witness (CVE-2017-12842).
- Docs: the README demos were re-recorded with 1.9.0.

### Fixed
- Terminal: characters that show nothing but that Unicode does not class as format characters (variation selectors,
  Hangul fillers and others) are now shown escaped in on-chain text, API responses and echoed input. A whole message
  could be hidden in them after a visible one. A single emoji or text presentation selector after a visible character is
  kept.
- API: the body of a redirect is no longer read. It was read whole, outside the 32 MB limit on a response, so a hostile
  API could fill the memory.
- API: a response with a negative chunk size is an API error (exit code `1`) on every Python release. On those whose
  `http.client` does not refuse it, it was reported as invalid input (exit code `2`), or ended `fees` with a traceback.

## [1.9.0] — 2026-12-06

Ctrl+C now stops btc-toolkit cleanly, one more API answer is checked, and the shell completions offer every option.
Six community pull requests are part of this release. The `--json` output keeps its keys and their meaning; the exit
codes gain `130`, for Ctrl+C.

### Added
- Exit code `130`: pressing Ctrl+C stops btc-toolkit without a Python traceback. The process ends by SIGINT on Linux
  and macOS, so the shell reports `130` and a shell loop stops; on Windows it exits with `130`. Output a batch already
  printed is kept. The console script now runs `btc_toolkit.cli:main`; an editable install (`pip install -e .`) made
  before this release keeps the old script until it is reinstalled. Contributed by @jay23606 (#113).

### Changed
- Tests: `tests/test_api_paths.py` checks the API paths that `balance`, `address`, `utxo`, `tx`, `opreturn`,
  `inscription`, `decode --txid`, `block latest` and `verify` request, in order, so a mistyped endpoint fails a test.
  Contributed by @omarelshamy25x (#120).
- Tests: `verify` is tested with a header whose `bits` encode an invalid target, with a target easier than the
  mainnet or testnet limit, and at the edge of the "strong" threshold. Contributed by @omarelshamy25x (#118).
- Tests: `verify` is tested with a confirmed status that has no block hash or no block height. Contributed by
  @iyazici00 (#117).
- Tests: the shell completion tests check the short options, the top-level options, the `--network` values and the
  options that take a value against the CLI's parser, as they already checked each command's long options.
  Contributed by @jay23606 (#121).
- Tests: the output a batch already printed is checked to be flushed before Ctrl+C ends the process.
- Docs: the README demos were re-recorded with 1.8.5.
- CI: the weekly live smoke test gives each command two minutes and prints each result as it goes, so a slow or
  unreachable API fails the checks one by one instead of running the job into its time limit with no output.

### Fixed
- `tx`, `opreturn` and `inscription` refuse an API answer to `/tx` that has no `txid` field (exit code `1`), as they
  already refused one that names a different transaction. Before, a missing `txid` was taken to mean the requested
  one. Contributed by @pkray2012 (#115).
- Shell completions: zsh completes `--help`, `--version`, `-h` and `-v` at the top level, and bash completes the
  short flags (`-n`, `-h` in a subcommand; `-h`, `-v` at the top level). Contributed by @jay23606 (#121).
- Docs: the `block --json` example in `docs/json-schema.md` showed an empty `merkle_root`, which `block` has refused
  since 1.8.4. It is now the real output for the genesis block.

## [1.8.5] — 2026-12-03

More of the API's answers are checked, and two of the changes are community contributions. The `--json` output
keeps its keys and their meaning; an answer that leaves out one of a few more fields a command needs, or that
contradicts itself (a negative confirmed or total balance, an unconfirmed transaction with a block height, a coinbase
that pays a fee), is now refused (exit code `1`) instead of shown.

### Fixed
- `balance` and `address` refuse an API answer whose confirmed or total balance is negative (exit code `1`, with a
  message to try again) instead of showing a negative balance. A negative unconfirmed amount with a total of zero or
  more is still accepted. Contributed by @omarelshamy25x (#111).
- An API answer that leaves out an input's `sequence`, a block's `previousblockhash` (only the genesis block has
  none), or the block time of a confirmed transaction or the block height of a confirmed UTXO is an API error (exit
  code `1`), as other missing fields already were. Before, a missing `sequence` read as final, hiding a
  replace-by-fee signal; a block without its previous hash was shown as if it were the genesis block; and the others
  were shown as missing (`null` in `--json`). An unconfirmed transaction that comes with a block height or time, or an
  unconfirmed UTXO that comes with a block height, is refused too. `tx` also refuses a coinbase transaction whose fee
  is not zero or that has more than one input, and a transaction with an input other than the first marked as a
  coinbase.

### Changed
- Docs: `docs/json-schema.md` says which keys can be `null`, the values of `status`, and that an unconfirmed amount can
  be negative (contributed by @iyazici00, #110), and that a confirmed or total amount never is.
- Docs: the README says which API answers are refused, how releases are built and how to check one, and links the
  good first issues; `docs/commands.md` and `SECURITY.md` say the same about refused answers. The README demos were
  re-recorded with 1.8.4.

## [1.8.4] — 2026-12-03

Fixes from an independent audit of the whole project: commands check more of what the API answers, the wheel can be
rebuilt byte for byte from its tag, and the release workflow refuses a tag that is not signed. The `--json` output
keeps its keys and their meaning; an API answer that is missing a field a command needs, or that is about another
address or block, is now refused (exit code `1`) instead of shown.

### Added
- Release: the wheel can be rebuilt byte for byte from its tag with the pinned build tools and a CPython that uses the
  reference zlib; the release build fixes the wheel's file timestamps to the tagged commit's time, and CI checks on
  every pull request that a fresh clone rebuilds the same wheel. See "Rebuild" in `docs/releases.md`.

### Changed
- Release: the workflow refuses a tag that is not signed with the maintainer's SSH key, before anything is built or
  published.
- Release: a new run for a version already on PyPI but without a GitHub Release stops and says how to finish the
  release, instead of succeeding without one; a run also stops, instead of publishing, when PyPI cannot say whether
  the version exists. The signing tools are installed in a virtual environment of their own, not into the Python of
  the step that creates the release, and the build and signing tools are installed from wheels only; CI checks on
  every pull request that the signing tools install.
- CI: Dependabot also keeps the hash-pinned CI tools in `.github/requirements` up to date, and proposes a new version
  of an action or CI tool (security updates aside) only once it is a week old. When the fuzzer finds a failure, the
  input that caused it is kept as an artifact of the run.
- `SECURITY.md` says which versions receive security fixes, and gives an email address for reports.
- Docs: `docs/python-api.md` warns that `verify_tx` returning normally does not mean the proof is strong (check
  `work`), says that `detect_address_type` does not validate, names the module of each result type, explains the
  `"custom"` network, and gains a "Stability" section: the functions, types and exceptions it lists follow semantic
  versioning. The release docs show how to compare a whole sdist with its tag, and the zsh and fish completion scripts
  how to install them when the completions directory does not exist yet. The README mentions the awesome-bitcoin
  listing, its roadmap no longer lists the cookbook (shipped in 1.8.3), and its demos were re-recorded with 1.8.3.
- Python API: an unknown `network` raises `ValueError` even after `set_api_base()`, and `"custom"` without
  `set_api_base()` explains that it needs one.
- CI: the weekly live test also reads a coinbase transaction, an OP_RETURN output without an address and a block by
  height, so a required API field that the real API leaves out shows up there.
- CI: every job has a `timeout-minutes` limit, so a stuck job stops in minutes instead of running for up to six
  hours; a new push to a pull request cancels the older Tests, Fuzz and CodeQL runs of that pull request (pushes
  to `main` and scheduled runs are never cancelled); jobs that ran on `ubuntu-latest` run on `ubuntu-24.04`, so
  the Ubuntu release no longer changes underneath the project (`ubuntu-latest` is moving to Ubuntu 26.04; moving
  to it will be a change of its own). The `macos-latest` and `windows-latest` compatibility jobs keep their labels,
  because branch protection requires those check names. The fuzzer stops any input that runs for more than 30
  seconds and reports it as a failure, so a hang shows up before the job's time limit. The Scorecard job now fails
  if the Scorecard API rejects its results, instead of only warning, and still uploads its results file to the
  Security tab.

### Fixed
- The sdist ships `docs/`, so the test suite passes when it is run from the unpacked sdist, as distributions do
  (`tests/test_cookbook.py` reads the docs; the 1.8.3 sdist failed there). CI now runs the suite from the sdist.
- `address` and `balance` report the address you asked for, and refuse an API answer about another address. Before,
  they showed the API's `address` field and decoded its type, so a lying API could change both.
- An API response missing a field a command needs, or with a negative amount, size or fee rate, is an API error
  (exit code `1`). Before, a missing field read as 0, so an empty answer showed fee rates of 0 sat/vB or a balance of
  zero. `tx` also refuses a fee that is not the inputs minus the outputs.
- `tx --inputs --json` shows a coinbase input as the null outpoint, as mempool.space and `decode` do: `"prev_txid"`
  of 64 zeros and `"prev_vout": 4294967295` (also in `TxInput` from `get_tx(..., inputs=True)`). Before, with a
  self-hosted Mempool that uses its Electrum or Bitcoin Core backend instead of Esplora (as on Umbrel and Start9), it
  showed `"prev_txid": ""` and `"prev_vout": 0`, which is what that backend sends for a coinbase input.
- `block` refuses an answer about a block other than the one asked for (another hash or another height).
- `opreturn` finds the OP_RETURN outputs, and reads what they carry, from the script bytes instead of the API's
  `scriptpubkey_type` and `scriptpubkey_asm` labels. In a non-standard script, reading stops at the first opcode that
  is neither a data push nor a number (`OP_CHECKSIG`, say): pushes after it are no longer included, and if no data
  comes before it, the bytes from that opcode on are shown as they are.
- `verify` with your own API and no `-n` (an unknown chain) accepts regtest's proof-of-work limit, so a regtest
  proof is reported as weak work, as documented, instead of failing as a forgery.
- No traceback when stdout or stderr is closed, when the output cannot be written (a full disk), or for an API URL
  whose host name is not valid (`http://a..b/api` is rejected with exit code `2`). With stderr closed, errors are
  dropped instead of being printed to stdout.
- An empty `--api-url ""` (an unset shell variable) is an error (exit code `2`) instead of a silent fallback to
  mempool.space.
- `verify` names the block by its hash in its first line, and shows the height, which the API reports, on the line
  below. `decode --txid` says, for a segwit transaction, that the txid does not cover the witness.

### Security
- API: a redirect is followed only to the same host, and never from https to http; ftp:, file: and data: URLs are
  not handled at all. Before, a hostile API could send the requests to another server, drop TLS, or hang a command
  on a slow FTP server. A response shorter than its Content-Length is an error.
- Terminal: invisible format characters (zero-width spaces, Unicode tag characters) in on-chain text, API responses
  and input are shown escaped, like control characters, so text cannot hide from the reader what a program reading
  the output sees.
- CI: the release job signs with dnspython 2.9.2 (CVE-2026-128089, excessive memory and CPU use from a crafted WKS
  record in a zone file). dnspython reaches the signing tools through email-validator and never parses zone files
  there; btc-toolkit itself has no dependencies, and the built wheel's contents are unchanged.

## [1.8.3] — 2026-11-10

Fixes from a read-through of the whole project, the first contributed documentation, and the first immutable
GitHub Release. The `--json` output keeps its keys and their meaning.

### Added
- `docs/cookbook.md`: eight `--json` recipes with `jq`, each with a real mainnet sample output, linked from
  the README and the `docs/commands.md` index (#63). `tests/test_cookbook.py` checks that every recipe uses a real
  command and flags and only keys documented in `docs/json-schema.md`. Contributed by @Cael-Pairrett.
- Releases are immutable from 1.8.3 on: once published, a GitHub Release's tag and files cannot be changed, and
  GitHub signs an attestation for it. `docs/releases.md` shows how to check it with `gh release verify`.

### Security
- CI: `.github/requirements/sign.in` states the certifi floor (2026.10.19, GHSA-6q48-6c7w-9gw2) explicitly, so
  dependency scanners see what `sign.txt` already pins. The pinned versions are unchanged.
- CI: the release job builds with setuptools 84.2.1 (GHSA-xmj3-9gf7-h52w, a Windows path escape in legacy wheel
  installation) and signs with dnspython 2.9.1 (GHSA-45c3-73f7-pv4m, CPU exhaustion when decompressing DNS names).
  Neither is used by btc-toolkit itself, which has no dependencies; the built wheel's contents are unchanged.

### Fixed
- A reader that stops early (`btc-toolkit tx - --json | head -1`) no longer ends in a `BrokenPipeError` traceback:
  the command stops quietly, with exit code `1`.
- Text output no longer crashes with `UnicodeEncodeError` when stdout is not UTF-8, as on Windows with the output
  redirected to a file or a pipe (before Python 3.15): characters the encoding lacks are printed as `?`. `--json`
  output is ASCII and was not affected.
- `opreturn` and `tx` showed a short invalid txid twice in the header (`TXID: abc...abc`); it is now shown whole, as
  `verify`, `inscription` and `decode` do.
- Docs: `docs/json-schema.md` still said that, for a block's last transaction, the next `position` verifies too.
  Since 1.8.2 that position is refused. The README's Scripting section said every command reads many items from
  stdin or `--file`; `fees` and `decode` do not.
- Tests: in four test files the `if __name__ == "__main__"` block sat in the middle, so running one of them directly
  (`python -m tests.test_cli`) skipped the classes after it, 48 tests in all. `python -m unittest discover` and CI
  were not affected.

### Removed
- `assets/.gitkeep`, a placeholder from when the directory was empty.

## [1.8.2] — 2026-10-22

Fixes found by running every command and every shell completion by hand on macOS, and by an independent audit of
`verify` and the parsers. The `--json` output keeps its keys and their meaning.

### Added
- Static fish shell completion (`completions/btc-toolkit.fish`) alongside bash and zsh, contributed by @montionugera
  (#69).
- `btc_toolkit.api.BadRequestError`, a `MempoolAPIError` for HTTP 400.
- A test that presses Tab in a real zsh, bash and fish, for commands, options after the command and after an operand,
  and `-n` network values.
- `.github/FUNDING.yml`: GitHub's Sponsor button links to the README's on-chain Support section.
- `CODE_OF_CONDUCT.md` (Contributor Covenant 3.0), issue forms for bug reports and feature requests (security
  reports go to private reporting), and a pull request template.
- Python 3.15 in the CI test matrix and the package classifiers.

### Fixed
- zsh completion (#58): Tab completed the command names but none of their options or values (`tx --in`, `block 0 -n s`
  completed nothing). It now completes every option and the `-n` networks, after the subcommand and after the
  txid, address or block.
- `verify`: the Merkle proof of a block's last transaction also hashed to the root at positions past it, where Bitcoin
  pairs a duplicated node. Those positions are now refused, so the reported `position` is always a real
  transaction's. The verdict itself was not affected: the transaction was in the block.
- `utxo` on an address with tens of thousands of UTXOs, which the API refuses with HTTP 400, now says so and points
  to `balance` instead of a bare "API error 400: Bad Request".
- `block` showed a difficulty below 1 (signet, regtest) as `0`; it now shows it with four significant digits, as
  `verify` does.
- With `--api-url` or `$BTC_TOOLKIT_API_URL`, the line under the banner says "custom API" instead of
  "Mempool.space API".
- Text output also escapes the Unicode line and paragraph separators (U+2028, U+2029) in on-chain text and echoed
  input, like other control characters.
- The sdist ships `completions/`: in 1.8.1, the test suite failed 4 completion tests when run from the sdist.

### Changed
- The fuzzer now also covers `verify` and the address overview: `verify_tx` is fed arbitrary API answers and,
  half of the time, answers that agree with each other, so every check up to proof of work is reached.
- Docs: the exit-code note says which commands return `1` for an unconfirmed transaction (only `verify`), and
  `SECURITY.md` says that the repository's only lockfiles pin CI tools.
- Docs: `SECURITY.md` and `docs/releases.md` say that release tags are signed with the maintainer's SSH key
  from 1.5.0 on, and how to verify one.
- Docs: the 50 T threshold behind `"work": "strong"` is btc-toolkit's own, not a consensus rule, and a script
  that must reject forged proofs should check `work`, not only `verified`.
- README: a shorter entry page, with a new "What it verifies, and what it doesn't" table, command by command. The
  full command reference moved to `docs/commands.md`, and the project layout and testing notes to `CONTRIBUTING.md`.
  It also lists btc-toolkit on bitcoin.org's Development page, and no longer lists fish (#62) or zsh (#58)
  completion as next.

### Security
- Release pipeline: signing now uses sigstore 4.5.1 with certifi 2026.10.19, and publishing uses
  pypa/gh-action-pypi-publish v1.14.3. Both drop the emSign ECC Root CA - G3 after the eMudhra CA incident
  of October 2026. The package itself never bundled certificates: it uses Python's default TLS context, and so
  the system's certificates.

## [1.8.1] — 2026-10-15

A new look, and a PyPI page that describes 1.8.0. The commands and the `--json` output are the same as in 1.8.0.

### Changed
- New visual identity, built on the Bitcoin logo and its orange (`#F7931A`): `assets/icon.svg`, a README header
  for GitHub's light and dark themes (`assets/logo.svg`, `assets/logo-dark.svg`) and the social preview. They are
  generated by `.github/scripts/make_brand.py` from pinned, hash-checked fonts (JetBrains Mono, IBM Plex Sans;
  SIL Open Font License), so the images can be rebuilt and reviewed from code.
- The banner at the top of the text output is Bitcoin orange (256-colour palette) instead of cyan. `NO_COLOR` and
  piped output still print it without colour.
- The PyPI summary and the README's opening lines describe what the tool does since 1.8.0: read and verify Bitcoin
  from the terminal (OP_RETURN, inscriptions, raw transactions, offline address checks, Merkle-proof verify).
- README: btc-toolkit's listing among the developer tools in Jameson Lopp's Bitcoin resources.

## [1.8.0] — 2026-10-15

Four new commands (`verify`, `decode`, `validate`, `inscription`), `tx --inputs/--outputs`, and fixes from two
independent audits. No command or option is removed and the `--json` output only gains keys; the changes in
behavior are listed under Changed.

### Added
- `verify <txid>`: checks a transaction is in a block by computation instead of trusting the API's "confirmed". It
  recomputes the txid from the raw transaction, the Merkle root from the proof (refusing any pair of nodes that is
  also a valid 64-byte transaction, CVE-2017-12842), the block hash from the 80-byte header that must contain that
  root, and the header's proof of work. The verdict depends only on the work proven: "strong" (`✓ VERIFIED`) for a
  mainnet header at difficulty 50 T or more, about 2^77.5 hashes to forge; "weak" otherwise (older blocks, testnet,
  signet, an unknown chain), where the data is consistent but cheap to fake. It does not prove the block height or
  that the block is in the chain everyone follows; only a full node does.
- `decode <rawtx>`: decodes a raw transaction offline — legacy or SegWit — with txid, wtxid, size, weight, vsize,
  every input, witness and output (address and script type). `decode --txid <txid>` fetches the raw transaction and
  checks that it hashes to that txid.
- `validate <address>`: checks an address offline — Base58Check, bech32 (BIP 173) or bech32m (BIP 350) checksum,
  network and type — against the BIPs' official test vectors. Nothing is sent.
- `inscription <txid>`: finds Ordinals inscription envelopes in a transaction's Taproot inputs and shows each one's
  ID, content type, encoding, metaprotocol, parents, delegate, pointer, body size and SHA-256, and the text of a text
  inscription, following ord's own parsing rules. Envelope detection, not the ord index: no inscription numbers, sats
  or owners.
- `tx --inputs` and `tx --outputs`: every input (the output it spends, its value and address) and every output (its
  address, and whether it is spent and by which transaction). Addresses are computed locally from each script.
- `opreturn` names known protocol markers, by prefix, in a new `protocol` key: `runes` (a Runestone), `omni`, and
  `witness_commitment` (BIP 141, in a coinbase). They are tagged, not decoded.
- `-n` now works together with `--api-url`, to say which chain your own instance serves (before, `--api-url` always
  meant an unknown, `custom` chain). Results never link to mempool.space when you use your own instance. `validate`,
  and `decode` without `--txid`, ignore `$BTC_TOOLKIT_API_URL`: they are offline.
- Address types now include P2A (pay-to-anchor) and future witness versions (`witness_vN`).
- The fuzzer covers every new parser (raw transactions, addresses, scripts, inscription envelopes, block headers,
  Merkle proofs), and the weekly live test checks `verify`, `decode`, `validate`, `inscription` and `tx --outputs`
  against real transactions.

### Changed
- `balance`, `address` and `utxo` validate the address offline, checksum included, before any request: a typo or
  an address from another network is invalid input (exit code 2) and is never sent to the API. It used to reach the
  API and come back as an HTTP 400 (exit code 1).
- `address` reports the type decoded from the address itself.

### Security
- Text mode escapes control characters everywhere, not only in on-chain text: error messages (which can carry text
  from the API, such as an HTTP status reason), and input echoed back (a txid, address or block reference, possibly
  read from a `--file` someone else wrote). Block hashes, previous-block hashes, merkle roots and UTXO txids from the
  API must be 64 hex digits; anything else is an API error (exit code 1). JSON output was already escaped.

### Fixed
- A malformed `--api-url` or `$BTC_TOOLKIT_API_URL` (no `http://` or `https://`, no host, a bad port, spaces,
  non-ASCII characters, a user name or password, a query or a fragment) is now invalid input, exit code 2, with a clear
  message, before any request. A URL without a scheme used to end in a traceback; the others were retried and
  reported as connection errors.
- A response is read with limits: at most 32 MB, and within about twice the timeout. A server sending one byte at a
  time could otherwise keep the tool waiting forever.
- `tx` and the other transaction commands check that the API's answer is about the txid asked for.
- A lone surrogate in input (an undecodable byte) is escaped like any control character, instead of a traceback on a
  strict UTF-8 terminal.
- A JSON response nested too deeply to parse is an API error (exit code 1) instead of a traceback.
- `tx` no longer flags a coinbase transaction as RBF: a coinbase input cannot be replaced, whatever its sequence.
- An address with non-ASCII letters is rejected locally (exit code 2) with the usual message, instead of an
  encoding error.
- `opreturn --json` reports the txid normalized (lowercase, trimmed) at the top level and in `outputs[].txid`; both
  used to echo the input as typed.
- Documentation: the JSON error keys per command, how amounts and rates are typed, what `--limit` and
  `--confirmed-only` do to `utxo` output, and that only lines starting with `#` are comments in a `--file`.
- README: a quick start, with the rule that options go after the command (`btc-toolkit fees --network signet`), and
  how to install and run with [uv](https://docs.astral.sh/uv/) (`uvx btc-toolkit`, `uv tool install btc-toolkit`).

## [1.7.2] — 2026-10-10

A documentation release: the code is the same as in 1.7.1. It republishes the README on PyPI with the
corrections below.

### Added
- Homebrew install on macOS and Linux: `brew install devdavidejesus/tap/btc-toolkit`. The formula, in
  [devdavidejesus/homebrew-tap](https://github.com/devdavidejesus/homebrew-tap), installs the PyPI sdist pinned by
  its SHA-256, plus the bash and zsh completions. `docs/releases.md` describes how the formula is updated after
  each release.

### Fixed
- README and documentation claims that did not match the code: `--api-url` points to a self-hosted Mempool
  instance, not to a node; retries happen on HTTP 429, 500, 502, 503 and 504 only; `--timeout` applies to each
  network operation of each attempt; a new command also needs shell completions and tests; `tx` shows input and
  output totals; `$BTC_TOOLKIT_NETWORK` is ignored when an API URL is set. SECURITY.md now mentions the Sigstore
  bundles on GitHub Releases, and the CI lists in CONTRIBUTING.md and `docs/releases.md` include coverage,
  type-checking and the fuzzer.

## [1.7.1] — 2026-10-08

Fixes from a full audit of the code, the documentation and the release pipeline.

### Security
- On-chain text is printed with control characters escaped. Anyone can write an OP_RETURN: a message carrying
  ANSI/OSC escape sequences could rewrite the terminal screen or window title, and bidirectional-text controls could
  reorder what is shown. JSON output was already escaped.
- The release build no longer installs an unpinned setuptools: the build backend is pinned by hash, like the build
  tool, and the package is built with `--no-isolation`.
- A tag is only published if it points to a commit on `main`. Runs for the same tag never overlap, and a duplicate run
  publishes nothing: on v1.7.0 one tag push started three release runs; the first published and the duplicates failed
  at the PyPI upload.

### Fixed
- A malformed API response no longer crashes with a traceback. Every field the parsers read is type-checked, so a
  wrong type or an out-of-range value anywhere (null, a string for a number, a list of strings for a list of objects,
  a number too large for 64 bits) is a clean API error, exit code 1, and one bad response no longer aborts a batch.
  The fuzzer now covers every API parser and the values derived from it, not only the OP_RETURN decoder.
- An OP_RETURN output without data (a bare OP_RETURN, OP_RETURN OP_0, a Runestone marker with nothing after it) was
  skipped, so the command reported "No OP_RETURN outputs" and `op_return_count: 0`. It is now listed with an empty
  payload. The raw-script fallback also reads OP_PUSHDATA4 and skips OP_0 and the small-number opcodes, and a
  non-standard script keeps its bytes: a push that runs past the end returns the bytes that are there.
- `opreturn --raw` printed the banner, header and link around the hex. It now prints only the payload hex, one line
  per OP_RETURN output, with errors on stderr.
- `$BTC_TOOLKIT_API_URL` overrode an explicit `--network`; flags now always win. An unsupported
  `$BTC_TOOLKIT_NETWORK` (e.g. `testnet4`) silently fell back to mainnet; when it is used (no API URL set), it is now
  an error, exit code 2.
- Address types on signet were always `unknown`, and with `--api-url` only mainnet prefixes were recognised. Signet
  uses testnet's prefixes, and a custom API accepts every network's, including regtest's `bcrt1`. A `bc1p…` address
  of the wrong length was labelled P2TR; Taproot now requires a 32-byte key.
- `block latest` reported a non-numeric answer from the API (e.g. an HTML error page) as invalid user input, exit
  code 2; it is an API error, exit code 1. A 64-character block hash made only of digits was treated as a height.
- `--timeout nan`, `--timeout inf` and very large timeouts were accepted and then crashed; the timeout must be more
  than 0 and at most one day (86,400 s).
- `fees`: the mempool's total fee is sent as BTC × 1e8 and could arrive as 28999999.999999996; it is rounded, not cut
  down to 28,999,999 sats.
- `--file` with a byte-order mark (Windows Notepad) failed on the first item.
- `utxo --limit` accepted 0 and negative values; it must be at least 1.
- Text-mode links always pointed to mainnet's mempool.space; they now follow `--network`, and are omitted for a
  custom API.
- The shell completions offered the same flags for every command: `--raw`, `--confirmed-only` and `--limit` were
  missing, and `--file` was offered for `fees`, which rejects it. Each command now gets exactly the flags it accepts,
  and a test keeps the completions in sync with the CLI.
- The release notes check rejects an empty CHANGELOG entry, and the oldest entry no longer runs into the link list.
- The sdist ships `tests/__init__.py`, so the documented test command works from an unpacked sdist.
- Documentation: the README architecture tree and `balance` description, the exit-code reference (which errors are
  plain text), the input-validation and transport wording in SECURITY.md, `detect_address_type`'s `unknown` result,
  and outdated docstrings.

### Changed
- Refreshed the hash-pinned CI tool requirements (transitive dependencies only; the pinned tools are unchanged).

## [1.7.0] — 2026-10-07

### Removed
- Python 3.10, which reached end of life on 2026-10-01, following the documented support policy. btc-toolkit now
  requires Python 3.11 or newer. 1.6.2 keeps working on 3.10, and `pip` on 3.10 keeps installing it.

### Added
- CI measures line and branch coverage on every pull request (coverage.py, pinned by hash) and fails below 90%.
- Tests for the OP_RETURN parser edge cases that coverage showed untested, including `OP_PUSHDATA2` — the path
  that decodes messages larger than 255 bytes. `opreturn.py` coverage went from 83% to 99%.

## [1.6.2] — 2026-09-27

### Fixed
- Low-level network failures were not retried: the server closing the connection without a response
  (`RemoteDisconnected`), a read timeout or a truncated body escaped the retry logic, crashed with a traceback
  and, in batch mode, aborted the whole batch. Found decoding a real 1,170-transaction batch. They are now
  retried with backoff like any transient failure, and a batch always processes every item.
- A response that is not valid JSON or UTF-8 (for example an HTML error page) raised `ValueError`, which the
  CLI reports as invalid user input (exit code 2). It is now an API error (exit code 1).

## [1.6.1] — 2026-09-27

### Fixed
- A malformed OP_RETURN script in an API response was reported as *invalid input* (exit code 2), blaming the
  user for bad upstream data. It is now a clean API error (exit code 1). Found by the new fuzzer.

### Added
- Coverage-guided fuzzing ([Atheris](https://github.com/google/atheris)) of every parser of untrusted data, on each
  push and pull request and weekly: `fuzz/fuzz_parsers.py`.
- GitHub Releases are created by the release workflow, with the files signed by Sigstore (keyless, using the
  workflow's identity) and the notes taken from this changelog. A tag without a changelog entry cannot be published.
- A documented policy for supported Python versions: each is dropped in the first minor release after its end of life.
- CodeQL static analysis (SAST) of the Python package and of the GitHub Actions workflows, on every push and pull request.

### Changed
- CI runs the test suite with the standard library's `unittest`, straight from the source tree: no package
  and no test runner are installed. `pytest` still works for contributors who prefer it.
- The CI tools that are still installed (`build`, `ruff`, `mypy`) are pinned by hash in `.github/requirements/`
  and installed with `--require-hashes`: a tampered package on PyPI fails the build instead of running in it.
- `CONTRIBUTING.md` documents the contribution process and requirements, including tests with every change.
- `SECURITY.md` links the private vulnerability reporting form directly and commits to a 14-day initial response.

## [1.6.0] — 2026-09-27 — Typed

### Added
- The package ships `py.typed`: projects using btc-toolkit as a library get real types in their type checker.
  The whole package passes `mypy --strict`, enforced in CI.
- `docs/python-api.md`: functions, result types and error hierarchy of the Python API.
- OpenSSF Scorecard: an independent, signed supply-chain assessment, published weekly, with a README badge.
- Private vulnerability reporting enabled on the repository (referenced by `SECURITY.md`).

### Fixed
- An unexpected JSON shape from the API (upstream drift) now raises a clean `MempoolAPIError` — exit code 1 with a
  readable message — instead of crashing with an `AttributeError` traceback.

## [1.5.0] — 2026-09-26 — Provenance

### Added
- Releases are published by GitHub Actions through **PyPI Trusted Publishing** — no API token exists anymore —
  with **PEP 740 attestations**: signed provenance linking every file on PyPI to this repository and workflow run.
- `NO_COLOR` support ([no-color.org](https://no-color.org)).
- Weekly live smoke test against mainnet: reads known on-chain facts to catch upstream API drift that mocked
  tests cannot see.
- CI: Python 3.14; macOS and Windows jobs; the built wheel is installed and tested as users get it; zero
  dependencies enforced on the wheel metadata; ruff lint.
- `CHANGELOG.md`; Changelog and Security links on PyPI.

### Changed
- Packaging uses PEP 639 SPDX license metadata (the deprecated form stops building in 2027).
- GitHub Actions pinned by commit SHA, kept current by Dependabot.
- Test coverage of the CLI layer from 62% to 92% (144 tests).

## [1.4.0] — 2026-09-10 — Automation & Trust

### Added
- Environment variables `BTC_TOOLKIT_API_URL`, `BTC_TOOLKIT_NETWORK`, `BTC_TOOLKIT_TIMEOUT` (flags always win).
- `--timeout`.
- Batch mode: stdin (`-`) and `--file` on tx, opreturn, balance, address, utxo, block; `--json` emits JSON Lines.
- `SECURITY.md` (threat model), `docs/json-schema.md` (stability policy), `docs/releases.md`.

### Fixed
- `--json` mode now exits 2 on invalid input in every command, matching text mode.

## [1.3.1] — 2026-09-07

### Fixed
- Python 3.10/3.11: two multi-line nested f-strings (3.12+ grammar) made the CLI fail to import. Broken since
  July; exposed by the new CLI test suite.

## [1.3.0] — 2026-09-07 — Sovereignty

### Added
- `--api-url` on every command: point the toolkit at your own Mempool instance.
- Signet (`--network signet`).
- Static bash and zsh completions.

## [1.2.1] — 2026-09-02

### Fixed
- PyPI page: repackaged README without a reference to a deleted screenshot.

## [1.2.0] — 2026-09-02

### Added
- `address`: aggregated overview with offline address-type detection.
- Retry with backoff on transient failures (429, 5xx, network); documented exit codes.

## [1.1.1] — 2026-07-26

### Fixed
- Images render on the PyPI page (absolute URLs).

## [1.1.0] — 2026-07-26

### Added
- `tx`: full transaction inspector (status, fees, size, I/O, coinbase and RBF flags).

## [1.0.0] — 2026-07-25

First stable release: `opreturn`, `balance`, `fees`, `block`, `utxo` — the original five-phase roadmap.

## Pre-1.0 — 2026-07-25

- 0.4.0 — block explorer · 0.3.0 — fee estimator · 0.2.0 — balance checker and unified CLI.
- Phase 1 (untagged) — OP_RETURN reader.

[Unreleased]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.9.1...HEAD
[1.9.1]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.9.0...v1.9.1
[1.9.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.8.5...v1.9.0
[1.8.5]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.8.4...v1.8.5
[1.8.4]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.8.3...v1.8.4
[1.8.3]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.8.2...v1.8.3
[1.8.2]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.8.1...v1.8.2
[1.8.1]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.8.0...v1.8.1
[1.8.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.7.2...v1.8.0
[1.7.2]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.7.1...v1.7.2
[1.7.1]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.7.0...v1.7.1
[1.7.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.6.2...v1.7.0
[1.6.2]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.6.1...v1.6.2
[1.6.1]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.2.1...v1.3.0
[1.2.1]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/devdavidejesus/btc-toolkit/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/devdavidejesus/btc-toolkit/releases/tag/v1.0.0
