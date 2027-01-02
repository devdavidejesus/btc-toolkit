# Contributing to btc-toolkit

Thanks for considering a contribution. Bug reports, questions and pull requests
are all welcome. Everyone taking part follows the
[Code of Conduct](https://github.com/devdavidejesus/btc-toolkit/blob/main/CODE_OF_CONDUCT.md),
and issues labelled [`good first issue`](https://github.com/devdavidejesus/btc-toolkit/contribute)
are a good place to start.

## Reporting bugs and requesting features

Open an [issue](https://github.com/devdavidejesus/btc-toolkit/issues). For a bug,
include the command you ran, what you expected, what happened, and the output of
`btc-toolkit --version`. Transaction IDs and addresses are public data, so
including them is fine.

**Security issues are different:** please do not open a public issue. Follow
[`SECURITY.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/SECURITY.md).

## How changes are made

1. Fork the repository and create a branch from `main`.
2. Make your change, with tests (see below).
3. Open a pull request against `main`. Every pull request runs the full CI:
   the test suite on Python 3.11–3.15 (Linux) and on macOS and Windows, a test of
   the built wheel (which must declare no dependencies), a byte-for-byte rebuild
   of the wheel, the suite run from the unpacked sdist, `ruff`, `mypy --strict`, line and branch coverage (90% floor),
   the Atheris fuzzer and CodeQL. `main` is protected — a
   pull request can only be merged when all required checks pass.
4. The maintainer reviews and merges. Releases are cut from `main` by tag and
   published by GitHub Actions (see
   [`docs/releases.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/docs/releases.md)).

## Requirements for contributions

- **Standard library only.** btc-toolkit has zero runtime dependencies; a change
  that adds one will not be merged.
- **Tests come with the change.** New functionality and bug fixes must include
  tests in `tests/`, written with `unittest`. All API calls are mocked — the
  suite must run offline. CI measures line and branch coverage on every pull
  request and fails below 90% (`python -m coverage run -m unittest discover -s tests -t .`
  then `python -m coverage report`).
- **Types and lint are clean:** `mypy --strict btc_toolkit/` and
  `ruff check btc_toolkit/ tests/ fuzz/ .github/scripts/` pass.
- **New parsers of untrusted data get a fuzz target** in `fuzz/fuzz_parsers.py`.
- **The `--json` output is a contract.** Follow the stability policy in
  [`docs/json-schema.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/docs/json-schema.md):
  adding keys is fine; renaming or removing them needs a major version.
- **Claims are verifiable.** Any transaction ID, address or on-chain fact in docs
  or tests must be checkable against the chain.
- User-visible changes get a line in
  [`CHANGELOG.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/CHANGELOG.md) under `[Unreleased]`.

## Project layout

```
btc-toolkit/
├── btc_toolkit/
│   ├── __init__.py       # Package version
│   ├── __main__.py       # python -m entry point
│   ├── cli.py            # Unified CLI: subcommands, batch mode, env vars, exit codes
│   ├── api.py            # Shared Mempool HTTP client: retry, timeout, custom base URL
│   ├── colors.py         # Shared terminal color helpers
│   ├── opreturn.py       # OP_RETURN decoder
│   ├── balance.py        # Address balance
│   ├── fees.py           # Fee estimator
│   ├── block.py          # Block explorer
│   ├── utxo.py           # UTXO inspector
│   ├── tx.py             # Transaction inspector
│   ├── address.py        # Address overview + offline type detection
│   ├── encoding.py       # Offline: bech32/bech32m, Base58Check, script types and addresses
│   ├── rawtx.py          # Offline raw transaction decoder (legacy and SegWit)
│   ├── verify.py         # Merkle-proof and proof-of-work verification
│   ├── inscription.py    # Ordinals inscription envelope detection
│   └── py.typed          # PEP 561 marker: the package ships its types
├── tests/                # One file per module, plus CLI, completion and robustness tests — all API calls mocked
├── fuzz/                 # Atheris fuzzer for the parsers of untrusted data
├── completions/          # Static bash, zsh + fish completions
├── assets/               # Logo, icon, social preview and the README demos
├── .github/
│   ├── workflows/        # CI, release, CodeQL, fuzz, Scorecard, weekly live smoke test
│   └── scripts/          # Release notes, live smoke test, demo recorder, brand assets
├── ci/
│   └── requirements/     # Hash-pinned CI tools
├── docs/
│   ├── commands.md       # Every command, option and example
│   ├── cookbook.md       # --json recipes with jq
│   ├── json-schema.md    # --json output per command + stability policy
│   ├── python-api.md     # Using the toolkit as a typed Python library
│   └── releases.md       # How releases are built and verified
├── SECURITY.md           # Threat model + vulnerability reporting
├── CONTRIBUTING.md       # How changes are made and what they must include
├── CODE_OF_CONDUCT.md    # Contributor Covenant 3.0
├── CHANGELOG.md          # Every release, newest first
├── pyproject.toml
├── LICENSE               # MIT
└── README.md
```

Every subcommand shares one HTTP client (`api.py`) — a new command adds a module, a subcommand, its completions and tests; the HTTP layer stays untouched.

Zero external dependencies — Python standard library only (`urllib`, `json`, `argparse`).

## Running the checks locally

```bash
git clone https://github.com/devdavidejesus/btc-toolkit.git && cd btc-toolkit
pip install -e .                                 # the btc-toolkit command, from this checkout
python -m unittest discover -s tests -t . -v   # tests — nothing to install
pip install ruff mypy                            # only for lint and types
ruff check btc_toolkit/ tests/ fuzz/ .github/scripts/
mypy --strict btc_toolkit/
pip install atheris                              # optional: fuzz the parsers
PYTHONPATH=. python fuzz/fuzz_parsers.py -max_total_time=60
```

All API calls are mocked, so the suite runs offline from the source tree (`pytest` works too). A separate weekly job reads known on-chain facts from mainnet, and an [Atheris](https://github.com/google/atheris) fuzzer exercises every parser of untrusted data on each change.

By contributing, you agree that your contributions are licensed under the
project's [MIT License](https://github.com/devdavidejesus/btc-toolkit/blob/main/LICENSE).
