PY ?= python3
TIZEN ?= tizen

.PHONY: all test fixtures icons dev client probe bundle clean

all: test

test: fixtures
	$(PY) server/tests/run_tests.py

fixtures:
	@test -f server/fixtures/sample_720.mp4 || scripts/gen_fixtures.sh

icons:
	scripts/gen_icons.sh

dev: fixtures
	scripts/dev_hub.sh

client:
	scripts/build_client.sh

probe:
	scripts/build_probe.sh

bundle:
	scripts/make_bundle.sh

clean:
	rm -rf .dev dist client/*.wgt probe/*.wgt server/fixtures/*.mp4 server/fixtures/*.webm server/fixtures/sample_hls
