# Yokohama Suidou for Home Assistant

Unofficial Home Assistant integration for Yokohama Waterworks (横浜市水道局). It reads your water
usage and charges from the [WEB会員サイト](https://www.web-suidou.city.yokohama.lg.jp/WaterReception/index.xhtml)
and adds them to the Energy Dashboard. It is not affiliated with or endorsed by the City of Yokohama.

## What you get

- **Energy Dashboard statistics** for water usage (m³) and cost (¥). The meter is read about every
  two months, and each reading is one bar on the day it was read, holding the whole period's amount.
- **Sensors** for the latest usage, latest bill (water and sewer), average litres per day, last
  meter reading date, and when the site was last checked.

There is no daily or hourly detail, because the bureau does not publish any.

## Install

Needs Home Assistant 2026.7 or later and a WEB会員サイト login.

1. Copy `custom_components/yokohama_suidou` into `custom_components` in your Home Assistant
   configuration directory, and restart.
2. Go to **Settings → Devices & services → Add integration → Yokohama Suidou** and sign in.
3. Go to **Settings → Dashboards → Energy → Water consumption → Add water source**. Pick
   `Yokohama Suidou water usage`, choose to track **total costs**, and pick
   `Yokohama Suidou water cost`. Use these statistics, not the sensors.

## Good to know

- **Sign-ins are kept few.** The site is checked about once a day. It locks a login after 9 wrong
  passwords in a row, so a refused login is never sent again until you enter a new one.
- **Your login is stored in Home Assistant**, unencrypted like other integrations' credentials, and
  sent only to the member site. Customer numbers never appear in entities, statistics or logs.
- **History builds up.** The site shows up to two years; readings already collected are kept.
  Removing the integration deletes its stored readings and statistics.
- **It reads web pages**, because there is no API. If the site changes, a repair message appears
  and your history stays as it is.

## Development

```bash
python3.14 -m venv .venv && . .venv/bin/activate
pip install -r requirements.test.txt
ruff check . && ruff format --check . && pytest
```

## License

[MIT-0](LICENSE): use it however you like, no credit needed.
