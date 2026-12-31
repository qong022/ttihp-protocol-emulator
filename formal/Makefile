# Makefile for all 15 SymbiYosys formal proof & cover suites (v4-crown)
SUITES := \
	top_wrapper \
	chip_isolation \
	chip_mmio \
	core_isa \
	core \
	lct_line \
	reflex_ts \
	fifos \
	hostport \
	crc_equiv \
	pwm_deadtime \
	tape_sram \
	pdl_bounds \
	reset_glitch \
	owner_atomic

.PHONY: all clean $(SUITES)

# Run all 15 suites without aborting on the first failure; write per-suite status.
all:
	@rm -f suite_results.tsv
	@fail=0; \
	for s in $(SUITES); do \
		echo "=== SBY SUITE: $$s ==="; \
		if sby -f $$s.sby; then \
			printf '%s\tPASS\n' "$$s" >> suite_results.tsv; \
		else \
			printf '%s\tFAIL\n' "$$s" >> suite_results.tsv; \
			fail=1; \
		fi; \
	done; \
	cat suite_results.tsv; \
	exit $$fail

$(SUITES):
	sby -f $@.sby

clean:
	rm -rf $(SUITES) *_bmc *_prove *_cover suite_results.tsv
