################################################################################
# Safe, read-only original OpenZynqSDR RX_READ/WF_READ ABI kernel module
################################################################################

SDRDMA_SAFE_VERSION = 0.1.0
SDRDMA_SAFE_SITE = $(BR2_EXTERNAL_WEBSDR_PATH)/package/sdrdma-safe/src
SDRDMA_SAFE_SITE_METHOD = local
SDRDMA_SAFE_LICENSE = GPL-2.0
SDRDMA_SAFE_LICENSE_FILES = sdrdma_safe.c
SDRDMA_SAFE_MODULE_SUBDIRS = .

define SDRDMA_SAFE_INSTALL_INIT_SYSV
	$(INSTALL) -D -m 0755 $(SDRDMA_SAFE_PKGDIR)/S96sdrdma-safe $(TARGET_DIR)/etc/init.d/S96sdrdma-safe
endef

$(eval $(kernel-module))
$(eval $(generic-package))
