# Code signing and "verified publisher"

Windows shows a **verified publisher** name (and SmartScreen trusts the file sooner) only when the installer is signed with a code-signing certificate
issued to a validated identity. **Nobody can sign it for you here**: the certificate has to be issued to you or your organisation after identity checks.
The build pipeline is ready; you add one signing step. Prices and eligibility change, so check each provider's current terms.

## Options

1. **Microsoft Artifact Signing (previously "Trusted Signing")**. Low monthly cost, cloud-based, works well in GitHub Actions, and signed files chain to a Microsoft-trusted root.
   Identity validation is required and it has been limited by country and by individual versus organisation, so check whether your country is currently supported.
2. **SignPath Foundation**: free signing for open-source projects that meet its criteria (public repository, OSI licence, active project). The publisher shown to users is *SignPath Foundation*, not your name.
3. **A commercial certificate** (OV or EV) from a certificate authority such as DigiCert, Sectigo or SSL.com. Private keys must live on hardware or a cloud HSM, which these vendors offer for CI. EV certificates have historically built SmartScreen reputation fastest.
4. **Microsoft Store (MSIX)**: the Store signs the package. Worth investigating, but an app that installs a root certificate and changes the proxy may not be accepted. Verify the current Store policies before relying on it.

A self-signed certificate does **not** help: Windows will not treat it as verified.

## Wiring it in
`.github/workflows/release.yml` has a commented signing step right after the installer is built. Uncomment the one that matches your provider, add the secrets it names
under *Settings > Secrets and variables > Actions*, and set a repository variable `SENTINEL_PUBLISHER` to the exact publisher name on your certificate. Sign the
installer (`release/*.exe`), and ideally the inner `SentinelFocus.exe` too (sign them before the installer step if your provider supports it).

## Expect these anyway
- SmartScreen reputation builds with downloads, even for signed files.
- Antivirus products sometimes flag any program that decrypts HTTPS and changes the system proxy. Publish the source (done), checksums (done), and submit false positives to Microsoft Defender at <https://www.microsoft.com/wdsi/filesubmission> and to other vendors.
