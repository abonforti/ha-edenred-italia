# Edenred Italia for Home Assistant

Custom integration that reads your Edenred Italia "Ticket Restaurant" voucher balance and
movements from the beneficiary portal (https://beneficiari.edenred.it).

Unofficial: not affiliated with or endorsed by Edenred. The Edenred name and logo (used as the
integration icon) are trademarks of Edenred and belong to their owner.

## Sensors

The data is polled every 4 hours. One device, "Edenred Ticket Restaurant", with:

- **Balance** (EUR): current voucher balance, summed over all your supports (physical card,
  cloud, smartphone). Attributes: `effective`, `pending`.
- **Vouchers**: number of available vouchers.
- **Last redemption**: timestamp of the last use. Attributes: `shop`, `amount`, `vouchers`.
- **Last issuance**: timestamp of the last top-up. Attributes: `amount`, `vouchers`.
- **Spent this month** and **Issued this month** (EUR).

## Installation

1. In HACS, open the menu, choose "Custom repositories", add
   `https://github.com/abonforti/ha-edenred-italia` with category "Integration".
2. Install "Edenred Italia" and restart Home Assistant.
3. Add the integration from Settings, Devices & services.

## Getting the token

The portal login has an invisible Google reCAPTCHA and an SMS code, so the integration cannot
log in by itself. It uses the refresh token of your browser session instead:

1. Sign in at https://beneficiari.edenred.it in a desktop browser.
2. Open the developer console (F12, Console tab), paste and run:

   ```js
   (() => { const r = localStorage.refreshToken; if (!r) return 'No token: reload the portal page while signed in'; copy(JSON.parse(r).data); localStorage.removeItem('refreshToken'); return 'Token copied'; })()
   ```

   Chrome blocks pasting in the console the first time: type `allow pasting`, press Enter,
   then paste again.

   This copies the token to the clipboard and removes it from the portal, so the open page
   does not rotate it behind your back.
3. Close the portal tab WITHOUT logging out, then paste the token in the integration setup.

The token rotates on every update. If it ever stops working (about every 90 days at most, or
after a lost refresh), Home Assistant asks to re-authenticate: repeat the steps above.

## Privacy

Everything stays local. No credentials are stored: the config entry only holds the rotating
refresh token. Logs never contain tokens or personal data.

## Credits

The portal protocol was documented by
[depau/sure-enricher](https://github.com/depau/sure-enricher). No code was taken from it.

## License

MIT
