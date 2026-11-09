#!/bin/sh
# Runs inside Buildroot's fakeroot context so archive ownership is root:root.
set -eu
target="$1"
chown 0:0 "$target/root/.ssh" "$target/root/.ssh/authorized_keys"
chmod 0700 "$target/root/.ssh"
chmod 0600 "$target/root/.ssh/authorized_keys"
