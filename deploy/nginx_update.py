#!/usr/bin/env python3
"""Keep the live nginx site config in step with what the backend needs. Run by deploy.sh as root; safe to run again.

1. Careers / HR uploads: a `location ~ ^/api/(careers|hr)/` block that accepts request bodies up to 100 MB
   (nginx's default is 1 MB). Everything else under /api/ keeps the default limit.
2. Permissions-Policy: camera=(self), so the careers form can record the 1-minute video in the browser.

The file is backed up first; if `nginx -t` fails afterwards the backup is put back and nothing changes.
"""
import glob
import shutil
import subprocess
import sys
import time

MARK = "# agile-hr-uploads"
BLOCK = """    %s: careers CV + video, HR documents (bigger request bodies)
    location ~ ^/api/(careers|hr)/ {
        client_max_body_size 100m;
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }

""" % MARK


def find_conf():
    for path in sorted(glob.glob("/etc/nginx/sites-available/*")) + sorted(glob.glob("/etc/nginx/conf.d/*.conf")):
        try:
            text = open(path).read()
        except OSError:
            continue
        if "/var/www/agiletechexpert/public" in text and "location /api/" in text:
            return path, text
    return None, None


def main():
    path, text = find_conf()
    if not path:
        print("nginx: site config not found, nothing changed")
        return 0
    new = text
    if MARK not in new:
        # before every `location /api/ {` (the HTTPS server block; certbot may have split blocks)
        new = new.replace("    location /api/ {", BLOCK + "    location /api/ {")
    new = new.replace('camera=()', 'camera=(self)')
    if new == text:
        print("nginx: already up to date")
        return 0
    backup = "%s.bak-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, backup)
    with open(path, "w") as f:
        f.write(new)
    if subprocess.run(["nginx", "-t"], capture_output=True).returncode != 0:
        shutil.copy2(backup, path)
        print("nginx: new config failed the test, old one restored (%s)" % backup)
        return 1
    print("nginx: updated %s (backup %s)" % (path, backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
