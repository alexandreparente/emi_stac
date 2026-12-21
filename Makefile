# EmiSTAC — Makefile de desenvolvimento
# ─────────────────────────────────────────────────────────────────────────────
#   make test                Testes com o QGIS instalado na máquina
#   make test-docker         Testes na imagem Docker da versão mínima do QGIS
#   make test-docker-min     Igual ao anterior (versão mínima, metadata.txt)
#   make test-docker-latest  Testes na imagem Docker qgis/qgis:latest
#   make test-docker-all     Versão mínima e latest
#   make lint                pre-commit em todos os arquivos (ruff + higiene)
#   make format              ruff check --fix e ruff format
#   make clean               Remove caches
# Argumentos extras do pytest: make test-docker ARGS="-k nome_do_teste"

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
	@echo "▶  Testes em $(QGIS_MIN)..."
	$(DOCKER_RUN) $(QGIS_MIN) bash /src/.docker/run-docker-tests.sh $(ARGS)

test-docker-latest:
	@echo "▶  Testes em $(QGIS_LATEST)..."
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
