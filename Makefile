.PHONY: run quality test generate down

run:
	./scripts/run_pipeline.sh

quality:
	python3 scripts/run_quality_checks.py

test:
	pytest -q

generate:
	python3 scripts/generate_source_data.py

down:
	docker compose down -v
