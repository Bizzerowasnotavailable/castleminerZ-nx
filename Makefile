#---------------------------------------------------------------------------------
.SUFFIXES:
#---------------------------------------------------------------------------------

ifeq ($(strip $(DEVKITPRO)),)
$(error "Please set DEVKITPRO. Example: export DEVKITPRO=/opt/devkitpro")
endif

TOPDIR ?= $(CURDIR)
include $(DEVKITPRO)/libnx/switch_rules

TARGET       := castleminerz-nx
BUILD        := build
SOURCES      := source
INCLUDES     := include
DATA         :=

APP_TITLE    := CastleMiner Z NX
APP_AUTHOR   := castleminerZ-nx contributors
APP_VERSION  := 0.1.0

ARCH         := -march=armv8-a+crc+crypto -mtune=cortex-a57 -mtp=soft -fPIE
CFLAGS       := -g -Wall -Wextra -O2 -ffunction-sections $(ARCH) $(DEFINES)
CFLAGS       += $(INCLUDE) -D__SWITCH__
CXXFLAGS     := $(CFLAGS) -std=gnu++17 -fno-rtti -fno-exceptions
ASFLAGS      := -g $(ARCH)
LDFLAGS      := -specs=$(DEVKITPRO)/libnx/switch.specs -g $(ARCH) -Wl,-Map,$(notdir $*.map)
LIBS         := -lnx
LIBDIRS      := $(PORTLIBS) $(LIBNX)

# The Rust core (rust/cmz-core) replaces the C++ STFS and game-image
# implementation when its Switch archive exists. Build it with
# scripts/build-rust-core.sh; without the archive the C++ core is used
# unchanged. CMZ_RUST_CORE=0 or 1 forces the choice.
CMZ_RUST_ARCHIVE := $(CURDIR)/rust/target/aarch64-nintendo-switch-freestanding/release/libcmz_core_ffi.a
ifeq ($(strip $(CMZ_RUST_CORE)),)
  ifeq ($(wildcard $(CMZ_RUST_ARCHIVE)),)
    CMZ_RUST_CORE := 0
  else
    CMZ_RUST_CORE := 1
  endif
endif
ifeq ($(CMZ_RUST_CORE),1)
  CXXFLAGS += -DCMZ_RUST_CORE
  LIBS     += $(CMZ_RUST_ARCHIVE)
endif

ifneq ($(BUILD),$(notdir $(CURDIR)))

export OUTPUT := $(CURDIR)/$(TARGET)
export TOPDIR := $(CURDIR)
export VPATH  := $(foreach dir,$(SOURCES),$(CURDIR)/$(dir))
export DEPSDIR := $(CURDIR)/$(BUILD)

CFILES       := $(foreach dir,$(SOURCES),$(notdir $(wildcard $(dir)/*.c)))
CPPFILES     := $(foreach dir,$(SOURCES),$(notdir $(wildcard $(dir)/*.cpp)))
SFILES       := $(foreach dir,$(SOURCES),$(notdir $(wildcard $(dir)/*.s)))

export LD := $(CXX)
export OFILES := $(CPPFILES:.cpp=.o) $(CFILES:.c=.o) $(SFILES:.s=.o)
export INCLUDE := $(foreach dir,$(INCLUDES),-I$(CURDIR)/$(dir)) \
                  $(foreach dir,$(LIBDIRS),-I$(dir)/include) \
                  -I$(CURDIR)/$(BUILD)
export LIBPATHS := $(foreach dir,$(LIBDIRS),-L$(dir)/lib)
export NROFLAGS += --nacp=$(CURDIR)/$(TARGET).nacp

.PHONY: all clean $(BUILD)
all: $(BUILD)

$(BUILD):
	@[ -d $@ ] || mkdir -p $@
	@$(MAKE) --no-print-directory -C $(BUILD) -f $(CURDIR)/Makefile

clean:
	@echo clean ...
	@rm -fr $(BUILD) $(TARGET).nro $(TARGET).nacp $(TARGET).elf

else

DEPENDS := $(OFILES:.o=.d)

.PHONY: all
all: $(OUTPUT).nro

$(OUTPUT).nro: $(OUTPUT).elf $(OUTPUT).nacp
$(OUTPUT).elf: $(OFILES)

-include $(DEPENDS)

endif
