################################################################################
# Buildroot host bc helper for build machines missing the mandatory host tool
################################################################################

HOST_BC_VERSION = 1.08.2
HOST_BC_SOURCE = bc-$(HOST_BC_VERSION).tar.gz
HOST_BC_SITE = $(BR2_GNU_MIRROR)/bc
HOST_BC_LICENSE = GPL-2.0+, LGPL-2.1+
HOST_BC_LICENSE_FILES = COPYING COPYING.LIB
HOST_BC_DEPENDENCIES = host-flex
HOST_BC_AUTORECONF = YES
HOST_BC_CONF_ENV = MAKEINFO=true

$(eval $(host-autotools-package))
