.PHONY: demo test evaluate standard evaluate-standard
demo:
	python -m lab.experiment --out .run/inc-0001
test:
	python -m pytest -q
evaluate:
	python -m lab.experiment --live --out .run/live
standard:
	python -m standard.experiment --rounds 3 --out .run/standard

evaluate-standard:
	python -m standard.experiment --rounds 1 --live --out .run/live-standard
