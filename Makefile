PY ?= python3
TIZEN ?= tizen

.PHONY: all test check fixtures icons dev client probe bundle clean

all: test

test: fixtures
	$(PY) server/tests/run_tests.py

check: test
	scripts/check_js.sh

fixtures:
	@test -f server/fixtures/sample_720.mp4 -a -f server/fixtures/sample_1080.mp4 \
		-a -f server/fixtures/sample_vp9.webm -a -f server/fixtures/sample_vp9_video.webm \
		-a -f server/fixtures/sample_two_audio.mp4 \
		-a -f server/fixtures/sample_hls/index.m3u8 || scripts/gen_fixtures.sh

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
