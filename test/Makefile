# Makefile for cocotb RTL and Gate-Level simulation (v3-peak, 4 KB IHP SRAM)
SIM ?= icarus
FST ?= -fst
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = \
	tt_um_sajitgazula_protocol_emu.v \
	spi_loader.v \
	protocol_lane.v \
	pin_crossbar.v \
	crc_unit.v \
	fifo.v \
	lct_unit.v \
	reflex_crossbar.v \
	sram_subsystem.v \
	sram_bb.v

PDK ?= ihp-sg13cmos5l
PDK_CELL_PREFIX = $(patsubst ihp-%,%,$(PDK))
PDK_LIBS_REF = $(PDK_ROOT)/$(PDK)/libs.ref
SRAM_VERILOG_DIR ?= $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_sram/verilog

SRAM_SOURCES = \
	$(SRAM_VERILOG_DIR)/RM_IHPSG13_1P_core_behavioral_bm_bist.v \
	$(SRAM_VERILOG_DIR)/RM_IHPSG13_1P_512x16_c2_bm_bist.v \
	$(SRAM_VERILOG_DIR)/RM_IHPSG13_1P_1024x16_c2_bm_bist.v

ifneq ($(GATES),yes)

# RTL simulation with pinned IHP PDK behavioral SRAM models
SIM_BUILD = sim_build/rtl
COMPILE_ARGS += -DFUNCTIONAL
COMPILE_ARGS += -DSIM
VERILOG_SOURCES += $(SRAM_SOURCES)
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))

else

# Gate-level simulation with pinned IHP PDK stdcells + SRAM models
SIM_BUILD = sim_build/gl
COMPILE_ARGS += -DGL_TEST
COMPILE_ARGS += -DFUNCTIONAL
COMPILE_ARGS += -DSIM
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_io/verilog/$(PDK_CELL_PREFIX)_io.v
VERILOG_SOURCES += $(wildcard $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v)
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_stdcell.v
VERILOG_SOURCES += $(SRAM_SOURCES)
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

endif

COMPILE_ARGS += -I$(SRC_DIR)
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb
COCOTB_TEST_MODULES = test

include $(shell cocotb-config --makefiles)/Makefile.sim
