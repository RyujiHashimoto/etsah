# Publishing Etsah

The package is published to PyPI as `etsah`. The release workflow uses PyPI Trusted Publishing, so no API token is stored in the repository.

## One-time setup

1. Create or sign in to the PyPI account that will own the project.
2. Open <https://pypi.org/manage/account/publishing/> and add a pending publisher with these values:

| Field | Value |
|---|---|
| PyPI project name | `etsah` |
| Owner | `RyujiHashimoto` |
| Repository name | `etsah` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

3. In GitHub, create an environment named `pypi` in the repository settings. No secrets are required.

The pending publisher is enough for the first upload. After the first release, PyPI creates the project and the publisher becomes active.

## Release

1. Update `version` in `pyproject.toml` and `__version__` in `etsah_mcp/__init__.py`.
2. Update `CHANGELOG.md` and add `docs/releases/v<version>.md`.
3. Merge the release pull request after CI passes.
4. Create a GitHub Release with a tag such as `v0.7.0`. The `publish` workflow builds the sdist and wheel and uploads them to PyPI.

The workflow can also be started manually from the Actions tab. Manual runs use the version in `pyproject.toml`.

## Verify

```bash
python3 -m venv /tmp/etsah-pypi-test
/tmp/etsah-pypi-test/bin/pip install etsah==0.7.0
/tmp/etsah-pypi-test/bin/etsah --help
```

Check that the PyPI page shows the expected version, README, license, and project links.

## Rollback

PyPI files cannot be replaced. If a release is wrong, yank it on PyPI, publish a fixed patch version, and note the yanked version in `CHANGELOG.md`. Do not reuse a version number.
