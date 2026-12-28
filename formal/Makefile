# Makefile for all 10 SymbiYosys formal proof & cover suites (v3-peak)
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
	crc_equiv

.PHONY: all clean $(SUITES)

all: $(SUITES)

$(SUITES):
	sby -f $@.sby

clean:
	rm -rf $(SUITES) *_bmc *_prove *_cover
