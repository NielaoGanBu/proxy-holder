#!/bin/sh
# runs after any certificate renewal
systemctl reload nginx 2>/dev/null || true
systemctl restart s-ui 2>/dev/null || true
