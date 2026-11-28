# Software signing trust anchor

Commit only `software-public.pem`, generated on the trusted release computer with `bash tools/provision_software_signing.sh`. No private key belongs in this repository or on the Pi. The installer pins this reviewed key to ~/.config/neonocean/software-public.pem only when no key already exists. It never rotates an existing trust anchor. No public key is committed yet; until provisioned, the OTA capability stays disabled.
