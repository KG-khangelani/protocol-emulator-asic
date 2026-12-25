PYTHON ?= python3
LEARN_SECTION ?= all
SOURCE_DIR ?= $(CURDIR)/src
CURRENT_ARTIFACTS ?= $(CURDIR)/build/current
ifneq ($(wildcard .venv/bin/python),)
PYTHON := $(CURDIR)/.venv/bin/python
export PATH := $(CURDIR)/.venv/bin:$(PATH)
endif
SOURCE_PROFILE := $(shell $(PYTHON) tools/current_profile.py --sources "$(SOURCE_DIR)")
CHECK_TESTS = test_physical_audit test_physical_candidate test_physical_g2 test_physical_upstream_canary \
	test_m1_contract_model test_uart_rx_oracle test_uart_rx_host_service test_spi_mode0_oracle \
	test_spi_four_mode test_i2c_oracle test_spi_phase1_capacity test_waveform_provenance \
	test_current_profile test_production_sram test_program_tools test_cold_load_inputs \
	test_waveform_replay_oracle
CURRENT_RUN = $(PYTHON) tools/current_run.py --sources "$(SOURCE_DIR)" --artifacts "$(CURRENT_ARTIFACTS)"
.PHONY: help setup doctor check check-base lint test test-rtl-icarus test-gl-harness test-waveform-provenance test-verilator formal synth evidence programs program-test learn-status learn-m0 learn-m0-verify learn-waveform clean
help:
	@echo "setup doctor check lint test test-rtl-icarus test-gl-harness test-waveform-provenance test-verilator formal synth evidence programs program-test learn-status learn-m0 learn-m0-verify learn-waveform clean"
setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements-dev.txt
# Name the modules: a missing one is an import error, but "discover -p" passes with zero tests.
check-base:
	$(PYTHON) tools/check_project.py
	$(PYTHON) tools/learning_status.py --verify
	$(PYTHON) tools/m0_walkthrough.py --verify
	PYTHONPATH="$(CURDIR)/test" $(PYTHON) -m unittest $(CHECK_TESTS)
	PYTHONPATH="$(CURDIR)/experiments/spi_phase" $(PYTHON) -m unittest test_reference test_pin_timing
ifneq ($(filter $(SOURCE_PROFILE),od128-shared od128-sram),)
doctor:
	$(CURRENT_RUN) doctor
check:
	$(CURRENT_RUN) check
lint:
	$(CURRENT_RUN) lint
test:
	$(MAKE) test-rtl-icarus
	$(MAKE) test-gl-harness
	$(MAKE) test-waveform-provenance
test-rtl-icarus:
	$(CURRENT_RUN) rtl-icarus
test-gl-harness:
	$(CURRENT_RUN) smoke
test-waveform-provenance:
	$(CURRENT_RUN) provenance
test-verilator:
	$(CURRENT_RUN) rtl-verilator
formal:
	$(CURRENT_RUN) formal
synth:
	$(CURRENT_RUN) synth
evidence:
	$(CURRENT_RUN) evidence
else
doctor check lint test test-rtl-icarus test-gl-harness test-waveform-provenance test-verilator formal synth evidence:
	@echo "Unsupported source profile; declare and qualify this revision before verification."
	@exit 1
endif
programs:
	$(PYTHON) tools/run_program_examples.py --build-only
program-test:
	$(PYTHON) tools/run_program_examples.py
learn-status:
	$(PYTHON) tools/learning_status.py
learn-m0:
	$(PYTHON) tools/m0_walkthrough.py --section $(LEARN_SECTION)
learn-m0-verify:
	$(PYTHON) tools/m0_walkthrough.py --verify
learn-waveform:
	rm -f build/m0-learning.vcd test/results-learning.xml
	mkdir -p build
	$(MAKE) -C test FST= LEARNING_VCD=yes M0_LEARNING=yes SIM_BUILD=sim_build/icarus-learning COCOTB_RESULTS_FILE=results-learning.xml
	$(PYTHON) tools/check_junit.py test/results-learning.xml
	$(PYTHON) tools/m0_waveform_walkthrough.py build/m0-learning.vcd
clean:
	rm -rf build test/sim_build test/results.xml test/results-verilator.xml test/results-gl-harness.xml test/results-learning.xml test/tb.fst test/tb-gl-harness.fst
