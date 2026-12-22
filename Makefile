# Makefile - Provides shortcuts for repetitive commands.
# 
# Main Commands:
#   make help               - Lists the available commands
#   make version            - Shows the current project version
#
# Utility Commands:
#   make docs               - Starts local docs/ server
#   make tunnel [PORT=8000] - Starts dev tunnel (via built-in VSCode extension)
#   make format             - Runs scripts/format.py
#   make stubs              - Runs scripts/stubs.py and does format
#   make dump               - Runs scripts/dump.py
#   
# Test Examples Commands:
#   make test               - Runs all tests/
#   make test-bot           - Runs examples/bot.py
#   make test-app           - Runs examples/main.py
#   make test-webhook       - Runs examples/webhook.py
#   make test-vercel        - Runs examples/deploy/vercel/ dev version
#   make test-cloudflare    - Runs examples/deploy/cloudflare/ dev version
#
# Release Commands (MAJOR.MINOR.PATCH):
#   make release            - Preview the next versions
#   make release-check      - Check if we can release
#   make release-patch      - Release a x.y.Z version, with y/n confirmation
#   make release-minor      - Release a x.Y.0 version, with y/n confirmation
#   make release-major      - Release a X.0.0 version, with y/n confirmation

# Emojis: ⚡🎉
ZAP := \342\232\241 
TADA := \360\237\216\211 

# Ignore file/folders that have same name as target
.PHONY: $(MAKECMDGOALS)

# Use one shell for all lines in a recipe
.ONESHELL:

# Exit if a command fails
.SHELLFLAGS := -ec

# Use Git Bash's Shell for Windows
ifeq ($(OS), Windows_NT)
SHELL := C:/PROGRA~1/Git/bin/sh.exe
endif

# Lets CTRL + C (SIGINT code 130) not raise an error in a long-lived command
serve = @trap 'exit 0' INT; $(1) || [ $$? -eq 130 ]

# Does a check with an error message (strips the whitespace in error message)
check = $(1) || { echo "$(strip $(2))"; exit 1; }

# Main Commands:
help:
	@$(SHELL) -c "sed -n '3,/^$$/s/^# \{0,1\}//p' Makefile"

version:
	@uv version --short

# Utility Commands:
docs:
	$(call serve, npm run dev --prefix docs)

PORT ?= 8000
TUNNEL ?=
tunnel:
	@echo "Checking dev tunnel login..."
	if ! devtunnel user show 2>&1 | grep -q 'Logged in as'; then
		echo "Prompting a login to dev tunnels with GitHub..."
		devtunnel user login -g
	fi

	trap 'exit 0' INT
	if [ -z "$(TUNNEL)" ]; then
		echo "Starting temporary dev tunnel on port $(PORT)..."
		set -- -p $(PORT) --allow-anonymous

	else
		echo "Checking for dev tunnel $(TUNNEL)..."
		if ! devtunnel show $(TUNNEL) >/dev/null 2>&1; then
			echo "Creating dev tunnel $(TUNNEL)..."
			devtunnel create $(TUNNEL)
		fi

		echo "Checking port $(PORT)..."
		if ! devtunnel port show $(TUNNEL) -p $(PORT) >/dev/null 2>&1; then
			echo "Adding port $(PORT)..."
			devtunnel port create $(TUNNEL) -p $(PORT)
		fi

		trap 'echo "Setting tunnel $(TUNNEL) access to private..."
			devtunnel access reset $(TUNNEL) >/dev/null' EXIT

		echo "Setting tunnel $(TUNNEL) access to public..."
		devtunnel access create $(TUNNEL) -a >/dev/null

		echo "Starting dev tunnel $(TUNNEL) on port $(PORT)..."
		set -- $(TUNNEL)
	fi

	devtunnel host "$$@" | while IFS= read -r line; do
		printf '%s\n' "$$line"

		if [ -z "$$url" ]; then
			url=$$(printf '%s\n' "$$line" |
				grep -o 'https://[^,[:space:]]*devtunnels\.ms[^,[:space:]]*' |
				head -n 1) || true
		fi

		if printf '%s\n' "$$line" | grep -q 'Ready to accept'; then
			printf '\n$(ZAP)Tunnel is ready at: %s\n' "$$url"
		fi
	done
	
format:
	@uv run python scripts/format.py

stubs:
	@python scripts/stubs.py
	@uv run python scripts/format.py

dump:
	@python scripts/dump.py

# Test Example Commands:
LIVE_TESTS_COUNT = $(words $(wildcard tests/live/test_*.py))
test:
	@uv run --group test pytest tests/unit
	@uv run --env-file tests/.env --group test-live pytest -n auto --maxprocesses=$(LIVE_TESTS_COUNT) tests/live

test-bot:
	$(call serve, uv run --env-file examples/.env python examples/bot.py)

test-app:
	$(call serve, uv run --env-file examples/.env python examples/main.py)

test-webhook:
	@uv run --env-file examples/.env python examples/webhook.py

test-vercel:
	$(call serve, vercel dev --cwd examples/deploy/vercel)

test-cloudflare:
	$(call serve, uv run --directory examples/deploy/cloudflare pywrangler dev --log-level info)

release:
	@current=$$(uv version --short); \
	printf '%s\n' \
		"make release-patch = v$$current -> v$$(uv version --bump patch --dry-run --short)" \
		"make release-minor = v$$current -> v$$(uv version --bump minor --dry-run --short)" \
		"make release-major = v$$current -> v$$(uv version --bump major --dry-run --short)"

release-check:
	@$(call check, test "$$(git branch --show-current)" = main, Switch to main first.)
	$(call check, test -z "$$(git status --porcelain)", Commit or stash your changes first.)
	$(call check, uv run python scripts/format.py --check, Format check failed. Run: make format)
	$(call check, gh auth status >/dev/null 2>&1, Not logged in to GitHub. Run: gh auth login)
	$(call check, git fetch, Could not fetch from the remote.)
	$(call check, test -z "$$(git log '@{u}..HEAD')", You have unpushed commits.)
	$(call check, test -z "$$(git log 'HEAD..@{u}')", Pull the latest changes first.)
	$(call check, last=$$(git describe --tags --abbrev=0 --match 'v*' 2>/dev/null), No previous v* tag found.)
	$(call check, test "$$(git rev-list --count "$$last"..HEAD)" -gt 0, No commits since $$last.)
	echo "Release checks passed."

release-patch release-minor release-major: release-check
	@new=$$(uv version --bump $(@:release-%=%) --dry-run --short)
	printf "Release v$$new? [y/n] "; read -r answer
	[ "$$answer" = y ] || { echo 'Cancelled.'; exit 0; }

	set -x
	start=$$(git rev-parse HEAD)
	trap 'git reset -q $$start && git checkout -- pyproject.toml uv.lock' EXIT
	trap 'exit 1' INT

	uv version --bump $(@:release-%=%)
	uv run python scripts/format.py
	$(call check, ! git status --porcelain -- ':!pyproject.toml' ':!uv.lock' | grep ., Unexpected files were changed.)

	git commit -m "Bump version to $$new" pyproject.toml uv.lock
	commit=$$(git rev-parse HEAD)
	git push

	trap 'echo "Pushed, now run: gh release create v$$new --generate-notes --target $$commit"' EXIT
	gh release create "v$$new" --generate-notes --target "$$commit"
	trap - EXIT

	{ set +x; } 2>/dev/null
	printf "\n$(TADA)Released v$$new!\n"
