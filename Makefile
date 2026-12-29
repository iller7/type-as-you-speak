.PHONY: setup check lint test build audit package-deb package-rpm docs clean

# The dev venv may already carry the locked cu12 runtime family (installed by
# `tays setup --fix-gpu` or an explicit --extra cuda sync). uv's precise sync
# prunes packages outside the requested extras, so the re-sync must ask for
# the cuda extra to preserve it (#855). Detection is stdlib-only and runs
# outside uv — a `uv run` invocation would trigger the strip before the flags
# apply. No complete family (absent or partial) -> no flag: the light default
# (#648) and the consent-gated fixer (#559) are untouched.
CUDA_EXTRA = $(shell python3 scripts/check-cuda-presence.py)

# The same strip hits the engine chain: the venv may already carry it
# (the GUI's Install system tools button, or an explicit extra sync). uv's
# precise sync prunes it too, so the re-sync asks for the engine extra the
# venv holds (#859, extending #855's preservation). Detection reads the
# chain facts from pyproject.toml — stdlib-only, outside uv, like the
# runtime check above. No complete chain (absent or partial) -> no flag:
# the light default (#648) holds and the product's install path re-runs.
ENGINE_EXTRA = $(shell python3 scripts/check-engine-presence.py)

setup:
	uv sync --locked --extra gui $(CUDA_EXTRA) $(ENGINE_EXTRA)
	@echo 'Next: uv run --locked tays setup — diagnoses the system tools and offers the consent-gated GPU runtime fix (asks before installing anything).'

check: lint test
	uv run --locked python scripts/check-release.py
	uv run --locked python scripts/check-third-party-notices.py --lock uv.lock
	uv lock --check

lint:
	uv run --locked ruff check src scripts tests
	uv run --locked ruff format --check scripts/*.py src tests
	uv run --locked mypy
	actionlint
	shellcheck install.sh scripts/*.sh packaging/*.sh packaging/deb/*.sh
	uv run --locked zizmor --offline .github/workflows

test:
	uv run --locked pytest --cov=type_as_you_speak --cov-report=json

build:
	uv run --locked python -m build --no-isolation
	uv run --locked twine check dist/*.whl dist/*.tar.gz

docs:
	@command -v bundle >/dev/null 2>&1 || { echo 'error: bundle not found — docs builds need Ruby and Bundler; run `uv run --locked tays setup` from the checkout to check and install them, or see docs/contributor-setup.md#build-and-preview-the-documentation' >&2; exit 1; }
	python3 scripts/prepare-docs.py
	cd docs && bundle install && bundle exec jekyll build --strict_front_matter
	python3 scripts/check-site.py docs/_site
	python3 scripts/check-translations.py

docs-serve:
	@command -v bundle >/dev/null 2>&1 || { echo 'error: bundle not found — docs builds need Ruby and Bundler; run `uv run --locked tays setup` from the checkout to check and install them, or see docs/contributor-setup.md#build-and-preview-the-documentation' >&2; exit 1; }
	python3 scripts/prepare-docs.py
	cd docs && bundle install && bundle exec jekyll serve --incremental

audit:
	uv run --locked bash scripts/security-audit.sh

package-deb:
	docker build --platform linux/amd64 -f packaging/containers/debian.Dockerfile --output type=local,dest=dist/packages/ubuntu24.04 .

package-rpm:
	docker build --platform linux/amd64 -f packaging/containers/fedora.Dockerfile --output type=local,dest=dist/packages/fedora .

clean:
	rm -rf build dist .pytest_cache .ruff_cache
