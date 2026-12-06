# Life Time DUMBO pickleball bot

Books Life Time DUMBO pickleball sessions the second they open (7 days 22 hours ahead).
Everything below can be done **from an iPhone only**: Safari plus the DigitalOcean web Console.

## Status
- Done and tested: booking rules, priorities, 2 sessions per day, no overlaps, waitlist, firing at the opening second (measured 0.1s), ntfy notifications, Pause/Resume page, auto-restart service, capture tools.
- Missing: `bot/lifetime_api.py` → `LifeTimeAPI`. It gets written from the one-time capture.

## A. Create the server (in his DigitalOcean team)
1. In Safari, go to cloud.digitalocean.com and switch to **his team** (top left).
2. Tap **Create**, then **Droplets**. Choose region **New York**, image **Ubuntu 24.04**, plan **Basic → Regular → the cheapest**. For authentication, choose **Password** and set a strong one. Tap **Create Droplet**.
3. Open the droplet, tap **Access**, then **Launch Droplet Console**. A terminal opens in Safari.

## B. Download the bot onto the server
Paste into the Console (Claude will give you the exact command with a temporary GitHub key).

## C. Capture (about 15 minutes, your iPhone, HIS Life Time login)
1. In the Console, run: `cd lifetime-pickleball-bot && bash setup/01-capture-setup.sh`
2. It prints a link. Open it in **Safari** and tap **Download**.
3. Install **WireGuard** from the App Store. Open it, tap **+**, then **Create from file or archive**, go to **Downloads**, and pick `lifetime-capture.conf`. Allow it, then **turn it on**.
4. In Safari, go to **mitm.it**. Tap **Apple**, then **Allow**.
   - Go to **Settings**, tap **Profile Downloaded**, tap **Install**, and enter your passcode.
   - Go to **Settings > General > About > Certificate Trust Settings** and switch **mitmproxy ON**.
5. Open the **Life Time app**. **Log out, then log in** with his account. Go to Pickleball at DUMBO, scroll a few days ahead, **reserve one session**, open **My reservations**, then **cancel** it. If any session is full, join its waitlist and then leave it.
   - **If the Life Time app shows network errors, it blocks capture. Stop and tell Claude.**
6. Turn **WireGuard OFF**. Go to **Settings > General > VPN & Device Management**, tap mitmproxy and **Remove Profile**.
7. Back in the Console, run: `bash setup/03-finish-capture.sh`
8. Open the link it prints in Safari, skim it, then **Select All → Copy** and paste it to Claude.
9. After Claude has it, run: `bash setup/04-close-share.sh`

## D. Install
1. Claude updates `bot/lifetime_api.py` in this repo. Then, in the Console: `git pull`
2. Run `bash setup/02-install-bot.sh`. It asks for his Life Time email and password, and prints the **ntfy code** and **Pause link**. Text both to him privately.
3. To watch it run: `journalctl -u lifetime-bot -f`

## Notes
- **First start books everything already open** for the coming week. Warn him.
- The rules live in `/etc/lifetime-bot/config.json`. After editing, run `systemctl restart lifetime-bot`.
- To change his password: edit `/etc/lifetime-bot/secrets.env`, then run `systemctl restart lifetime-bot`.
- To test without Life Time: `python3 -m bot.main --config config.example.json --dry-run --state-dir /tmp/x`
- To run the tests: `python3 -m unittest`
- To stop for good: `systemctl disable --now lifetime-bot`, or destroy the droplet.
