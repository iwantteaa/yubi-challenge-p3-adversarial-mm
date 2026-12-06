PY ?= python3
export PYTHONPATH := src

.PHONY: run test bench full dev tournament serve clean

run: test bench          ## tests + held-out benchmark (~45 s)

test:
	$(PY) -m pytest -q tests

bench:
	$(PY) -m mm.cli bench --profile sample --out results

full:                    ## 40 seeds x 5000 steps (~10 min)
	$(PY) -m mm.cli bench --profile full --out results_full

dev:                     ## the 5 tuning seeds
	$(PY) -m mm.cli bench --profile dev --out results_dev

tournament:
	$(PY) -m mm.cli tournament --live

serve:                   ## web front end at http://localhost:8000
	$(PY) -m mm.cli serve

clean:
	rm -rf results_full results_dev .pytest_cache
