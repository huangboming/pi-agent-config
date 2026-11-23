.PHONY: install setup plan check update test

HARNESS ?= all
ARGS ?=

install:
	./scripts/setup.sh --harness $(HARNESS) --install-only $(ARGS)

setup:
	./scripts/setup.sh --harness $(HARNESS) $(ARGS)

plan:
	./scripts/setup.sh --harness $(HARNESS) --dry-run $(ARGS)

check:
	./scripts/setup.sh --harness $(HARNESS) --check $(ARGS)

update:
	@case "$(HARNESS)" in \
		pi) pi update --all ;; \
		agy) agy update ;; \
		all) pi update --all && agy update ;; \
		*) printf 'Unknown harness: %s\n' '$(HARNESS)' >&2; exit 2 ;; \
	esac

test:
	PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
