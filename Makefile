# Thin wrapper: gate commands live in tools/gates.py so they also run where make is absent.
UV ?= uv
RUN := $(UV) run --locked
CONFIG ?= config/campaign.yaml
GATES := lint typecheck architecture deadcode deps complexity coverage duplication audit \
         secrets workflows dockerfile

.PHONY: check test bench campaign evaluate report paper fake-e2e clean $(GATES)

check:
	$(RUN) python tools/gates.py

$(GATES):
	$(RUN) python tools/gates.py $@

test:
	$(RUN) pytest

bench:
	$(RUN) pytest packages/slopguard/tests/bench --benchmark-enable -m benchmark_gate

campaign:
	$(RUN) slopbench campaign --config $(CONFIG)

evaluate:
	$(RUN) slopbench evaluate --config $(CONFIG)

report:
	$(RUN) slopbench report --config $(CONFIG)

fake-e2e:
	$(RUN) slopbench pipeline --config config/fake.yaml

paper: report
	cd paper && latexmk -pdf main.tex

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage coverage.xml htmlcov
