#!/bin/sh
set -euC
umask 077
python3 -c 'import secrets; print("DJANGO_SECRET="+secrets.token_urlsafe(64)+"\nPOSTGRES_PASSWORD="+secrets.token_urlsafe(32))' > .env
