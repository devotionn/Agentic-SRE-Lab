.PHONY: demo test evaluate
demo:
	python -m lab.experiment --out .run/inc-0001
test:
	python -m pytest -q
evaluate:
	python -m lab.experiment --live --out .run/live
