# Troubleshooting

## A browser (or a private window) is not covered
1. Open the app, **System**, **Check a browser**. Open that address in the browser and in a private window.
   - Green "This browser is protected" page: covered.
   - Certificate warning: that browser does not trust the certificate yet (System > Install; Firefox: Enable, then restart it).
   - "Can't be reached": that browser is not using the proxy.
2. **Edge keeps running in the background** ("Startup boost" and "Continue running background extensions and apps when Microsoft Edge is closed"). After installing, fully quit Edge, or turn those two settings off, then reopen it.
3. Turn on **Protection > Lock Edge, Chrome and Brave to this app**, then restart the browser. This forces the proxy through browser policy even if something else changes the system proxy.
4. On a work or school PC, an organisation proxy policy (machine-wide) overrides everything a normal app can do. The System page cannot beat it.
5. VPN or proxy software that sets its own system proxy will fight with Sentinel. Turn off its proxy setting, or use the browser lock.
6. Private windows follow the same proxy and certificate as normal windows. To remove them entirely, turn on **Turn off InPrivate and Incognito windows** on the Protection page.

## Smart App Control blocked the app
See [SIGNING.md](SIGNING.md) for the full explanation. The short version: run from source (`install.bat`) rather than the
compiled installer, and you should not need Smart App Control turned off at all for a normal install.

## Pages stopped loading everywhere
Run **Repair network settings** from the tray icon, or `repair.bat`, or switch off *Use a proxy server* in Windows Settings > Network and internet > Proxy.

## A site looks wrong after a setting
Reload the tab. If hiding something stopped working, the site changed its layout: add a rule on the Styles page, or block the page by address on the Social page.
