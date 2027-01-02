# Release process & verification

btc-toolkit ships to PyPI from a git tag, built and published by GitHub Actions.
This is the exact process — written down so anyone can check that what's on
PyPI is what's in the repository.

## Versioning

- Semantic versioning: `MAJOR.MINOR.PATCH`. Changes are listed in
  [`CHANGELOG.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/CHANGELOG.md).
- The version lives in two places that must match: `pyproject.toml` and
  `btc_toolkit/__init__.py` (`--version` prints the latter). CI checks that the
  built wheel reports the version declared in `pyproject.toml`.
- A release is an annotated git tag `vX.Y.Z` on `main`, signed with the
  maintainer's SSH key (from 1.5.0 on). Tags are never moved.
- JSON output changes follow the stability policy in
  [`json-schema.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/docs/json-schema.md):
  breaking changes require a major version.

## How a release is made

1. Changes land on `main` through a pull request. `main` is protected: the test
   matrix must be green and admins cannot bypass it. CI runs the suite on
   Python 3.11–3.15 (plus macOS and Windows), installs and tests the **built
   wheel**, checks that the wheel rebuilds byte for byte from a fresh clone,
   runs the suite from the unpacked **sdist** (as distributions build it),
   verifies the wheel declares zero dependencies, lints and type-checks,
   measures coverage, and runs CodeQL and the fuzzer.
2. The maintainer pushes a tag `vX.Y.Z` on the merge commit, signed with their
   SSH key (`git tag -s`).
