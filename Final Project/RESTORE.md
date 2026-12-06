# Restoring the Porchlight Pi

Use this if the microSD card fails. It takes about 30–45 minutes with a new card (32 GB or more), the latest rebuild kit and the Pi's API keys.

## What the rebuild kit holds

`bash backup_pi.sh` (run on the laptop) saves `~/porchlight` from the Pi to `Labs/Final Project/backups/porchlight-kit-<date>.tar.gz`:
- the code, tests and house rules;
- the models (voice, speech, YOLO, hand tracking);
- the sync cues, recordings and visit log;
- the exact package list (`requirements-pi.lock`);
- `system-notes.txt` (OS, screen service, Wi-Fi power save, I2C and audio devices).

It leaves out the virtual environment and `secrets.env`. **The API keys are not backed up**, so keep them where you keep passwords.

## Steps

1. **Flash the card** with Raspberry Pi Imager: Raspberry Pi OS (64-bit, trixie). In the Imager settings, set hostname `pablo98pi`, user `pi`, your Wi-Fi, and SSH with the laptop's public key.
2. **Copy the kit to the Pi** (from the laptop):
   ```
   scp "porchlight-kit-<date>.tar.gz" pi@pablo98pi.local:~
   ssh pi@pablo98pi.local "tar xzf porchlight-kit-<date>.tar.gz"
   ```
3. **Rebuild the software** (on the Pi). The models are already in the kit, so the script skips downloading them:
   ```
   bash ~/porchlight/setup_pi.sh venv
   bash ~/porchlight/setup_pi.sh system      # asks for the sudo password: SPI, I2C, Mosquitto, screen service
   ```
4. **Turn off Wi-Fi power save.** Without this, the Pi dropped off the network.
   ```
   sudo nmcli connection modify "$(nmcli -t -f NAME,TYPE connection show --active | grep 802-11-wireless | cut -d: -f1)" 802-11-wireless.powersave 2
   ```
5. **Re-enter the API keys:** `nano ~/porchlight/secrets.env`, then add `ANTHROPIC_API_KEY=...` and `ELEVENLABS_API_KEY=...`, then `chmod 600 ~/porchlight/secrets.env`.
6. **Reboot:** `sudo reboot`.

## Check that it works

- **Tests:** `cd ~/porchlight && .venv/bin/python -m unittest discover tests`. All should pass.
- **Screen:** shows "Porchlight" with the IP address and temperature.
- **Devices:** `/usr/sbin/i2cdetect -y 1` shows 0x36 (encoder light), 0x60 (package sensor) and 0x6f (button). Compare with `system-notes.txt`.
- **Voice:** `.venv/bin/python -m porchlight.voice --say "Porchlight is back"` (this plays out loud).
- **Cloud:** `.venv/bin/python -m porchlight.cloud --try "I have a package for 4B"`.
- **Full doorbell:** `.venv/bin/python -m porchlight.main --viewer`.
