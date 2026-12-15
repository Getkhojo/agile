# Product licenses (webco) on the company portal

Staff portal → **Product licenses**. Roles: admin and accounts (revoke and cloud suspend: admin only).

## What it does

| Screen | What you do |
|---|---|
| Client accounts | Company name, phone, email (required); GST, MSME/Udyam, company PAN (optional). Same accounts as Billing (ACC-0001…), so receipts and invoices share one ledger. |
| + Generate key | Pick client, product `webco`, kind (client server / master for our cloud), Server ID, valid from/till, seats, channels, modules. Enter the payment: UPI (transaction ID), NEFT/RTGS/IMPS (UTR), cheque (number + bank), cash, online (gateway ref) or none, with amount and date. Optional: post it as a Billing receipt. |
| Licenses | Every key ever made: download again, renew (next key starts the day after the old one ends), revoke. Keys ending in 7 days are marked. |
| Cloud usage | Minutes per customer read live from our webco cloud server; suspend/activate a customer that has not paid. |

No plan or price is fixed anywhere; the amount is whatever the client paid for that key. The product
appears in Inventory as `webco — WebRTC dialer` with product code `webco` (item SW-xxxx, created on start).

## One-time server setup (portal server)

```bash
# 1. dependency
cd /opt/agile/backend && ./venv/bin/pip install -r requirements.txt      # adds cryptography

# 2. the signing private key - outside the repo, readable only by the app user
sudo mkdir -p /etc/agile && sudo cp webco_license_private.pem /etc/agile/
sudo chown <app-user>:<app-user> /etc/agile/webco_license_private.pem && sudo chmod 600 /etc/agile/webco_license_private.pem

# 3. environment of the portal service (systemd unit or backend/.env)
WEBCO_LICENSE_PRIVATE_KEY_FILE=/etc/agile/webco_license_private.pem
# optional, for Cloud usage / suspend:
WEBCO_API_BASE=https://cloud.agiletechexpert.com/api/platform
WEBCO_API_TOKEN=<same as WEBCO_PLATFORM_TOKEN on the webco cloud server>

# 4. rebuild the static site and restart
python3 tools/build.py && sudo systemctl restart <portal-service>
```

Check: Product licenses opens without the yellow "Key signing is off" note.

## Security notes

- This repository is **public**. Never commit the private key, `.env`, or a downloaded key file.
  `.gitignore` already ignores `.env`; keep the key in `/etc/agile/`, not in the repo folder.
- Keys are stored in the portal database so they can be downloaded again; the database is not public,
  but back it up encrypted.
- A key only works on its Server ID and only until its end date, so a leaked client key is useless
  elsewhere. Revoke on the portal is a record; to stop a client server before the end date, the client
  must be locked out another way (contract), because keys work offline.
- Viewing/downloading a key and every issue/revoke is written to the Activity log.

## Post-quantum keys (webco v0.36 and newer)

webco v0.36 reads `WEBCO2` keys: the same payload signed with the Ed25519 key **and** an ML-DSA-65 (post-quantum)
key; both signatures must be valid. Make the ML-DSA key once on the web server:

```
sudo bash /var/www/agiletechexpert/deploy/webco-pq-key.sh
```

It writes `webco_license_mldsa.pem` next to the Ed25519 key (same owner, chmod 600; override the place with
`WEBCO_LICENSE_MLDSA_KEY_FILE`) and prints the **public** key, which goes into webco's
`backend/webco/license_mldsa_pubkey.txt`. From then on "Generate key" makes WEBCO2 keys (the box "Post-quantum key"
is ticked; untick it only for a server still on webco older than 0.36). Recovery keys are post-quantum when that
server's licence already is. Older WEBCO1 keys keep working on webco.
