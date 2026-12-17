.PHONY: install setup check workbench workbench-check update test

HARNESS ?= all
WORKBENCH ?= auto
ARGS ?=

install:
	./scripts/setup.sh --harness $(HARNESS) --workbench $(WORKBENCH) --install-only $(ARGS)

setup:
	./scripts/setup.sh --harness $(HARNESS) --workbench $(WORKBENCH) $(ARGS)

check:
	./scripts/setup.sh --harness $(HARNESS) --workbench $(WORKBENCH) --check $(ARGS)

workbench:
	./scripts/setup.sh --workbench only $(ARGS)

workbench-check:
	./scripts/setup.sh --workbench only --check $(ARGS)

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
	PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s harnesses/pi/skills/curate-memory/tests -v
