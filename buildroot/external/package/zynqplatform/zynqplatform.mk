################################################################################
# ZynqFlash platform service; source is kept in the project repository.
################################################################################

ZYNQPLATFORM_VERSION = 0.1.0
ZYNQPLATFORM_SITE = $(BR2_EXTERNAL_WEBSDR_PATH)/../../hardware-services
ZYNQPLATFORM_SITE_METHOD = local
ZYNQPLATFORM_DEPENDENCIES = python3 python-periphery


define ZYNQPLATFORM_INSTALL_TARGET_CMDS
	$(INSTALL) -d $(TARGET_DIR)/usr/lib/python$(PYTHON3_VERSION_MAJOR)/site-packages/zynqplatform
	$(INSTALL) -m 0644 $(@D)/zynqplatform/__init__.py $(@D)/zynqplatform/backends.py \
		$(@D)/zynqplatform/devices.py $(@D)/zynqplatform/status.py \
		$(@D)/zynqplatform/daemon.py $(TARGET_DIR)/usr/lib/python$(PYTHON3_VERSION_MAJOR)/site-packages/zynqplatform/
	$(INSTALL) -D -m 0755 $(@D)/zynqplatform/daemon-client.py $(TARGET_DIR)/usr/sbin/zynqplatform-status
	$(INSTALL) -D -m 0755 $(ZYNQPLATFORM_PKGDIR)/S99zynqplatform $(TARGET_DIR)/etc/init.d/S99zynqplatform
endef

$(eval $(generic-package))
