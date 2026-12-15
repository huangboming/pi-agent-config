.PHONY: install setup check update test

HARNESS ?= all
ARGS ?=

install:
	./scripts/setup.sh --harness $(HARNESS) --install-only $(ARGS)

setup:
	./scripts/setup.sh --harness $(HARNESS) $(ARGS)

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
	PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s shared/tests -v
	PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s harnesses/agy/tests -v
