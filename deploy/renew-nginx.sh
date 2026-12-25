#!/bin/sh
# Certbot deploy hook: activate renewed certificates only after config validation.
set -eu
/usr/sbin/nginx -t
/bin/systemctl reload nginx
