.PHONY: judge-demo test lean web

judge-demo:
	python sw/judge_demo.py

test:
	python -m pytest -v

lean:
	cd lean && lake build

web:
	python sw/package_web.py
	python web/lab/check.py
