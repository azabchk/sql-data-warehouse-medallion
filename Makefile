.PHONY: run quality test generate down contracts holdout benchmark report chart lint

run:
	./scripts/run_pipeline.sh

quality:
	python3 scripts/run_quality_checks.py

test:
	pytest -q

generate:
	python3 scripts/generate_source_data.py

contracts:
	python3 scripts/validate_contracts.py

holdout:
	python3 scripts/holdout_evaluation.py

benchmark:
	python3 scripts/benchmark_scale.py

report:
	python3 scripts/observability_report.py

chart:
	python3 scripts/generate_chart.py

lint:
	ruff check scripts tests airflow
	sqlfluff lint sql/

down:
	docker compose down -v
