#!/bin/sh
set -eu
if [ -f "$1/root/.ssh/authorized_keys" ]; then
    chown -R 0:0 "$1/root/.ssh"
    chmod 0700 "$1/root/.ssh"
    chmod 0600 "$1/root/.ssh/authorized_keys"
fi
