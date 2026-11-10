################################################################################
# OpenZynqSDR WebSDR application, pinned source revision
################################################################################

WEBSDR_VERSION = ba5c15b0b90769ebef9562bc251f3f947fab6b32
WEBSDR_SITE = https://github.com/iliasam/OpenZynqSDRApp.git
WEBSDR_SITE_METHOD = git
WEBSDR_GIT_SUBMODULES = YES
WEBSDR_LICENSE = GPL-2.0+ MIT BSD-2-Clause BSD-3-Clause
WEBSDR_LICENSE_FILES = _LICENSE _COPYRIGHT
WEBSDR_DEPENDENCIES = host-pkgconf fftw-single zlib fdk-aac gpsd \
	libunwind sqlite libcurl libconfig libgpiod libxcrypt
WEBSDR_CONF_OPTS = \
	-DZYNQ=ON \
	-DENABLE_HDFL=OFF \
	-DWEBSDR_CONFIG_DIR=/etc/websdr \
	-DWEBSDR_SAMPLES_DIR=/srv/websdr/samples
WEBSDR_CMAKE_BACKEND = make
WEBSDR_CONF_OPTS += -DWEBSDR_TEST_SOURCE_AVAILABLE=$(if $(BR2_PACKAGE_WEBSDR_TEST_SOURCE),ON,OFF)

define WEBSDR_INSTALL_INIT_SYSV
	$(INSTALL) -D -m 0755 $(WEBSDR_PKGDIR)/S98websdr $(TARGET_DIR)/etc/init.d/S98websdr
	$(INSTALL) -D -m 0755 $(WEBSDR_PKGDIR)/websdr-profile $(TARGET_DIR)/usr/sbin/websdr-profile
	$(INSTALL) -D -m 0755 $(WEBSDR_PKGDIR)/S97leds $(TARGET_DIR)/etc/init.d/S97leds
	$(INSTALL) -d $(TARGET_DIR)/opt/websdr/bin
	$(TARGET_CC) $(TARGET_CFLAGS) -I$(STAGING_DIR)/usr/include \
		$(WEBSDR_PKGDIR)/led-controller.c -L$(STAGING_DIR)/usr/lib \
		$(TARGET_LDFLAGS) -Wl,-rpath,/opt/websdr/lib -lgpiod \
		-o $(TARGET_DIR)/opt/websdr/bin/led-controller
	$(if $(BR2_PACKAGE_WEBSDR_TEST_SOURCE),$(INSTALL) -D -m 0644 /dev/null $(TARGET_DIR)/usr/share/zynqflash/websdr-test-source)
endef

$(eval $(cmake-package))
