.PHONY: dev build test lint release clean help run standalone validate

# Default target
help:
	@echo "aeo-crucible - Multi-model AI orchestration"
	@echo ""
	@echo "Usage: make <target>"
	@echo ""
	@echo "Targets:"
	@echo "  dev      Set up development environment (uv sync + pre-commit)"
	@echo "  build    Build wheel and sdist"
	@echo "  test     Run tests with coverage"
	@echo "  lint     Run ruff + mypy"
	@echo "  release  Version bump, tag, publish (requires VERSION=x.y.z)"
	@echo "  clean    Remove build artifacts"
	@echo "  run      Run aeo-crucible help"
	@echo "  standalone  Build PyInstaller binary and copy to /opt/bin"
	@echo "  validate  Run formatter, linter, typecheck, and tests"
	@echo ""

dev:
	uv run python scripts/make_dev.py

build:
	uv run python scripts/make_build.py

test:
	uv run python scripts/make_test.py

lint:
	uv run python scripts/make_lint.py

release:
	uv run python scripts/make_release.py $(VERSION)

clean:
	uv run python scripts/make_clean.py

run:
	uv run aeo-crucible --help

standalone:
	uv run pyinstaller aeo-crucible.spec
	install -d /opt/bin
	install -m 0755 dist/aeo-crucible /opt/bin/aeo-crucible

validate: lint test
