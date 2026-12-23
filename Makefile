# EmiSTAC — development Makefile
# ─────────────────────────────────────────────────────────────────────────────
#   make test                Tests with the QGIS installed on this machine
#   make test-docker         Tests in the Docker image of the minimum QGIS version
#   make test-docker-min     Same as above (minimum version, metadata.txt)
#   make test-docker-latest  Tests in the qgis/qgis:latest Docker image
#   make test-docker-all     Minimum version and latest
#   make lint                pre-commit on all files (ruff + hygiene)
#   make format              ruff check --fix and ruff format
#   make clean               Remove caches
# Extra pytest arguments: make test-docker ARGS="-k test_name"

PLUGIN_NAME := emi_stac
QGIS_MIN    := qgis/qgis:3.44
QGIS_LATEST := qgis/qgis:latest
ARGS        ?=

DOCKER_RUN = docker run --rm \
	-v "$(CURDIR):/src" \
	--user $(shell id -u):$(shell id -g) \
	-e HOME=/tmp

.PHONY: test test-docker test-docker-min test-docker-latest test-docker-all lint format clean

test:
	SRC_DIR="$(CURDIR)" bash .docker/run-docker-tests.sh $(ARGS)

test-docker: test-docker-min

test-docker-min:
	@echo "▶  Tests on $(QGIS_MIN)..."
	$(DOCKER_RUN) $(QGIS_MIN) bash /src/.docker/run-docker-tests.sh $(ARGS)

test-docker-latest:
	@echo "▶  Tests on $(QGIS_LATEST)..."
	$(DOCKER_RUN) $(QGIS_LATEST) bash /src/.docker/run-docker-tests.sh $(ARGS)

test-docker-all: test-docker-min test-docker-latest

lint:
	pre-commit run --all-files

format:
	ruff check --fix .
	ruff format .

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .ruff_cache .coverage coverage.xml