3. The [`release`](https://github.com/devdavidejesus/btc-toolkit/blob/main/.github/workflows/release.yml)
   workflow checks that the tag points to a commit on `main`, is signed with
   the maintainer's SSH key (the one under "Tag" below) and matches the package
   version. It builds the sdist and wheel from a clean checkout, with the build
   tool and the build backend (setuptools) pinned by hash and the wheel's file
   timestamps set to the tagged commit's time, so the wheel can be rebuilt byte
   for byte (see "Rebuild" below), and smoke-tests the wheel. Runs for the same
   tag never overlap. If a later job fails, use "Re-run failed jobs", and soon:
   it finishes the release with the same files (PyPI accepts a file it already
   has when the bytes are identical, but takes a missing file only in a
   release's first 14 days; GitHub allows re-runs for 30 days). A re-run uses
   the tagged commit's workflow and files, so a failure that repeats on every
   re-run, and is not an outage or a setting on PyPI or GitHub, needs a new
   version. Never use "Re-run all jobs" on a run that published to PyPI and
   then failed: its build job would stop, and the run could no longer be
   finished. A new run for a version already on PyPI publishes nothing: it
   succeeds if the GitHub Release exists too and, if not, stops and says to
   re-run the failed jobs of the run that published it. A run also stops,
   before building, when PyPI or GitHub answers anything but "found" or "not
   found". The checks run in the tagged commit's own workflow: they stop an
   unsigned or mistaken tag, not someone with push access, who could tag a
   commit whose workflow skips them.
4. The same workflow publishes to PyPI through **Trusted Publishing**: PyPI
   accepts the upload because GitHub proves, with a short-lived OIDC token,
   which repository and workflow produced it. There is no API token to leak.
5. Publishing generates **PEP 740 attestations**: a Sigstore signature binding
   each file on PyPI to this repository, workflow and commit. PyPI shows them on
   the release page ("Verified details").
6. The same workflow signs the files with Sigstore (keyless, with the workflow's
   own identity, in a virtual environment of its own) and creates the GitHub
   Release, with the notes taken from `CHANGELOG.md` and the signed files
   attached. A tag without a CHANGELOG entry, or with an empty one, fails before
   anything is published.
7. The maintainer then updates the Homebrew formula in
   [`devdavidejesus/homebrew-tap`](https://github.com/devdavidejesus/homebrew-tap)
   through a pull request: the new sdist's PyPI URL and SHA-256 (the formula
   installs the completion files from that sdist). On that pull request the
   tap's CI builds, installs and tests the formula on macOS and Linux.

A weekly workflow also reads known on-chain facts from mainnet
([`live-smoke.yml`](https://github.com/devdavidejesus/btc-toolkit/blob/main/.github/workflows/live-smoke.yml)),
catching upstream API changes that the mocked test suite cannot see.

## Supported Python versions

btc-toolkit supports every CPython version that is still maintained upstream
(see [devguide.python.org/versions](https://devguide.python.org/versions/)). When a
version reaches end of life, it is dropped in the **next minor release**, and the
change is listed in `CHANGELOG.md`. Existing releases keep working on it; `pip`
simply stops offering newer ones to that interpreter. Python 3.10 reached end of
life on 2026-10-01 and was dropped in 1.7.0.

## How to verify a package yourself

**Immutable release** — from 1.8.3 on, GitHub Releases are immutable: once
published, the tag cannot be moved and the files cannot be replaced or added
to, and GitHub signs an attestation listing every file. Check the release, or a
file you downloaded from it:

```bash
gh release verify vX.Y.Z -R devdavidejesus/btc-toolkit
gh release verify-asset vX.Y.Z btc_toolkit-X.Y.Z-py3-none-any.whl -R devdavidejesus/btc-toolkit
```

**GitHub Release files** — every file attached to a release (from 1.6.1 on) has a
Sigstore bundle next to it (`<file>.sigstore.json`):

```bash
pip install sigstore
python -m sigstore verify github btc_toolkit-X.Y.Z-py3-none-any.whl \
  --cert-identity https://github.com/devdavidejesus/btc-toolkit/.github/workflows/release.yml@refs/tags/vX.Y.Z
```

**Provenance** — confirm a file on PyPI was built by this repository's workflow
(releases from 1.5.0 on):

```bash
pip install pypi-attestations
pypi-attestations verify pypi --repository https://github.com/devdavidejesus/btc-toolkit \
  pypi:btc_toolkit-X.Y.Z-py3-none-any.whl
```

**Tag** — confirm the release tag was signed by the maintainer (releases from
1.5.0 on). The key is the one below, also published as a signing key on the
maintainer's GitHub account
([`api.github.com/users/devdavidejesus/ssh_signing_keys`](https://api.github.com/users/devdavidejesus/ssh_signing_keys)):

```bash
git clone https://github.com/devdavidejesus/btc-toolkit /tmp/verify/src
echo 'devdavidejesus namespaces="git" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPGFOjKqQObWB/EYg5nz7JjfMM0y+6CIiPZbni9NuJ3g' > /tmp/verify/allowed_signers
git -C /tmp/verify/src -c gpg.ssh.allowedSignersFile=/tmp/verify/allowed_signers tag -v vX.Y.Z
```

Expected: `Good "git" signature for devdavidejesus with ED25519 key
SHA256:BaJPOtXHqWfL3+yyjc1qObpqvqkvTvh+03r4+DeRjeQ`.

**Source** — confirm the published sdist matches the tagged code:

```bash
pip download btc-toolkit==X.Y.Z --no-deps --no-binary :all: -d /tmp/verify
tar xzf /tmp/verify/btc_toolkit-X.Y.Z.tar.gz -C /tmp/verify
[ -d /tmp/verify/src ] || git clone https://github.com/devdavidejesus/btc-toolkit /tmp/verify/src
git -C /tmp/verify/src checkout -q vX.Y.Z
diff -r /tmp/verify/btc_toolkit-X.Y.Z/btc_toolkit /tmp/verify/src/btc_toolkit && echo "source matches tag"
```

That compares the package. To compare the whole sdist (its build files and metadata too), rebuild it from the tag
with the pinned tools (releases from 1.7.1 on), after the first six lines of "Rebuild" below (from `umask` to `pip install`):

```bash
/tmp/verify/env/bin/python -m build --sdist --no-isolation
mkdir /tmp/verify/rebuilt && tar xzf dist/btc_toolkit-X.Y.Z.tar.gz -C /tmp/verify/rebuilt
diff -r /tmp/verify/rebuilt/btc_toolkit-X.Y.Z /tmp/verify/btc_toolkit-X.Y.Z && echo "sdist matches tag"
```

**Rebuild** — from 1.8.4 on, the wheel on PyPI can be rebuilt from the tag,
byte for byte, with the same pinned build tools and a CPython 3.11 or newer
that uses the reference zlib (the release uses `actions/setup-python` on
Ubuntu 24.04; a rebuild on macOS with a Python that uses the system zlib, 1.2.12, gave the
same bytes too):

```bash
umask 022  # the file permissions recorded in the wheel follow the umask
git clone https://github.com/devdavidejesus/btc-toolkit /tmp/verify/rebuild
cd /tmp/verify/rebuild && git checkout -q vX.Y.Z
python3 -m venv /tmp/verify/env
# up to 1.9.1 the file is .github/requirements/build.txt
/tmp/verify/env/bin/pip install --require-hashes -r ci/requirements/build.txt
SOURCE_DATE_EPOCH="$(git log -1 --format=%ct)" /tmp/verify/env/bin/python -m build --wheel --no-isolation
/tmp/verify/env/bin/pip download btc-toolkit==X.Y.Z --no-deps --only-binary :all: -d /tmp/verify/pypi
shasum -a 256 dist/btc_toolkit-X.Y.Z-py3-none-any.whl /tmp/verify/pypi/btc_toolkit-X.Y.Z-py3-none-any.whl
```

The two digests must be equal. Pythons that use zlib-ng instead (Fedora 40 and
later, for example) compress differently: the files inside are the same, but
the wheel's digest is not. `python3 -c "import zlib; print(zlib.ZLIB_RUNTIME_VERSION)"`
prints a version ending in `zlib-ng` on those. Compare the files instead:

```bash
mkdir /tmp/verify/a /tmp/verify/b
unzip -q dist/btc_toolkit-X.Y.Z-py3-none-any.whl -d /tmp/verify/a
unzip -q /tmp/verify/pypi/btc_toolkit-X.Y.Z-py3-none-any.whl -d /tmp/verify/b
diff -r /tmp/verify/a /tmp/verify/b && echo "same files"
```

**Dependencies** — there is nothing to resolve: the wheel's metadata declares no `Requires-Dist` (CI checks this on
every pull request):

```bash
pip download btc-toolkit==X.Y.Z --no-deps --only-binary :all: -d /tmp/verify/wheel
python3 -c "import glob, zipfile; z = zipfile.ZipFile(glob.glob('/tmp/verify/wheel/*.whl')[0]); \
m = next(n for n in z.namelist() if n.endswith('/METADATA')); \
print('declares dependencies' if 'Requires-Dist' in z.read(m).decode() else 'no dependencies declared')"
```

PyPI also publishes SHA256 digests for every file on the release page; `pip`
verifies them on install. The Homebrew formula pins the same sdist by its
SHA-256, and `brew` refuses to install a file that does not match.

## What is not (yet) provided

- Byte identity of the sdist: the archive records the time it was built. The
  attestation proves where it was built; the sdist ↔ tag diff above proves what
  it contains. Wheels up to 1.8.3 were built without fixed timestamps, so they
  cannot be rebuilt byte for byte either.
- Releases up to 1.4.0 were uploaded manually and carry no attestations, and
  their tags are not signed.
