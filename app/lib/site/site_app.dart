/// The public browser demo (`scripts/build_site_app.sh` sets SITE_APP): no
/// server, no Firebase, the board lives in this browser. Const, so every
/// other build drops the code behind it.
library;

/// True in the `/apps/` build only.
const siteApp = bool.fromEnvironment('SITE_APP');
